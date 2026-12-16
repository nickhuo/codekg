import asyncio
import hashlib
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from codekg.agent.orchestrator import enrich_graph
from codekg.agent.runner import recorded_runner
from codekg.evaluation.harbor_tasks import (
    build_image,
    load_tasks,
    save_tasks,
    write_job,
    write_tasks,
)
from codekg.evaluation.setting_tasks import draw_setting_tasks
from codekg.extractors.skeleton import extract_skeleton, render_skeleton_index
from codekg.graph.impact import ImpactAnalyzer
from codekg.ingest.workspace import check_pins, load_workspace, sync_workspace
from codekg.models.schema import KnowledgeGraph
from codekg.report.renderer import render_html_report

CONFIG = Path("repos.yaml")
RECORDINGS = Path("recordings")
TASKS = Path("eval/impact_tasks.json")
DOCKERFILE = Path("eval/harbor/Dockerfile")
Live = Annotated[bool, typer.Option(help="Call the model for tasks whose recording is missing or out of date")]

app = typer.Typer(help="Codebase knowledge graph. Run every command from the project root.")


def read_graph(path: Path) -> KnowledgeGraph:
    return KnowledgeGraph.model_validate_json(path.read_text(encoding="utf-8"))


@app.command()
def ingest() -> None:
    """Clone the repositories and check out their pinned commits."""
    sync_workspace(load_workspace(CONFIG))


@app.command()
def extract() -> None:
    """Run the rules and write output/skeleton.json."""
    ws = load_workspace(CONFIG)
    check_pins(ws)
    kg = extract_skeleton(ws)
    ws.output_dir.mkdir(parents=True, exist_ok=True)
    (ws.output_dir / "skeleton.json").write_text(kg.model_dump_json(indent=2), encoding="utf-8")
    (ws.root / "skeleton_index.md").write_text(render_skeleton_index(kg), encoding="utf-8")
    typer.echo(f"Skeleton: {len(kg.nodes)} nodes, {len(kg.edges)} edges")


@app.command()
def enrich(live: Live = False) -> None:
    """Add what the agent found and write output/graph.json. Replays recordings/ unless --live is given."""
    load_dotenv()
    ws = load_workspace(CONFIG)
    skeleton = read_graph(ws.output_dir / "skeleton.json")
    kg = asyncio.run(enrich_graph(skeleton, ws, recorded_runner(RECORDINGS, live)))
    content = kg.model_dump_json(indent=2)
    (ws.output_dir / "graph.json").write_text(content, encoding="utf-8")
    digest = hashlib.sha256(content.encode()).hexdigest()
    typer.echo(f"Graph: {len(kg.nodes)} nodes, {len(kg.edges)} edges, sha256 {digest}")


@app.command()
def report() -> None:
    """Write output/report.html from output/graph.json."""
    ws = load_workspace(CONFIG)
    render_html_report(read_graph(ws.output_dir / "graph.json"), ws.output_dir / "report.html")


@app.command()
def run(live: Live = False) -> None:
    """Run ingest, extract, enrich and report."""
    ingest()
    extract()
    enrich(live)
    report()


@app.command()
def impact(
    file: Annotated[str, typer.Argument(help="Edited file as <repo>/<path>")],
    diff: Annotated[Path | None, typer.Option(help="Unified diff of the edit; items it names are looked up")] = None,
) -> None:
    """Show which modules, settings, tables, interfaces and deployments an edit to one file can affect."""
    kg = read_graph(load_workspace(CONFIG).output_dir / "graph.json")
    repo, path = file.split("/", 1)
    typer.echo(ImpactAnalyzer(kg).brief(repo, path, diff.read_text(encoding="utf-8") if diff else ""))


@app.command()
def tasks() -> None:
    """Draw the evaluation tasks from the pinned sources and write eval/impact_tasks.json."""
    ws = load_workspace(CONFIG)
    check_pins(ws)
    save_tasks(draw_setting_tasks(ws), TASKS)


@app.command()
def harbor(samples: Annotated[int, typer.Option(help="Attempts per task and arm")] = 1) -> None:
    """Build the task image and write the Harbor datasets and job file."""
    ws = load_workspace(CONFIG)
    out = ws.output_dir / "harbor"
    datasets = write_tasks(load_tasks(TASKS), read_graph(ws.output_dir / "graph.json"), build_image(ws, DOCKERFILE), out / "tasks")
    write_job(out, datasets, samples)
