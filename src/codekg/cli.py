import asyncio
import hashlib
import json
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from codekg.agent.orchestrator import enrich_graph
from codekg.agent.runner import recorded_runner
from codekg.evaluation.harbor_summary import load_trials, summarize_trials
from codekg.evaluation.harbor_tasks import (
    build_files_image,
    build_image,
    load_pull_request_tasks,
    load_tasks,
    save_tasks,
    write_job,
    write_tasks,
)
from codekg.evaluation.link_check import (
    expected_reads,
    expected_writes,
    summarize_links,
)
from codekg.evaluation.qa import load_questions, render_graph, write_qa_tasks
from codekg.evaluation.setting_tasks import draw_setting_tasks
from codekg.extractors.skeleton import extract_skeleton, render_skeleton_index
from codekg.graph.impact import ImpactAnalyzer
from codekg.ingest.workspace import check_pins, load_workspace, sync_workspace
from codekg.models.schema import KnowledgeGraph
from codekg.report.renderer import render_html_report

CONFIG = Path("repos.yaml")
RECORDINGS = Path("recordings")
TASKS = Path("eval/impact_tasks.json")
PR_TASKS = Path("eval/history/pr_impact_tasks.json")
COMPILER_TRUTH = Path("eval/history/compiler_truth_tasks.json")
LINK_CHECKLIST = Path("eval/link_checklist.json")
QUESTIONS = Path("eval/history/fact_questions.json")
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
def harbor(
    samples: Annotated[int, typer.Option(help="Attempts per task and arm")] = 1,
    baseline: Annotated[Path | None, typer.Option(help="An earlier graph.json to add as the graph_before arm")] = None,
) -> None:
    """Build the task images and write the impact and Q&A datasets and one Harbor job file."""
    ws = load_workspace(CONFIG)
    out = ws.output_dir / "harbor"
    kg = read_graph(ws.output_dir / "graph.json")
    tasks = [*load_tasks(TASKS), *load_pull_request_tasks(PR_TASKS, COMPILER_TRUTH)]
    built: dict[str, str] = {}
    images: dict[str, str] = {}
    for task in tasks:
        key = json.dumps(task.snapshot, sort_keys=True)
        if key not in built:
            built[key] = build_image(ws, DOCKERFILE, task.snapshot)
        images[task.id] = built[key]
    qa_images = {
        "graph": build_files_image(DOCKERFILE, {"graph.md": render_graph(kg)}),
        "source": build_image(ws, DOCKERFILE, {}),
        "none": build_files_image(DOCKERFILE, {}),
    }
    impact_arms = {"source": None, "graph": kg}
    if baseline is not None:
        impact_arms["graph_before"] = read_graph(baseline)
        qa_images["graph_before"] = build_files_image(DOCKERFILE, {"graph.md": render_graph(impact_arms["graph_before"])})
    datasets = [
        *write_tasks(tasks, impact_arms, images, out / "tasks"),
        *write_qa_tasks(load_questions(QUESTIONS), qa_images, out / "qa_tasks"),
    ]
    write_job(out, datasets, samples)


@app.command()
def harbor_summary(job_dir: Annotated[Path, typer.Argument(help="One Harbor job folder under jobs/")]) -> None:
    """Average a Harbor job per task, then over tasks, for each arm."""
    setting_tasks = [t.id for t in load_tasks(TASKS)]
    pr_tasks = load_pull_request_tasks(PR_TASKS, COMPILER_TRUTH)
    cross_repo = [
        t.id
        for t in [*load_tasks(TASKS), *pr_tasks]
        if any(f.split("/")[0] != t.seed_file.split("/")[0] for f in t.affected_files)
    ]
    groups = {
        "all": [*setting_tasks, *(t.id for t in pr_tasks)],
        "setting deletion": setting_tasks,
        "merged pull request": [t.id for t in pr_tasks],
        "needs another repository": cross_repo,
        "Q&A": [q.id for q in load_questions(QUESTIONS)],
    }
    summary = summarize_trials(load_trials(job_dir), groups)
    (job_dir / "summary.md").write_text(summary, encoding="utf-8")
    typer.echo(summary)


@app.command()
def links(graphs: Annotated[list[Path], typer.Argument(help="graph.json files to compare")]) -> None:
    """Count how many setting links found in the source each graph has."""
    ws = load_workspace(CONFIG)
    check_pins(ws)
    reads, writes = expected_reads(ws.root), expected_writes(ws.root)
    checklist = {"reads": [link.model_dump() for link in reads], "writes": [link.model_dump() for link in writes]}
    LINK_CHECKLIST.write_text(json.dumps(checklist, indent=1) + "\n", encoding="utf-8")
    typer.echo(summarize_links({str(path): read_graph(path) for path in graphs}, reads, writes))
