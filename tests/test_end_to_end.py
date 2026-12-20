import asyncio
from pathlib import Path

import pytest
from pydantic import BaseModel

from codekg.agent import runner as agent_runner
from codekg.agent.orchestrator import enrich_graph
from codekg.agent.runner import AgentRun, recorded_runner
from codekg.conventions.spec import EventBus, ProjectConventions
from codekg.extractors.skeleton import extract_skeleton
from codekg.ingest.workspace import RepoSpec, Workspace
from codekg.models.delta import DeltaBuilder, NodePatch
from codekg.models.schema import (
    EdgeType,
    Evidence,
    ExtractionMethod,
    NodeType,
    Plane,
)
from codekg.report.renderer import render_html_report

INVOICE = "mod:org.example:invoice"
CITED = Evidence(repo="app", file_path="invoice/pom.xml")
FILES = {
    "app/invoice/pom.xml": """<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>org.example</groupId><artifactId>invoice</artifactId><packaging>war</packaging>
  <dependencies><dependency><groupId>com.google.guava</groupId><artifactId>guava</artifactId></dependency></dependencies>
</project>""",
    "app/invoice/src/main/java/InvoiceResource.java": """import jakarta.ws.rs.Path;
@Path("/1.0/invoices")
public class InvoiceResource {
    public void emit() { bus.post(new InvoiceCreated()); }
}""",
    "app/invoice/src/main/java/InvoiceCreated.java": "public class InvoiceCreated implements BusEvent {}",
    "app/invoice/src/main/resources/ddl.sql": "CREATE TABLE invoices (record_id serial primary key);",
    "app/.github/workflows/ci.yml": "name: Build\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n",
    "cloud/docker/app/Dockerfile": "FROM tomcat:9\nENV APP_DAO_URL jdbc:mysql://db:3306/app\nEXPOSE 8080\n",
    "cloud/docker/docker-compose.yml": """services:
  app:
    image: example/app:latest
    depends_on: [db]
    environment: [APP_DAO_URL=jdbc:mysql://db:3306/app]
  db:
    image: mariadb:10.5
""",
}


def build_workspace(tmp_path: Path) -> Workspace:
    for rel, text in FILES.items():
        path = tmp_path / "workspace" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    repos = {name: RepoSpec(name, f"https://example.com/{name}.git", "abc") for name in ("app", "cloud")}
    return Workspace(root=tmp_path / "workspace", output_dir=tmp_path, repos=repos)


def answers() -> dict[str, object]:
    bus = EventBus(
        name="internal",
        subscribe_annotation="org.example.Subscribe",
        publish_methods=["post"],
        event_root_types=["BusEvent"],
        subscribers_receive_subtypes=True,
        evidence=[CITED],
    )
    subsystems = DeltaBuilder("agent", ExtractionMethod.LLM_INFERRED)
    subsystems.node("sub:billing", NodeType.SUBSYSTEM, "domain_group", Plane.DESIGN, "Billing Core", CITED)
    subsystems.edge("sub:billing", EdgeType.CONTAINS, INVOICE, Plane.DESIGN, [CITED])
    subsystems.delta.node_patches.append(NodePatch(target_id=INVOICE, summary="Creates invoices.", evidence=[CITED]))
    return {
        "conventions": ProjectConventions(event_buses=[bus]),
        "conventions_revision": ProjectConventions(event_buses=[bus]),
        "subsystems": subsystems.delta,
        "cross_plane": DeltaBuilder("agent", ExtractionMethod.LLM_INFERRED).delta,
    }


def test_skeleton_covers_code_build_and_deployment(tmp_path: Path) -> None:
    kg = extract_skeleton(build_workspace(tmp_path))
    assert {n.id for n in kg.nodes} == {
        "repo:app",
        "repo:cloud",
        INVOICE,
        "art:war:org.example:invoice",
        "iface:jaxrs:InvoiceResource",
        "ds:sql:invoices",
        "ci:app:ci",
        "art:docker:cloud/app",
        "art:docker:example/app",
        "svc:cloud:app",
        "infra:cloud:db",
        "cfg:APP_DAO_URL",
    }
    assert "svc:cloud:app--DEPENDS_ON-->infra:cloud:db" in {e.id for e in kg.edges}


def test_recorded_enrichment_replays_the_same_graph_without_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = build_workspace(tmp_path)
    skeleton = extract_skeleton(ws)
    asked: list[str] = []

    async def fake_model[OutputT: BaseModel](
        task_name: str, workspace_dir: Path, prompt: str, output_model: type[OutputT], request_sha256: str
    ) -> AgentRun[OutputT]:
        asked.append(task_name)
        return AgentRun[output_model](
            request_sha256=request_sha256, cost_usd=0.5, usage={"input_tokens": 5}, output=answers()[task_name]
        )

    monkeypatch.setattr(agent_runner, "ask_model", fake_model)
    recordings = tmp_path / "recordings"
    with pytest.raises(RuntimeError, match="--live"):
        asyncio.run(enrich_graph(skeleton, ws, recorded_runner(recordings, live=False)))
    live = asyncio.run(enrich_graph(skeleton, ws, recorded_runner(recordings, live=True)))
    replayed = asyncio.run(enrich_graph(skeleton, ws, recorded_runner(recordings, live=False)))

    assert asked == ["conventions", "conventions_revision", "subsystems", "cross_plane"]
    assert replayed.model_dump_json() == live.model_dump_json()
    nodes = {n.id: n for n in live.nodes}
    assert nodes[INVOICE].summary == "Creates invoices."
    assert f"{INVOICE}--PROVIDES-->evt:bus:InvoiceCreated" in {e.id for e in live.edges}
    assert live.run_metrics["llm_cost_usd"] == 2.0

    render_html_report(live, tmp_path / "report.html")
    assert "Billing Core" in (tmp_path / "report.html").read_text(encoding="utf-8")
