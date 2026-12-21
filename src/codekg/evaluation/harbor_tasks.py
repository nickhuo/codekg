import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, TypeAdapter

from codekg.graph.impact import ImpactAnalyzer
from codekg.ingest.workspace import Workspace
from codekg.models.schema import KnowledgeGraph

CLAUDE_CODE_VERSION = "2.1.348"
TASK_TOML = """schema_version = "1.4"
artifacts = ["/workspace/answer.json"]

[task]
name = "codekg/{task_id}-{arm}"
description = "Find the other files an edit affects"
keywords = ["{arm}"]

[agent]
timeout_sec = 900.0
network_mode = "allowlist"
allowed_hosts = ["api.anthropic.com"]

[verifier]
timeout_sec = 60.0

[environment]
docker_image = "{image}"
workdir = "/workspace"
cpus = 2
memory_mb = 2048
"""
INSTRUCTION = """The folder /workspace holds the source of three repositories: killbill, killbill-platform and killbill-cloud.

An engineer is deleting one setting and has already edited the file that defines it; the diff is below. Which other
existing files in the three repositories still use or set this setting, and so need attention? Leave out the file
already edited, tests and documentation.

Work only from the files in /workspace{brief_source}. Do not list files that merely relate to the change, and do not
edit any source file.

Write your answer to /workspace/answer.json as a JSON object with one key, `files`: a list of file paths, each starting
with the repository name, for example `killbill/util/src/...`

# File already edited: {seed_file}

```diff
{seed_diff}
```
"""
CHANGE_INSTRUCTION = """The folder /workspace holds the source of three repositories: killbill, killbill-platform and killbill-cloud.

An engineer is making the change described below and has already edited one file; its diff is shown. Which other
existing files in the three repositories must change together with it? Leave out the file already edited, tests,
documentation, build files and files that would be newly created.

Work only from the files in /workspace{brief_source}. Do not list files that merely relate to the change, and do not
edit any source file.

Write your answer to /workspace/answer.json as a JSON object with one key, `files`: a list of file paths, each starting
with the repository name, for example `killbill/util/src/...`

# Change: {title}

# File already edited: {seed_file}

```diff
{seed_diff}
```
"""
DENIED_TOOLS = (
    "Bash,WebSearch,WebFetch,Task,Agent,Edit,NotebookEdit,Workflow,RemoteTrigger,SendMessage,"
    "ListAgents,Skill,EnterWorktree,ExitWorktree,CronCreate,CronDelete,CronList,ScheduleWakeup,ReportFindings,TaskStop"
)
TEST_SH = """#!/bin/bash
python3 /tests/harbor_score.py /workspace/answer.json /tests/truth.json /logs/verifier
"""


class ImpactTask(BaseModel):
    id: str
    seed_file: str
    seed_diff: str
    affected_files: list[str]
    title: str = ""
    snapshot: dict[str, str] = Field(default_factory=dict)


class PullRequestTask(BaseModel):
    id: str
    issue_title: str
    snapshot: dict[str, str]
    seed_file: str
    seed_diff: str
    required_files: list[str]


class CompilerTruth(BaseModel):
    id: str
    required_files: list[str]


def load_pull_request_tasks(tasks_path: Path, compiler_truth_path: Path) -> list[ImpactTask]:
    tasks = TypeAdapter(list[PullRequestTask]).validate_json(tasks_path.read_text(encoding="utf-8"))
    truth = TypeAdapter(list[CompilerTruth]).validate_json(compiler_truth_path.read_text(encoding="utf-8"))
    compiled = {t.id: t.required_files for t in truth}
    return [
        ImpactTask(
            id=task.id,
            seed_file=task.seed_file,
            seed_diff=task.seed_diff,
            affected_files=[f for f in compiled.get(task.id, task.required_files) if f != task.seed_file],
            title=task.issue_title,
            snapshot=task.snapshot,
        )
        for task in tasks
    ]


def load_tasks(path: Path) -> list[ImpactTask]:
    return TypeAdapter(list[ImpactTask]).validate_json(path.read_text(encoding="utf-8"))


def save_tasks(tasks: list[ImpactTask], path: Path) -> None:
    path.write_text(json.dumps([task.model_dump() for task in tasks], indent=1) + "\n", encoding="utf-8")


