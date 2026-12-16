from dataclasses import dataclass
from pathlib import Path
from typing import Generic, TypeVar

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from pydantic import BaseModel

OutputT = TypeVar("OutputT", bound=BaseModel)


@dataclass
class AgentRunResult(Generic[OutputT]):
    task_name: str
    output: OutputT
    cost_usd: float
    usage: dict[str, int]


async def run_agent_task(
    task_name: str,
    workspace_dir: Path,
    prompt: str,
    output_model: type[OutputT],
    max_turns: int,
) -> AgentRunResult[OutputT]:
    options = ClaudeAgentOptions(
        cwd=str(workspace_dir),
        tools=["Read", "Grep", "Glob"],
        allowed_tools=["Read", "Grep", "Glob"],
        strict_mcp_config=True,
        env={"ENABLE_CLAUDEAI_MCP_SERVERS": "false"},
        max_turns=max_turns,
        model="claude-opus-5-5",
        effort="medium",
        setting_sources=[],
        output_format={
            "type": "json_schema",
            "schema": output_model.model_json_schema(),
        },
    )

    final_result: ResultMessage | None = None
    async for msg in query(prompt=prompt, options=options):
        if isinstance(msg, ResultMessage):
            final_result = msg

    if final_result is None or final_result.structured_output is None:
        raise RuntimeError(
            f"Agent task '{task_name}' finished without structured {output_model.__name__} output."
        )

    token_counts = {
        name: count
        for name, count in (final_result.usage or {}).items()
        if type(count) is int
    }
    return AgentRunResult(
        task_name=task_name,
        output=output_model.model_validate(final_result.structured_output),
        cost_usd=final_result.total_cost_usd or 0.0,
        usage=token_counts,
    )
