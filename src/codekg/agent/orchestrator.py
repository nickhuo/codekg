from codekg.agent.runner import AgentRun, TaskRunner
from codekg.agent.tasks.conventions import build_conventions_prompt
from codekg.agent.tasks.cross_plane import build_cross_plane_prompt
from codekg.agent.tasks.subsystems import build_subsystems_prompt
from codekg.conventions.apply import apply_conventions
from codekg.conventions.spec import ProjectConventions
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import KnowledgeGraph


async def enrich_graph(skeleton: KnowledgeGraph, ws: Workspace, runner: TaskRunner) -> KnowledgeGraph:
    conventions = await runner("conventions", ws.root, build_conventions_prompt(skeleton), ProjectConventions)
    delta, outcomes = apply_conventions(conventions.output, ws)
    kg = merge_deltas(repos=skeleton.repos, deltas=[delta], base_graph=skeleton)
    runs: dict[str, AgentRun[ProjectConventions] | AgentRun[GraphDelta]] = {"conventions": conventions}
    for name, build_prompt in (("subsystems", build_subsystems_prompt), ("cross_plane", build_cross_plane_prompt)):
        run = await runner(name, ws.root, build_prompt(kg), GraphDelta)
        kg = merge_deltas(repos=kg.repos, deltas=[run.output], base_graph=kg)
        runs[name] = run
    kg.run_metrics["conventions"] = [outcome.model_dump() for outcome in outcomes]
    kg.run_metrics["agent_tasks"] = {name: {"cost_usd": run.cost_usd, "usage": run.usage} for name, run in runs.items()}
    kg.run_metrics["llm_cost_usd"] = round(sum(run.cost_usd for run in runs.values()), 6)
    return kg
