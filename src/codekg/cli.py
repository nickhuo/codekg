from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from codekg.agent.orchestrator import enrich_graph_sync
from codekg.evaluation.harbor_tasks import (
    build_image,
    load_tasks,
    write_job,
    write_tasks,
)
from codekg.extractors import default_extractors
from codekg.graph.impact import ImpactAnalyzer
from codekg.graph.index import export_skeleton_index
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import load_workspace, sync_workspace
from codekg.models.schema import KnowledgeGraph
from codekg.report.renderer import render_html_report

app = typer.Typer(help="Codebase Knowledge Graph Engine (Deterministic + Agentic)")


@app.command()
def ingest(config: Path = Path("repos.yaml")) -> None:
    """Stage 1: Clone and checkout all repositories to pinned commits."""
    ws = load_workspace(config)
    sync_workspace(ws)
    typer.echo(f"Synced {len(ws.repos)} repos into {ws.root}")


@app.command()
def extract(config: Path = Path("repos.yaml")) -> None:
    """Stage 2: Run all deterministic extractors and emit skeleton.json + index."""
    ws = load_workspace(config)
    extractors = default_extractors()
    deltas = []
    per_extractor: dict[str, dict[str, int]] = {}
    for ext in extractors:
        delta = ext.extract(ws)
        deltas.append(delta)
        per_extractor[ext.name] = {
            "nodes": len(delta.nodes),
            "edges": len(delta.edges),
        }

    repos_map = {name: spec.commit for name, spec in ws.repos.items()}
    kg = merge_deltas(repos=repos_map, deltas=deltas)
    kg.run_metrics["extractors"] = per_extractor

    ws.output_dir.mkdir(parents=True, exist_ok=True)
    skeleton_path = ws.output_dir / "skeleton.json"
    skeleton_path.write_text(kg.model_dump_json(indent=2), encoding="utf-8")
    ws.root.mkdir(parents=True, exist_ok=True)
    export_skeleton_index(kg, ws.root / "skeleton_index.md")

    typer.echo(
        f"Extracted skeleton: nodes={len(kg.nodes)}, edges={len(kg.edges)}, "
        f"dropped_external_edges={kg.run_metrics['dropped_dangling_edges']}"
    )


@app.command()
def enrich(
    config: Path = Path("repos.yaml"),
    tasks: Annotated[
        str, typer.Option(help="Comma-separated tasks: conventions,subsystems,cross_plane,implicit")
    ] = "conventions,subsystems,cross_plane",
    max_turns: Annotated[int, typer.Option(help="Max turns per Claude Agent SDK task")] = 25,
) -> None:
    """Stage 3: Run Claude Agent SDK enrichment tasks and emit output/graph.json."""
    load_dotenv(config.parent / ".env")
    ws = load_workspace(config)
    skeleton_path = ws.output_dir / "skeleton.json"
    if not skeleton_path.exists():
        raise typer.BadParameter(
            f"{skeleton_path} not found. Run `codekg extract` first."
        )

    skeleton_kg = KnowledgeGraph.model_validate_json(
        skeleton_path.read_text(encoding="utf-8")
    )
    task_list = [t.strip() for t in tasks.split(",") if t.strip()]
    enriched_kg = enrich_graph_sync(
        kg=skeleton_kg,
        ws=ws,
        task_names=task_list,
        max_turns=max_turns,
    )

    graph_path = ws.output_dir / "graph.json"
    graph_path.write_text(enriched_kg.model_dump_json(indent=2), encoding="utf-8")
    typer.echo(
        f"Enriched graph: nodes={len(enriched_kg.nodes)}, edges={len(enriched_kg.edges)}, "
        f"llm_cost_usd=${enriched_kg.run_metrics.get('llm_cost_usd', 0.0)}"
    )


@app.command()
def report(
    config: Path = Path("repos.yaml"),
    input_file: Annotated[
        Path | None,
        typer.Option(help="Path to graph JSON (defaults to output/graph.json or output/skeleton.json)"),
    ] = None,
) -> None:
    """Stage 4: Render interactive HTML report from graph.json (or skeleton.json)."""
    ws = load_workspace(config)
    src = input_file
    if src is None:
        graph_json = ws.output_dir / "graph.json"
        src = graph_json if graph_json.exists() else ws.output_dir / "skeleton.json"
    if not src.exists():
        raise typer.BadParameter(f"No graph JSON found at {src}. Run `codekg extract` first.")

    kg = KnowledgeGraph.model_validate_json(src.read_text(encoding="utf-8"))
    out_path = render_html_report(kg, ws.output_dir / "report.html")
    typer.echo(f"Report written to {out_path}")


@app.command()
def impact(
    file: Annotated[str, typer.Argument(help="Edited file as <repo>/<path>")],
    config: Path = Path("repos.yaml"),
    diff: Annotated[Path | None, typer.Option(help="Unified diff of the edit; items it names are looked up")] = None,
    graph: Annotated[Path | None, typer.Option(help="Graph JSON (defaults to output/graph.json)")] = None,
) -> None:
    """Show which modules, settings, tables, interfaces and deployments an edit to one file can affect."""
    graph_path = graph or load_workspace(config).output_dir / "graph.json"
    repo, path = file.split("/", 1)
    kg = KnowledgeGraph.model_validate_json(graph_path.read_text(encoding="utf-8"))
    typer.echo(ImpactAnalyzer(kg).brief(repo, path, diff.read_text(encoding="utf-8") if diff else ""))


@app.command()
def harbor(
    config: Path = Path("repos.yaml"),
    tasks_file: Annotated[Path, typer.Option(help="Tasks with checked answers")] = Path("eval/impact_tasks.json"),
    graph: Annotated[Path | None, typer.Option(help="Graph JSON (defaults to output/graph.json)")] = None,
    model: Annotated[str, typer.Option(help="Model that attempts the tasks")] = "anthropic/claude-sonnet-5-5",
    claude_version: Annotated[str, typer.Option(help="Claude Code version baked into the image")] = "2.1.348",
    samples: Annotated[int, typer.Option(help="Attempts per task and arm")] = 1,
) -> None:
    """Write the tasks as Harbor datasets, with and without the graph's notes, and a job file that runs both."""
    ws = load_workspace(config)
    out = ws.output_dir / "harbor"
    image = build_image(ws, config.parent / "eval" / "harbor" / "Dockerfile", claude_version)
    datasets = write_tasks(load_tasks(tasks_file), graph or ws.output_dir / "graph.json", image, out / "tasks")
    job = write_job(out, datasets, model, claude_version, samples)
    typer.echo(f"Run: uvx harbor@0.28.0 run -c {job} --env-file .env")


@app.command()
def run(
    config: Path = Path("repos.yaml"),
    skip_ingest: Annotated[bool, typer.Option(help="Skip git clone/checkout")] = False,
    skip_enrich: Annotated[bool, typer.Option(help="Skip Claude Agent SDK enrichment")] = False,
    tasks: Annotated[str, typer.Option()] = "conventions,subsystems,cross_plane",
    max_turns: Annotated[int, typer.Option()] = 25,
) -> None:
    """Run the full end-to-end pipeline: ingest -> extract -> enrich -> report."""
    if not skip_ingest:
        ingest(config=config)
    extract(config=config)
    if not skip_enrich:
        enrich(config=config, tasks=tasks, max_turns=max_turns)
    report(config=config, input_file=None)


if __name__ == "__main__":
    app()
