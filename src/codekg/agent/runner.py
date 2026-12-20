import hashlib
from pathlib import Path
from typing import Protocol

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
EFFORT = "medium"
MAX_TURNS = 60
READ_ONLY_TOOLS = ["Read", "Grep", "Glob"]


class AgentRun[OutputT: BaseModel](BaseModel):
    request_sha256: str
    cost_usd: float
    usage: dict[str, int]
    output: OutputT


class TaskRunner(Protocol):
    async def __call__[OutputT: BaseModel](
        self, task_name: str, workspace_dir: Path, prompt: str, output_model: type[OutputT]
    ) -> AgentRun[OutputT]: ...


def recorded_runner(recordings_dir: Path, live: bool) -> TaskRunner:
    async def run[OutputT: BaseModel](
        task_name: str, workspace_dir: Path, prompt: str, output_model: type[OutputT]
    ) -> AgentRun[OutputT]:
        path = recordings_dir / f"{task_name}.json"
        request_sha256 = hashlib.sha256(f"{MODEL}\n{EFFORT}\n{prompt}".encode()).hexdigest()
        if path.exists():
            recording = AgentRun[output_model].model_validate_json(path.read_text(encoding="utf-8"))
            if recording.request_sha256 == request_sha256:
                return recording
        if not live:
            raise RuntimeError(f"{path} does not match the current '{task_name}' request. Run `codekg enrich --live`.")
        fresh = await ask_model(task_name, workspace_dir, prompt, output_model, request_sha256)
        recordings_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(fresh.model_dump_json(indent=1) + "\n", encoding="utf-8")
        return fresh

    return run


async def ask_model[OutputT: BaseModel](
    task_name: str, workspace_dir: Path, prompt: str, output_model: type[OutputT], request_sha256: str
) -> AgentRun[OutputT]:
    options = ClaudeAgentOptions(
        cwd=str(workspace_dir),
        tools=READ_ONLY_TOOLS,
        allowed_tools=READ_ONLY_TOOLS,
        strict_mcp_config=True,
        env={"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "ANTHROPIC_API_KEY": ""},
        max_turns=MAX_TURNS,
        model=MODEL,
        effort=EFFORT,
        setting_sources=[],
        output_format={"type": "json_schema", "schema": output_model.model_json_schema()},
    )
    result: ResultMessage | None = None
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            result = message
    if result is None or result.structured_output is None:
        raise RuntimeError(f"Agent task '{task_name}' finished without structured {output_model.__name__} output.")
    return AgentRun[output_model](
        request_sha256=request_sha256,
        cost_usd=result.total_cost_usd or 0.0,
        usage={name: count for name, count in (result.usage or {}).items() if type(count) is int},
        output=output_model.model_validate(result.structured_output),
    )
