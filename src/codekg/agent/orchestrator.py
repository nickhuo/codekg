import asyncio
from pathlib import Path
from typing import Awaitable, Callable

from codekg.agent.runner import AgentRunResult, run_enrichment_task
from codekg.agent.tasks import TASK_BUILDERS
from codekg.graph.merger import merge_deltas
from codekg.models.schema import KnowledgeGraph

TaskRunner = Callable[[str, Path, str, int], Awaitable[AgentRunResult]]


async def enrich_graph(
    kg: KnowledgeGraph,
    workspace_dir: Path,
    task_names: list[str] | None = None,
    max_turns: int = 25,
    runner: TaskRunner = run_enrichment_task,
) -> KnowledgeGraph:
    """Run selected LLM enrichment tasks sequentially and merge their GraphDeltas."""
    selected = task_names or ["subsystems", "cross_plane"]
    current_kg = kg
    total_cost = float(current_kg.run_metrics.get("llm_cost_usd", 0.0))
    task_metrics: dict[str, dict] = dict(current_kg.run_metrics.get("agent_tasks", {}))

    for name in selected:
        if name not in TASK_BUILDERS:
            raise ValueError(f"Unknown agent task '{name}'. Available: {list(TASK_BUILDERS)}")
        prompt = TASK_BUILDERS[name](current_kg)
        res = await runner(name, workspace_dir, prompt, max_turns)

        current_kg = merge_deltas(
            repos=current_kg.repos,
            deltas=[res.delta],
            base_graph=current_kg,
        )
        total_cost += res.cost_usd
        task_metrics[name] = {
            "cost_usd": round(res.cost_usd, 6),
            "added_nodes": len(res.delta.nodes),
            "added_edges": len(res.delta.edges),
            "patches": len(res.delta.node_patches),
            "usage": res.usage,
        }

    current_kg.run_metrics["llm_cost_usd"] = round(total_cost, 6)
    current_kg.run_metrics["agent_tasks"] = task_metrics
    return current_kg


def enrich_graph_sync(
    kg: KnowledgeGraph,
    workspace_dir: Path,
    task_names: list[str] | None = None,
    max_turns: int = 25,
) -> KnowledgeGraph:
    return asyncio.run(
        enrich_graph(
            kg=kg,
            workspace_dir=workspace_dir,
            task_names=task_names,
            max_turns=max_turns,
        )
    )
