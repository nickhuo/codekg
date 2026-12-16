import asyncio
from pathlib import Path
from typing import Protocol

from codekg.agent.runner import AgentRunResult, OutputT, run_agent_task
from codekg.agent.tasks import TASK_BUILDERS
from codekg.agent.tasks.conventions import build_conventions_prompt
from codekg.conventions.apply import apply_conventions
from codekg.conventions.spec import ProjectConventions
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import KnowledgeGraph


class TaskRunner(Protocol):
    async def __call__(
        self,
        task_name: str,
        workspace_dir: Path,
        prompt: str,
        output_model: type[OutputT],
        max_turns: int,
    ) -> AgentRunResult[OutputT]: ...


async def enrich_graph(
    kg: KnowledgeGraph,
    ws: Workspace,
    task_names: list[str] | None = None,
    max_turns: int = 25,
    runner: TaskRunner = run_agent_task,
) -> KnowledgeGraph:
    selected = task_names or ["conventions", "subsystems", "cross_plane"]
    unknown = [name for name in selected if name != "conventions" and name not in TASK_BUILDERS]
    if unknown:
        raise ValueError(f"Unknown agent tasks {unknown}. Available: {['conventions', *TASK_BUILDERS]}")
    current_kg = kg
    total_cost = float(current_kg.run_metrics.get("llm_cost_usd", 0.0))
    task_metrics: dict[str, dict[str, float | int | dict[str, int]]] = dict(current_kg.run_metrics.get("agent_tasks", {}))

    for name in selected:
        if name == "conventions":
            conventions = await runner(name, ws.root, build_conventions_prompt(current_kg), ProjectConventions, max_turns)
            delta, outcomes = apply_conventions(conventions.output, ws)
            result: AgentRunResult[ProjectConventions] | AgentRunResult[GraphDelta] = conventions
            current_kg.run_metrics["conventions"] = {
                "spec": conventions.output.model_dump(),
                "outcomes": [o.model_dump() for o in outcomes],
            }
        else:
            graph_task = await runner(name, ws.root, TASK_BUILDERS[name](current_kg), GraphDelta, max_turns)
            delta = graph_task.output
            result = graph_task

        current_kg = merge_deltas(repos=current_kg.repos, deltas=[delta], base_graph=current_kg)
        total_cost += result.cost_usd
        task_metrics[name] = {
            "cost_usd": round(result.cost_usd, 6),
            "added_nodes": len(delta.nodes),
            "added_edges": len(delta.edges),
            "patches": len(delta.node_patches),
            "usage": result.usage,
        }

    current_kg.run_metrics["llm_cost_usd"] = round(total_cost, 6)
    current_kg.run_metrics["agent_tasks"] = task_metrics
    return current_kg


def enrich_graph_sync(
    kg: KnowledgeGraph,
    ws: Workspace,
    task_names: list[str] | None = None,
    max_turns: int = 25,
) -> KnowledgeGraph:
    return asyncio.run(enrich_graph(kg=kg, ws=ws, task_names=task_names, max_turns=max_turns))
