import re
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

from pydantic import BaseModel

from codekg.models.schema import EdgeType, KnowledgeGraph

STRING_EXPRESSION = r'(?:"[^"]*"|[\w.]+)(?:\s*\+\s*(?:"[^"]*"|[\w.]+))*'
STRING_CONSTANT = re.compile(rf"\bString\s+(\w+)\s*=\s*({STRING_EXPRESSION})\s*;")
PROPERTY_CALL = re.compile(rf"\bget(?:Property|String)\(\s*({STRING_EXPRESSION})\s*[,)]")
JAVA_COMMENT = re.compile(r"/\*.*?\*/|^\s*//[^\n]*", re.DOTALL | re.MULTILINE)
SCRIPT_EXPORT = re.compile(r"^\s*export\s+KB_(\w+)=\$\{?(\w+)", re.MULTILINE)
DOCKERFILE_ENV = re.compile(r"^ENV\s+(KB_(org_killbill_\w+))=", re.MULTILINE)


class ExpectedLink(BaseModel):
    source: str
    setting: str
    file: str
    line: int


class LinkScore(BaseModel):
    found: int
    expected: int
    agent_edges: int
    agent_edges_not_expected: list[str]
    missed: list[str]


def resolve(expression: str, constants: dict[str, set[str]]) -> str | None:
    parts: list[str] = []
    for term in re.split(r"\s*\+\s*", expression.strip()):
        if term.startswith('"'):
            parts.append(term[1:-1])
        else:
            values = constants[term.split(".")[-1]]
            value = resolve(next(iter(values)), constants) if len(values) == 1 else None
            if value is None:
                return None
            else:
                parts.append(value)
    return "".join(parts)


def module_artifact(java_file: Path) -> str:
    pom = next(folder / "pom.xml" for folder in java_file.parents if (folder / "pom.xml").exists())
    artifact = ElementTree.parse(pom).findtext("{*}artifactId")
    assert artifact is not None
    return artifact


def expected_reads(workspace: Path) -> list[ExpectedLink]:
    sources = {
        path: JAVA_COMMENT.sub(lambda m: "\n" * m.group().count("\n"), path.read_text(encoding="utf-8"))
        for path in sorted(workspace.glob("*/**/src/main/**/*.java"))
        if "platform-test" not in path.parts
    }
    shared: dict[str, set[str]] = defaultdict(set)
    for text in sources.values():
        for name, value in STRING_CONSTANT.findall(text):
            shared[name].add(value)
    links: dict[tuple[str, str], ExpectedLink] = {}
    for path, text in sources.items():
        constants = defaultdict(set, shared)
        constants.update({name: {value} for name, value in STRING_CONSTANT.findall(text)})
        for call in PROPERTY_CALL.finditer(text):
            setting = resolve(call.group(1), constants)
            if setting is not None and setting.startswith("org.killbill."):
                module = module_artifact(path)
                line = text[: call.start(1)].count("\n") + 1
                link = ExpectedLink(source=module, setting=setting, file=str(path.relative_to(workspace)), line=line)
                links.setdefault((module, setting), link)
            else:
                continue
    return list(links.values())


def expected_writes(workspace: Path) -> list[ExpectedLink]:
    links: dict[tuple[str, str], ExpectedLink] = {}
    docker = workspace / "killbill-cloud" / "docker" / "templates" / "killbill"
    for path in [*sorted(docker.rglob("setenv2.sh")), *sorted(docker.rglob("Dockerfile.template"))]:
        text = path.read_text(encoding="utf-8")
        exports = [(m.group(2), m.group(1), m.start(1)) for m in SCRIPT_EXPORT.finditer(text)]
        envs = [(m.group(1), m.group(2), m.start(1)) for m in DOCKERFILE_ENV.finditer(text)]
        for variable, key, position in exports + envs:
            setting = key.replace("_", ".")
            line = text[:position].count("\n") + 1
            link = ExpectedLink(source=variable, setting=setting, file=str(path.relative_to(workspace)), line=line)
            links.setdefault((variable, setting), link)
    return list(links.values())


def score_links(graph: KnowledgeGraph, expected: list[ExpectedLink], edge_type: EdgeType) -> LinkScore:
    present: dict[tuple[str, str], str] = {}
    for edge in graph.edges:
        if edge.type == edge_type and edge.target.startswith("cfg:"):
            present[(edge.source.split(":")[-1], edge.target.removeprefix("cfg:").lower())] = edge.provenance.extractor
        else:
            continue
    wanted = {(link.source, link.setting.lower()): link for link in expected}
    from_patterns = [pair for pair, extractor in present.items() if extractor == "llm_conventions_agent"]
    return LinkScore(
        found=len(wanted.keys() & present.keys()),
        expected=len(wanted),
        agent_edges=len(from_patterns),
        agent_edges_not_expected=sorted(f"{s} -> {t}" for s, t in from_patterns if (s, t) not in wanted),
        missed=sorted(f"{link.source} -> {link.setting}" for pair, link in wanted.items() if pair not in present),
    )


def summarize_links(graphs: dict[str, KnowledgeGraph], reads: list[ExpectedLink], writes: list[ExpectedLink]) -> str:
    lines = ["| Graph | Link | Found | Expected | Pattern edges | Not in the checklist |", "|---|---|---|---|---|---|"]
    missed: list[str] = []
    for name, graph in graphs.items():
        for label, expected, edge_type in (
            ("code reads a setting", reads, EdgeType.ACCESSES),
            ("deploy file sets a setting", writes, EdgeType.CONFIGURES),
        ):
            score = score_links(graph, expected, edge_type)
            lines.append(
                f"| {name} | {label} | {score.found} | {score.expected} | {score.agent_edges} "
                f"| {', '.join(score.agent_edges_not_expected) or 'none'} |"
            )
            missed += [f"\n{name}, {label}, missed:\n", *(f"- {link}" for link in score.missed or ["none"])]
    return "\n".join([*lines, *missed]) + "\n"
