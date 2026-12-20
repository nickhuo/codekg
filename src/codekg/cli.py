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
    build_image,
    load_pull_request_tasks,
    load_tasks,
    save_tasks,
    write_job,
    write_tasks,
)
from codekg.evaluation.qa import load_questions, prepare_folders, run_all, summarize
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
def harbor(samples: Annotated[int, typer.Option(help="Attempts per task and arm")] = 1) -> None:
    """Build one task image per source snapshot and write the Harbor datasets and job file."""
    ws = load_workspace(CONFIG)
    out = ws.output_dir / "harbor"
    tasks = [*load_tasks(TASKS), *load_pull_request_tasks(PR_TASKS, COMPILER_TRUTH)]
    built: dict[str, str] = {}
    images: dict[str, str] = {}
    for task in tasks:
        key = json.dumps(task.snapshot, sort_keys=True)
        if key not in built:
            built[key] = build_image(ws, DOCKERFILE, task.snapshot)
        images[task.id] = built[key]
    arms = {"source": None, "graph": read_graph(ws.output_dir / "graph.json")}
    write_job(out, write_tasks(tasks, arms, images, out / "tasks"), samples)


@app.command()
def qa(
    samples: Annotated[int, typer.Option(help="Answers per question and arm")] = 3,
    baseline: Annotated[Path | None, typer.Option(help="An earlier graph.json to compare as the graph_before arm")] = None,
) -> None:
    """Answer the fact questions with only the graph, only the source or nothing, and grade each answer."""
    load_dotenv()
    ws = load_workspace(CONFIG)
    check_pins(ws)
    out = ws.output_dir / "qa"
    graphs = {"graph": read_graph(ws.output_dir / "graph.json")}
    if baseline is not None:
        graphs["graph_before"] = read_graph(baseline)
    questions = load_questions(QUESTIONS)
    runs = asyncio.run(run_all(questions, prepare_folders(ws, graphs, out), samples, out))
    summary = summarize(questions, runs)
    (out / "summary.md").write_text(summary, encoding="utf-8")
    typer.echo(summary)


@app.command()
def harbor_summary(job_dir: Annotated[Path, typer.Argument(help="One Harbor job folder under output/harbor/jobs")]) -> None:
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
    }
    summary = summarize_trials(load_trials(job_dir), groups)
    (job_dir / "summary.md").write_text(summary, encoding="utf-8")
    typer.echo(summary)