def build_files_image(dockerfile: Path, files: dict[str, str]) -> str:
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]
    image = f"codekg-eval:{CLAUDE_CODE_VERSION}-files-{digest}"
    with tempfile.TemporaryDirectory() as folder:
        context = Path(folder)
        shutil.copy(dockerfile, context / "Dockerfile")
        (context / "repos").mkdir()
        for name, text in files.items():
            (context / "repos" / name).write_text(text, encoding="utf-8")
        subprocess.run(
            ["docker", "build", "-q", "-t", image, "--build-arg", f"CLAUDE_CODE_VERSION={CLAUDE_CODE_VERSION}", "."],
            check=True,
            cwd=context,
        )
    return image


def build_image(ws: Workspace, dockerfile: Path, snapshot: dict[str, str]) -> str:
    commits = {name: snapshot.get(name, spec.commit) for name, spec in ws.repos.items()}
    digest = hashlib.sha256(json.dumps(commits, sort_keys=True).encode()).hexdigest()[:12]
    image = f"codekg-eval:{CLAUDE_CODE_VERSION}-{digest}"
    with tempfile.TemporaryDirectory() as folder:
        context = Path(folder)
        shutil.copy(dockerfile, context / "Dockerfile")
        for name, commit in commits.items():
            repo = str(ws.repo_path(name))
            if subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{commit}^{{commit}}"], check=False, capture_output=True).returncode:
                subprocess.run(["git", "-C", repo, "fetch", "-q", "origin", commit], check=True)
            archive = subprocess.run(
                ["git", "-C", repo, "archive", "--format=tar", commit], check=True, capture_output=True
            ).stdout
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(context / "repos" / name, filter="data")
        subprocess.run(
            ["docker", "build", "-q", "-t", image, "--build-arg", f"CLAUDE_CODE_VERSION={CLAUDE_CODE_VERSION}", "."],
            check=True,
            cwd=context,
        )
    return image


def write_tasks(
    tasks: list[ImpactTask], arms: dict[str, KnowledgeGraph | None], images: dict[str, str], out: Path
) -> list[Path]:
    analyzers = {arm: ImpactAnalyzer(kg) for arm, kg in arms.items() if kg is not None}
    shutil.rmtree(out, ignore_errors=True)
    for arm in arms:
        for task in tasks:
            brief = ""
            if arm in analyzers:
                brief = "\n" + analyzers[arm].brief(*task.seed_file.split("/", 1), task.seed_diff)
            template = CHANGE_INSTRUCTION if task.title else INSTRUCTION
            instruction = template.format(
                brief_source=" and the graph notes at the end" if brief else "",
                title=task.title,
                seed_file=task.seed_file,
                seed_diff=task.seed_diff,
            )
            answer = json.dumps({"files": task.affected_files}, indent=1)
            folder = out / f"impact-{arm}" / task.id
            for name in ("tests", "solution", "environment"):
                (folder / name).mkdir(parents=True)
            task_toml = TASK_TOML.format(task_id=task.id, arm=arm, image=images[task.id])
            (folder / "task.toml").write_text(task_toml, encoding="utf-8")
            (folder / "instruction.md").write_text(instruction + brief, encoding="utf-8")
            (folder / "tests" / "truth.json").write_text(
                json.dumps({"seed_file": task.seed_file, "affected_files": task.affected_files}, indent=1), encoding="utf-8"
            )
            shutil.copy(Path(__file__).with_name("harbor_score.py"), folder / "tests" / "harbor_score.py")
            (folder / "tests" / "test.sh").write_text(TEST_SH, encoding="utf-8")
            (folder / "solution" / "solve.sh").write_text(
                f"#!/bin/bash\ncat > /workspace/answer.json <<'JSON'\n{answer}\nJSON\n", encoding="utf-8"
            )
    return [out / f"impact-{arm}" for arm in arms]


def write_job(out: Path, datasets: list[Path], samples: int) -> None:
    job = {
        "jobs_dir": str(Path("jobs").resolve()),
        "n_samples": samples,
        "n_concurrent_trials": 3,
        "datasets": [{"path": str(path.resolve())} for path in datasets],
        "agents": [
            {
                "name": "claude-code",
                "model_name": "anthropic/claude-sonnet-5-5",
                "kwargs": {
                    "version": CLAUDE_CODE_VERSION,
                    "reasoning_effort": "medium",
                    "max_turns": 40,
                    "max_budget_usd": "2.0",
                    "disallowed_tools": DENIED_TOOLS,
                },
                "env": {"CLAUDE_FORCE_OAUTH": "${CLAUDE_FORCE_OAUTH:-1}", "CLAUDE_CODE_OAUTH_TOKEN": "${CLAUDE_CODE_OAUTH_TOKEN}"},
            }
        ],
    }
    (out / "job.yaml").write_text(yaml.safe_dump(job, sort_keys=False), encoding="utf-8")
