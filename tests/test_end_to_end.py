import asyncio
from pathlib import Path

from codekg.agent.orchestrator import enrich_graph
from codekg.agent.runner import AgentRunResult, OutputT
from codekg.extractors import default_extractors
from codekg.graph.index import GraphQuery, export_skeleton_index
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import RepoSpec, Workspace
from codekg.models.delta import GraphDelta, NodePatch
from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    ExtractionMethod,
    Node,
    NodeType,
    Plane,
    Provenance,
)
from codekg.report.renderer import render_html_report


def build_fixture_workspace(tmp_path: Path) -> Workspace:
    ws_root = tmp_path / ".workspace"
    out_dir = tmp_path / "output"

    # Repo 1: killbill (Maven + JAX-RS + Event + SQL + GitHub Action)
    kb = ws_root / "killbill"
    (kb / "invoice").mkdir(parents=True)
    (kb / "invoice/pom.xml").write_text(
        """<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>org.kill-bill.billing</groupId>
  <artifactId>killbill-invoice</artifactId>
  <packaging>war</packaging>
  <dependencies>
    <dependency>
      <groupId>com.google.guava</groupId>
      <artifactId>guava</artifactId>
    </dependency>
  </dependencies>
</project>""",
        encoding="utf-8",
    )
    java_dir = kb / "invoice/src/main/java/org/killbill/billing/invoice"
    java_dir.mkdir(parents=True)
    (java_dir / "InvoiceResource.java").write_text(
        """package org.killbill.billing.invoice;
import jakarta.ws.rs.Path;
@Path("/1.0/kb/invoices")
public class InvoiceResource {
    @Subscribe
    public void handle(final InvoiceCreationInternalEvent event) {}
    public void emit() { bus.post(new InvoiceNotificationEvent()); }
}
""",
        encoding="utf-8",
    )
    (java_dir / "Events.java").write_text(
        """package org.killbill.billing.invoice;
public interface InvoiceCreationInternalEvent extends BusInternalEvent {}
public class InvoiceNotificationEvent implements BusInternalEvent {}
""",
        encoding="utf-8",
    )
    sql_dir = kb / "invoice/src/main/resources/org/killbill/billing/invoice"
    sql_dir.mkdir(parents=True)
    (sql_dir / "ddl.sql").write_text(
        "CREATE TABLE invoices (record_id serial primary key);\n",
        encoding="utf-8",
    )
    gh_dir = kb / ".github/workflows"
    gh_dir.mkdir(parents=True)
    (gh_dir / "ci.yml").write_text(
        "name: Build\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n",
        encoding="utf-8",
    )

    # Repo 2: killbill-cloud (Dockerfile + docker-compose)
    cloud = ws_root / "killbill-cloud"
    (cloud / "docker/templates/killbill").mkdir(parents=True)
    (cloud / "docker/templates/killbill/Dockerfile").write_text(
        "FROM tomcat:9\nENV KILLBILL_DAO_URL jdbc:mysql://db:3306/killbill\nEXPOSE 8080\n",
        encoding="utf-8",
    )
    (cloud / "docker/docker-compose.yml").write_text(
        """version: "3"
services:
  killbill:
    image: killbill/killbill:latest
    depends_on:
      - db
    environment:
      - KILLBILL_DAO_URL=jdbc:mysql://db:3306/killbill
  db:
    image: mariadb:10.5
""",
        encoding="utf-8",
    )

    return Workspace(
        root=ws_root,
        output_dir=out_dir,
        repos={
            "killbill": RepoSpec("killbill", "https://example.com/kb.git", "aaa111"),
            "killbill-cloud": RepoSpec("killbill-cloud", "https://example.com/cloud.git", "bbb222"),
        },
    )


def test_full_pipeline_extract_enrich_report(tmp_path: Path):
    ws = build_fixture_workspace(tmp_path)

    # Stage 2: Extract
    deltas = [ext.extract(ws) for ext in default_extractors()]
    kg = merge_deltas(
        repos={k: v.commit for k, v in ws.repos.items()},
        deltas=deltas,
    )
    node_ids = {n.id for n in kg.nodes}
    assert "mod:org.kill-bill.billing:killbill-invoice" in node_ids
    assert "art:war:org.kill-bill.billing:killbill-invoice" in node_ids
    assert "iface:jaxrs:InvoiceResource" in node_ids
    assert not any(node_id.startswith("evt:") for node_id in node_ids)
    assert "ds:sql:invoices" in node_ids
    assert "ci:killbill:ci" in node_ids
    assert "svc:killbill-cloud:killbill" in node_ids
    assert "infra:killbill-cloud:db" in node_ids
    assert "cfg:KILLBILL_DAO_URL" in node_ids

    index_path = ws.root / "skeleton_index.md"
    export_skeleton_index(kg, index_path)
    assert index_path.exists()

    # Stage 3: Enrich (mocked Claude Agent SDK runner)
    async def fake_runner(
        task_name: str, workspace_dir: Path, prompt: str, output_model: type[OutputT], max_turns: int
    ) -> AgentRunResult[OutputT]:
        assert output_model is GraphDelta
        assert "killbill-invoice" in prompt
        delta = GraphDelta(
            extractor=f"mock_{task_name}",
            nodes=[
                Node(
                    id="sub:billing_core",
                    type=NodeType.SUBSYSTEM,
                    kind="domain_group",
                    plane=Plane.DESIGN,
                    name="Billing Core",
                    summary="Core invoicing domain",
                    provenance=Provenance(
                        method=ExtractionMethod.LLM_INFERRED,
                        extractor="mock_subsystems",
                        evidence=[Evidence(repo="killbill", file_path="invoice/pom.xml")],
                    ),
                )
            ],
            edges=[
                Edge(
                    id="sub:billing_core--CONTAINS-->mod:org.kill-bill.billing:killbill-invoice",
                    source="sub:billing_core",
                    target="mod:org.kill-bill.billing:killbill-invoice",
                    type=EdgeType.CONTAINS,
                    plane=Plane.DESIGN,
                    provenance=Provenance(
                        method=ExtractionMethod.LLM_INFERRED,
                        extractor="mock_subsystems",
                        evidence=[Evidence(repo="killbill", file_path="invoice/pom.xml")],
                    ),
                )
            ],
            node_patches=[
                NodePatch(
                    target_id="mod:org.kill-bill.billing:killbill-invoice",
                    summary="Generates and manages customer invoices.",
                    evidence=[Evidence(repo="killbill", file_path="invoice/pom.xml")],
                )
            ],
        )
        return AgentRunResult(
            task_name=task_name, output=output_model.model_validate(delta.model_dump()), cost_usd=0.012, usage={"input_tokens": 500}
        )

    enriched = asyncio.run(
        enrich_graph(kg, ws, task_names=["subsystems"], runner=fake_runner)
    )
    q = GraphQuery(enriched)
    assert "sub:billing_core" in q.nodes_by_id
    assert q.nodes_by_id["mod:org.kill-bill.billing:killbill-invoice"].summary == "Generates and manages customer invoices."
    assert enriched.run_metrics["llm_cost_usd"] == 0.012

    # Stage 4: Report
    report_path = render_html_report(enriched, ws.output_dir / "report.html")
    html = report_path.read_text(encoding="utf-8")
    assert "cytoscape" in html
    assert "Billing Core" in html
    assert "killbill-invoice" in html
