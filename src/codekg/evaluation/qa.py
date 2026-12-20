import asyncio
import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path
from typing import Literal

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    ToolUseBlock,
    query,
)
from pydantic import BaseModel, TypeAdapter

from codekg.ingest.workspace import Workspace
from codekg.models.schema import KnowledgeGraph

ANSWER_MODEL = "claude-sonnet-5-5"
JUDGE_MODEL = "claude-opus-5-5"
EFFORT = "medium"
ANSWER_TURNS = 40
READ_ONLY_TOOLS = ["Read", "Grep", "Glob"]
CONCURRENCY = 4
GRAPH_MATERIAL = (
    "The folder holds `graph.md`, a knowledge graph of the system: every node and relation, each with the file it "
    "came from. The source code itself is not available."
)
ARM_MATERIAL = {
    "graph": GRAPH_MATERIAL,
    "graph_before": GRAPH_MATERIAL,
    "source": "The folder holds the source of the three repositories: killbill, killbill-platform and killbill-cloud.",
    "none": "You have no files; answer from what you know about Kill Bill.",
}


class FactQuestion(BaseModel):
    id: str
    question: str
    facts: list[str]


class Answer(BaseModel):
    answer: str


class FactVerdict(BaseModel):
    fact: str
    verdict: Literal["found", "missed", "contradicted"]
    reason: str


class Judgement(BaseModel):
    facts: list[FactVerdict]


class QaRun(BaseModel):
    question_id: str
    arm: str
    sample: int
    answer: str
    answer_cost_usd: float
    turns: int
    reads_outside_folder: list[str]
    judgement: Judgement
    judge_cost_usd: float


def load_questions(path: Path) -> list[FactQuestion]:
    return TypeAdapter(list[FactQuestion]).validate_json(path.read_text(encoding="utf-8"))


def render_graph(kg: KnowledgeGraph) -> str:
    lines = ["# Knowledge graph", "", "## Nodes", "", "id | type | name | summary | properties | evidence"]
    for node in kg.nodes:
        evidence = ", ".join(f"{e.repo}/{e.file_path}:{e.line_start or ''}" for e in node.provenance.evidence)
        kind = f"{node.type.value}/{node.kind}" if node.kind else node.type.value
        properties = json.dumps(node.properties, sort_keys=True)
        lines.append(f"{node.id} | {kind} | {node.name} | {node.summary or ''} | {properties} | {evidence}")
    lines += ["", "## Relations", "", "source -TYPE-> target | properties | description | evidence"]
    for edge in kg.edges:
        evidence = ", ".join(f"{e.repo}/{e.file_path}:{e.line_start or ''}" for e in edge.provenance.evidence)
        properties = json.dumps(edge.properties, sort_keys=True)
        lines.append(
            f"{edge.source} -{edge.type.value}-> {edge.target} | {properties} | {edge.description or ''} | {evidence}"
        )
    return "\n".join(lines) + "\n"


def prepare_folders(ws: Workspace, graphs: dict[str, KnowledgeGraph], out: Path) -> dict[str, Path]:
    folders = {arm: out / "folders" / arm for arm in ["none", "source", *graphs]}
    for folder in folders.values():
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    for arm, kg in graphs.items():
        (folders[arm] / "graph.md").write_text(render_graph(kg), encoding="utf-8")
    for name, spec in ws.repos.items():
        archive = subprocess.run(
            ["git", "-C", str(ws.repo_path(name)), "archive", "--format=tar", spec.commit],
            check=True,
            capture_output=True,
        ).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(folders["source"] / name, filter="data")
    return folders


def agent_options(model: str, folder: Path, tools: list[str], max_turns: int, schema: type[BaseModel]) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        cwd=str(folder),
        tools=tools,
        allowed_tools=tools,
        strict_mcp_config=True,
        env={"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "ANTHROPIC_API_KEY": ""},
        max_turns=max_turns,
        model=model,
        effort=EFFORT,
        setting_sources=[],
        output_format={"type": "json_schema", "schema": schema.model_json_schema()},
    )


