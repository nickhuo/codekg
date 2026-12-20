import json
import shutil
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from codekg.models.schema import KnowledgeGraph

GRAPH_MATERIAL = (
    "The folder /workspace holds `graph.md`, a knowledge graph of the system: every node and relation, each with the "
    "file it came from. The source code itself is not available."
)
ARM_MATERIAL = {
    "graph": GRAPH_MATERIAL,
    "graph_before": GRAPH_MATERIAL,
    "source": "The folder /workspace holds the source of the three repositories: killbill, killbill-platform and "
    "killbill-cloud.",
    "none": "You have no files about Kill Bill; answer from what you know.",
}
INSTRUCTION = """You are answering a question about Kill Bill, an open-source billing platform, as its code stands in the
repositories killbill, killbill-platform and killbill-cloud. {material}

Answer precisely and completely: name exact modules, classes, properties, files and values. Say so when you are not
sure instead of guessing. Do not edit any file except your answer.

Write your answer as plain text to /workspace/answer.md.

Question: {question}
"""
TASK_TOML = """schema_version = "1.4"
artifacts = ["/workspace/answer.md"]

[task]
name = "codekg/qa-{question_id}-{arm}"
description = "Answer an architecture question about Kill Bill"
keywords = ["qa", "{arm}"]


[agent]
timeout_sec = 900.0
network_mode = "allowlist"
allowed_hosts = ["api.anthropic.com"]

[verifier]
timeout_sec = 300.0
network_mode = "allowlist"
allowed_hosts = ["api.anthropic.com"]

[verifier.env]
CLAUDE_CODE_OAUTH_TOKEN = "${{CLAUDE_CODE_OAUTH_TOKEN}}"
CLAUDE_FORCE_OAUTH = "1"

[environment]
docker_image = "{image}"
workdir = "/workspace"
cpus = 2
memory_mb = 2048
"""
TEST_SH = """#!/bin/bash
python3 /tests/qa_judge.py /workspace/answer.md /tests/truth.json /logs/verifier /logs/agent/claude-code.txt
"""


class FactQuestion(BaseModel):
    id: str
    question: str
    facts: list[str]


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


def write_qa_tasks(questions: list[FactQuestion], images: dict[str, str], out: Path) -> list[Path]:
    shutil.rmtree(out, ignore_errors=True)
    for arm, image in images.items():
        for question in questions:
            folder = out / f"qa-{arm}" / question.id
            for name in ("tests", "solution", "environment"):
                (folder / name).mkdir(parents=True)
            task_toml = TASK_TOML.format(question_id=question.id, arm=arm, image=image)
            (folder / "task.toml").write_text(task_toml, encoding="utf-8")
            instruction = INSTRUCTION.format(material=ARM_MATERIAL[arm], question=question.question)
            (folder / "instruction.md").write_text(instruction, encoding="utf-8")
            truth = {"question": question.question, "facts": question.facts}
            (folder / "tests" / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
            shutil.copy(Path(__file__).with_name("qa_judge.py"), folder / "tests" / "qa_judge.py")
            (folder / "tests" / "test.sh").write_text(TEST_SH, encoding="utf-8")
            answer = "\n".join(question.facts)
            (folder / "solution" / "solve.sh").write_text(
                f"#!/bin/bash\ncat > /workspace/answer.md <<'ANSWER'\n{answer}\nANSWER\n", encoding="utf-8"
            )
    return [out / f"qa-{arm}" for arm in images]
