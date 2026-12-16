import difflib
import random
import re
import subprocess
from dataclasses import dataclass

from codekg.evaluation.harbor_tasks import ImpactTask
from codekg.ingest.workspace import Workspace

DEFINITION_RE = re.compile(r'@Config\(\s*"(org\.killbill\.[\w.]+)"\s*\)')
GETTER_RE = re.compile(r"^\s*(?:public |abstract )*[\w<>\[\], .?]+\s+(\w+)\(", re.MULTILINE)
ENV_EXPORT_RE = re.compile(r"export KB_(\w+)=\$\{?(\w+)")
SKIPPED_PATH_PARTS = ("/src/test/", "/test/", "/spec/")
SKIPPED_SUFFIXES = (".md", ".adoc")
AFFECTED_FILES_RANGE = range(3, 13)
TASK_COUNT = 5
SAMPLE_SEED = 7


@dataclass(frozen=True)
class Setting:
    name: str
    defined_in: str
    getter: str


def read_sources(ws: Workspace) -> dict[str, str]:
    sources: dict[str, str] = {}
    for repo in ws.repos:
        text_files = subprocess.run(
            ["git", "grep", "-Il", "", "HEAD"], cwd=ws.repo_path(repo), check=True, capture_output=True, text=True
        ).stdout
        for line in text_files.splitlines():
            path = line.removeprefix("HEAD:")
            if not any(part in f"/{path}" for part in SKIPPED_PATH_PARTS) and not path.endswith(SKIPPED_SUFFIXES):
                sources[f"{repo}/{path}"] = (ws.repo_path(repo) / path).read_text(encoding="utf-8", errors="ignore")
    return sources


def defined_settings(sources: dict[str, str]) -> list[Setting]:
    settings: dict[str, Setting] = {}
    for path, text in sources.items():
        if "/src/main/" not in path:
            continue
        for definition in DEFINITION_RE.finditer(text):
            getter = GETTER_RE.search(text, text.index("\n", definition.end()) + 1)
            if getter:
                settings.setdefault(definition.group(1), Setting(definition.group(1), path, getter.group(1)))
    return sorted(settings.values(), key=lambda s: s.name)


def affected_files(setting: Setting, sources: dict[str, str], variables: set[str]) -> list[str]:
    spellings = [
        rf"(?<![\w.]){re.escape(setting.name)}(?![\w.]*\w)",
        rf"KB_{setting.name.replace('.', '_')}\b",
        rf"\b{setting.getter}\(",
        *(rf"\b{variable}\b" for variable in variables),
    ]
    mention = re.compile("|".join(spellings))
    return sorted(path for path, text in sources.items() if path != setting.defined_in and mention.search(text))


def deletion_diff(setting: Setting, text: str) -> str:
    path = setting.defined_in.split("/", 1)[1]
    remaining = re.sub(rf'\n[ \t]*@Config\("{re.escape(setting.name)}"\)[^;]*;\n', "", text)
    return "".join(
        difflib.unified_diff(text.splitlines(True), remaining.splitlines(True), f"a/{path}", f"b/{path}")
    )


def draw_setting_tasks(ws: Workspace) -> list[ImpactTask]:
    sources = read_sources(ws)
    variables: dict[str, set[str]] = {}
    for text in sources.values():
        for key, variable in ENV_EXPORT_RE.findall(text):
            variables.setdefault(key.replace("_", "."), set()).add(variable)
    eligible: dict[Setting, list[str]] = {}
    for setting in defined_settings(sources):
        files = affected_files(setting, sources, variables.get(setting.name, set()))
        crosses_repositories = any(f.split("/")[0] != setting.defined_in.split("/")[0] for f in files)
        if crosses_repositories and len(files) in AFFECTED_FILES_RANGE:
            eligible[setting] = files
    drawn = random.Random(SAMPLE_SEED).sample(list(eligible), TASK_COUNT)
    return [
        ImpactTask(
            id=setting.name.removeprefix("org.killbill.").replace(".", "_"),
            seed_file=setting.defined_in,
            seed_diff=deletion_diff(setting, sources[setting.defined_in]),
            affected_files=eligible[setting],
        )
        for setting in sorted(drawn, key=lambda s: s.name)
    ]