async def ask(question: FactQuestion, arm: str, folder: Path) -> tuple[Answer, float, int, list[str]]:
    tools = [] if arm == "none" else READ_ONLY_TOOLS
    prompt = f"""You are answering a question about Kill Bill, an open-source billing platform, as its code stands in the
repositories killbill, killbill-platform and killbill-cloud. {ARM_MATERIAL[arm]}

Answer precisely and completely: name exact modules, classes, properties, files and values. Say so when you are not
sure instead of guessing.

Question: {question.question}
"""
    outside: list[str] = []
    root = folder.resolve()
    result: ResultMessage | None = None
    async for message in query(prompt=prompt, options=agent_options(ANSWER_MODEL, folder, tools, ANSWER_TURNS, Answer)):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock):
                    for key in ("file_path", "path"):
                        target = block.input.get(key)
                        if isinstance(target, str) and not Path(folder, target).resolve().is_relative_to(root):
                            outside.append(target)
        if isinstance(message, ResultMessage):
            result = message
    if result is None or result.structured_output is None:
        raise RuntimeError(f"No answer for {question.id} in arm {arm}")
    return Answer.model_validate(result.structured_output), result.total_cost_usd or 0.0, result.num_turns, outside


async def judge(question: FactQuestion, answer: str, folder: Path) -> tuple[Judgement, float]:
    facts = "\n".join(f"- {fact}" for fact in question.facts)
    prompt = f"""You grade an answer against a list of expected facts. For each expected fact, in the given order, say
whether the answer states it (`found`), does not state it (`missed`), or states something that contradicts it
(`contradicted`). A fact counts as found when the answer says the same thing in other words; partial or vaguer
statements count as missed. Give a one-sentence reason for each.

Question: {question.question}

Expected facts:
{facts}

Answer:
{answer}
"""
    result: ResultMessage | None = None
    async for message in query(prompt=prompt, options=agent_options(JUDGE_MODEL, folder, [], 3, Judgement)):
        if isinstance(message, ResultMessage):
            result = message
    if result is None or result.structured_output is None:
        raise RuntimeError(f"No judgement for {question.id}")
    judgement = Judgement.model_validate(result.structured_output)
    assert len(judgement.facts) == len(question.facts), f"{question.id}: judged {len(judgement.facts)} facts"
    return judgement, result.total_cost_usd or 0.0


async def run_all(questions: list[FactQuestion], folders: dict[str, Path], samples: int, out: Path) -> list[QaRun]:
    limit = asyncio.Semaphore(CONCURRENCY)
    runs_dir = out / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    async def one(question: FactQuestion, arm: str, sample: int) -> QaRun:
        path = runs_dir / f"{arm}-{question.id}-{sample}.json"
        if path.exists():
            return QaRun.model_validate_json(path.read_text(encoding="utf-8"))
        async with limit:
            answer, answer_cost, turns, outside = await ask(question, arm, folders[arm])
            judgement, judge_cost = await judge(question, answer.answer, folders["none"])
        run = QaRun(
            question_id=question.id,
            arm=arm,
            sample=sample,
            answer=answer.answer,
            answer_cost_usd=answer_cost,
            turns=turns,
            reads_outside_folder=outside,
            judgement=judgement,
            judge_cost_usd=judge_cost,
        )
        path.write_text(run.model_dump_json(indent=1), encoding="utf-8")
        return run

    jobs = [one(q, arm, i) for arm in folders for q in questions for i in range(samples)]
    return list(await asyncio.gather(*jobs))


def summarize(questions: list[FactQuestion], runs: list[QaRun]) -> str:
    total = sum(len(q.facts) for q in questions)
    arms = list(dict.fromkeys(r.arm for r in runs))
    samples = max(r.sample for r in runs) + 1

    def count(arm: str, verdict: str, question_id: str | None = None) -> float:
        chosen = [r for r in runs if r.arm == arm and question_id in (None, r.question_id)]
        return sum(1 for r in chosen for f in r.judgement.facts if f.verdict == verdict) / samples

    lines = [
        f"| Arm | Facts found (of {total}) | Contradicted | Answer cost per run | Reads outside folder |",
        "|---|---|---|---|---|",
    ]
    for arm in arms:
        chosen = [r for r in runs if r.arm == arm]
        cost = sum(r.answer_cost_usd for r in chosen) / len(chosen)
        outside = sum(len(r.reads_outside_folder) for r in chosen)
        lines.append(
            f"| {arm} | {count(arm, 'found'):.1f} | {count(arm, 'contradicted'):.1f} | ${cost:.3f} | {outside} |"
        )
    lines += ["", "| Question | Facts | " + " | ".join(arms) + " |", "|---|---|" + "---|" * len(arms)]
    for q in questions:
        cells = " | ".join(f"{count(arm, 'found', q.id):.1f}" for arm in arms)
        lines.append(f"| {q.id} | {len(q.facts)} | {cells} |")
    return "\n".join(lines) + "\n"
