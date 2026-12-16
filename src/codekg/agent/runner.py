from dataclasses import dataclass
from pathlib import Path
from typing import Any

from codekg.models.delta import GraphDelta


@dataclass
class AgentRunResult:
    task_name: str
    delta: GraphDelta
    cost_usd: float
    usage: dict[str, Any]


async def run_enrichment_task(
    task_name: str,
    workspace_dir: Path,
    prompt: str,
    max_turns: int = 25,
) -> AgentRunResult:
    """Run a strictly read-only Claude Agent SDK task returning a validated GraphDelta."""
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

    options = ClaudeAgentOptions(
        cwd=str(workspace_dir),
        allowed_tools=["Read", "Grep", "Glob"],
        max_turns=max_turns,
        model="claude-opus-5-5",
        effort="medium",
        setting_sources=[],
        output_format={
            "type": "json_schema",
            "schema": GraphDelta.model_json_schema(),
        },
    )

    final_result: ResultMessage | None = None
    async for msg in query(prompt=prompt, options=options):
        if isinstance(msg, ResultMessage):
            final_result = msg

    if final_result is None or final_result.structured_output is None:
        raise RuntimeError(
            f"Agent task '{task_name}' finished without structured GraphDelta output."
        )

    delta = GraphDelta.model_validate(final_result.structured_output)
    return AgentRunResult(
        task_name=task_name,
        delta=delta,
        cost_usd=float(getattr(final_result, "total_cost_usd", 0.0) or 0.0),
        usage=dict(getattr(final_result, "usage", {}) or {}),
    )
