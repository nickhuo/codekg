import re
from dataclasses import dataclass, field
from pathlib import Path

from codekg.conventions.spec import (
    ConventionOutcome,
    EnvMapping,
    EventBus,
    ProjectConventions,
    TableTemplate,
)
from codekg.extractors.config import env_node, property_node
from codekg.extractors.java_source import JavaFile, JavaIndex, line_of, load_java_index
from codekg.extractors.maven_utils import resolve_owning_module_id
from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    ExtractionMethod,
    Node,
    NodeType,
    Plane,
    Provenance,
)

EXTRACTOR = "llm_conventions_agent"
MEMBER_LINE_RE = re.compile(r"^ {4}(?![ }])", re.MULTILINE)
TYPE_DECLARATION_NAME_RE = re.compile(r"\b(?:interface|class)\s+(\w+)\b")
SHELL_CONDITION_RE = re.compile(r"^\s*(if|elif)\s+\[\s+!\s+-z\s+\$\{([A-Z][A-Z0-9_]*)\+x\}\s+\]")
SQL_WRITE_RE = re.compile(r"\b(?:insert\s+into|update\s+<?\w|delete\s+from)\b", re.IGNORECASE)
SQL_READ_RE = re.compile(r"\bselect\b", re.IGNORECASE)


@dataclass
class Access:
    modes: set[str] = field(default_factory=set)
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class Collected:
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)


def provenance(evidence: list[Evidence]) -> Provenance:
    return Provenance(
        method=ExtractionMethod.HYBRID,
        extractor=EXTRACTOR,
        evidence=sorted(evidence, key=lambda e: (e.repo, e.file_path, e.line_start or 0))[:5],
    )


def make_edge(
    source: str,
    target: str,
    edge_type: EdgeType,
    plane: Plane,
    properties: dict[str, str | bool | list[str]],
    evidence: list[Evidence],
) -> Edge:
    return Edge(
        id=f"{source}--{edge_type.value}-->{target}",
        source=source,
        target=target,
        type=edge_type,
        plane=plane,
        properties=properties,
        provenance=provenance(evidence),
    )


def apply_conventions(spec: ProjectConventions, ws: Workspace) -> tuple[GraphDelta, list[ConventionOutcome]]:
    collected = Collected()
    outcomes: list[ConventionOutcome] = []
    index = load_java_index(ws)
    module_of = ModuleResolver(ws)
    for position, bus in enumerate(spec.event_buses):
        outcomes.append(apply_event_bus(bus, position, index, module_of, collected))
    for position, mapping in enumerate(spec.env_mappings):
        outcomes.append(apply_env_mapping(mapping, position, ws, collected))
    for position, template in enumerate(spec.table_templates):
        outcomes.append(apply_table_template(template, position, ws, module_of, collected))
    return GraphDelta(extractor=EXTRACTOR, nodes=collected.nodes, edges=collected.edges), outcomes


class ModuleResolver:
    def __init__(self, ws: Workspace) -> None:
        self.ws = ws
        self.caches: dict[str, dict[Path, str | None]] = {}

    def __call__(self, repo: str, path: Path) -> str | None:
        return resolve_owning_module_id(self.ws.repo_path(repo), path, self.caches.setdefault(repo, {}))


def apply_event_bus(
    bus: EventBus, position: int, index: JavaIndex, module_of: ModuleResolver, collected: Collected
) -> ConventionOutcome:
    known_types = set(index.supertypes) | {t for parents in index.supertypes.values() for t in parents}
    roots = set(bus.event_root_types) & known_types
    simple_annotation = bus.subscribe_annotation.rpartition(".")[2]
    annotation_import = f"import {bus.subscribe_annotation};"
    if not roots:
        return ConventionOutcome(kind="event_bus", index=position, matches=0, error="no event root type exists in the code")
    if not bus.publish_methods or not all(re.fullmatch(r"\w+", m) for m in bus.publish_methods):
        return ConventionOutcome(kind="event_bus", index=position, matches=0, error="publish_methods must be plain method names")

    events = roots | {t for t in index.supertypes if index.ancestors(t) & roots}
    descendants: dict[str, set[str]] = {}
    for event in events:
        for ancestor in index.ancestors(event) & events:
            descendants.setdefault(ancestor, set()).add(event)

    def event_node(event: str, evidence: Evidence) -> Node:
        return Node(
            id=f"evt:bus:{event}",
            type=NodeType.EVENT,
            kind="event_base_type" if event in roots else "bus_event",
            plane=Plane.DESIGN,
            name=event,
            properties={"bus": bus.name, "supertypes": sorted(index.supertypes.get(event, set()) & events)},
            provenance=provenance([evidence]),
        )

    subscribe_re = re.compile(
        rf"@{re.escape(simple_annotation)}\b[\s\S]{{0,300}}?\(\s*(?:final\s+)?([A-Z]\w*)\s+\w+\s*\)"
    )
    publish_re = re.compile(
        rf"\.(?:{'|'.join(bus.publish_methods)})\s*\(\s*(?:new\s+(\w+)\s*[(<]|(\w+)\s*[,)])"
    )
    matches = 0
    subscriptions: list[tuple[str, str, Evidence]] = []
    for java_file in index.files:
        text = java_file.text

        for declaration in TYPE_DECLARATION_NAME_RE.finditer(text):
            if declaration.group(1) in events:
                collected.nodes.append(event_node(declaration.group(1), java_evidence(java_file, declaration.start())))
        module_id = module_of(java_file.repo, java_file.path)
        if not module_id:
            continue
        if annotation_import in text:
            for subscription in subscribe_re.finditer(text):
                if subscription.group(1) in events:
                    evidence = java_evidence(java_file, subscription.start())
                    subscriptions.append((module_id, subscription.group(1), evidence))
                    collected.nodes.append(event_node(subscription.group(1), evidence))
        for publish in publish_re.finditer(text):
            posted = [publish.group(1)] if publish.group(1) else posted_variable_types(text, publish.start(), publish.group(2))
            for event in (t for t in posted if t in events):
                matches += 1
                evidence = java_evidence(java_file, publish.start())
                node = event_node(event, evidence)
                collected.nodes.append(node)
                collected.edges.append(
                    make_edge(
                        module_id,
                        node.id,
                        EdgeType.PROVIDES,
                        Plane.DESIGN,
                        {"bus": bus.name, "resolved": event not in roots},
                        [evidence],
                    )
                )

    direct_ids = {f"{module_id}--USES-->evt:bus:{event}" for module_id, event, _ in subscriptions}
    for module_id, event, evidence in subscriptions:
        matches += 1
        collected.edges.append(make_edge(module_id, f"evt:bus:{event}", EdgeType.USES, Plane.DESIGN, {}, [evidence]))
        if not bus.subscribers_receive_subtypes:
            continue
        for subtype in sorted(descendants.get(event, set())):
            if f"{module_id}--USES-->evt:bus:{subtype}" not in direct_ids:
                collected.edges.append(
                    make_edge(
                        module_id,
                        f"evt:bus:{subtype}",
                        EdgeType.USES,
                        Plane.DESIGN,
                        {"via_supertype": event},
                        [evidence],
                    )
                )
    error = None if matches else "no subscriber or publisher matched"
    return ConventionOutcome(kind="event_bus", index=position, matches=matches, error=error)


def java_evidence(java_file: JavaFile, offset: int) -> Evidence:
    return Evidence(repo=java_file.repo, file_path=java_file.rel_path, line_start=line_of(java_file.text, offset))


def posted_variable_types(text: str, call_offset: int, variable: str) -> list[str]:
    member_starts = [m.start() for m in MEMBER_LINE_RE.finditer(text, 0, call_offset)]
    method_text = text[member_starts[-1] if member_starts else 0 : call_offset]
    assigned = re.findall(rf"\b{re.escape(variable)}\s*=\s*new\s+(\w+)\s*[(<]", method_text)
    if assigned:
        return list(dict.fromkeys(assigned))
    declaration = re.compile(rf"\b([A-Z]\w*)(?:<[^<>]*>)?\s+{re.escape(variable)}\s*[=;,)]")
    declared = declaration.findall(method_text) or declaration.findall(text[:call_offset])
    return [declared[-1]] if declared else []


def compile_pattern(pattern: str, groups: set[str], flags: re.RegexFlag = re.NOFLAG) -> re.Pattern[str] | str:
    try:
        compiled = re.compile(pattern, flags)
    except re.error as problem:
        return f"invalid regular expression: {problem}"
    missing = groups - set(compiled.groupindex)
    return f"missing named groups: {sorted(missing)}" if missing else compiled


def glob_files(ws: Workspace, file_glob: str) -> list[tuple[str, Path]]:
    return [
        (repo, path)
        for repo in ws.repos
        for path in sorted(ws.repo_path(repo).glob(file_glob))
        if path.is_file() and ".git" not in path.parts
    ]


def apply_env_mapping(mapping: EnvMapping, position: int, ws: Workspace, collected: Collected) -> ConventionOutcome:
    pattern = compile_pattern(mapping.line_pattern, {"env", "key"})
    if isinstance(pattern, str):
        return ConventionOutcome(kind="env_mapping", index=position, matches=0, error=pattern)
    files = glob_files(ws, mapping.file_glob)
    if not files:
        return ConventionOutcome(kind="env_mapping", index=position, matches=0, error="file_glob matches no file")

    matches = 0
    for repo, path in files:
        rel = ws.rel_path(repo, path)
        earlier_conditions: list[str] = []
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            condition = SHELL_CONDITION_RE.match(line)
            if condition and condition.group(1) == "if":
                earlier_conditions = [condition.group(2)]
            elif condition:
                earlier_conditions.append(condition.group(2))
            elif line.strip() == "fi":
                earlier_conditions = []
            found = pattern.search(line)
            if not found:
                continue
            matches += 1
            raw_key = found.group("key")
            key = mapping.key_prefix + (raw_key.replace("_", ".") if mapping.key_transform == "underscore_to_dot" else raw_key)
            evidence = Evidence(repo=repo, file_path=rel, line_start=line_no)
            env = env_node(found.group("env"), provenance([evidence]))
            prop = property_node(key, provenance([evidence]), None)
            properties: dict[str, str | bool | list[str]] = {"via": "project env mapping convention"}
            if len(earlier_conditions) > 1 and earlier_conditions[-1] == found.group("env"):
                properties["when_unset"] = earlier_conditions[:-1]
            collected.nodes.extend([env, prop])
            collected.edges.append(make_edge(env.id, prop.id, EdgeType.CONFIGURES, Plane.CROSS_PLANE, properties, [evidence]))
    error = None if matches else "line_pattern matches no line"
    return ConventionOutcome(kind="env_mapping", index=position, matches=matches, error=error)


def apply_table_template(
    template: TableTemplate, position: int, ws: Workspace, module_of: ModuleResolver, collected: Collected
) -> ConventionOutcome:
    table_re = compile_pattern(template.table_pattern, {"table"}, re.MULTILINE)
    history_re = (
        compile_pattern(template.history_table_pattern, {"table"}, re.MULTILINE)
        if template.history_table_pattern
        else None
    )
    full_re = compile_pattern(template.full_access_pattern, set(), re.MULTILINE) if template.full_access_pattern else None
    for compiled in (table_re, history_re, full_re):
        if isinstance(compiled, str):
            return ConventionOutcome(kind="table_template", index=position, matches=0, error=compiled)
    assert not isinstance(table_re, str) and not isinstance(history_re, str) and not isinstance(full_re, str)
    files = glob_files(ws, template.file_glob)
    if not files:
        return ConventionOutcome(kind="table_template", index=position, matches=0, error="file_glob matches no file")

    accesses: dict[tuple[str, str], Access] = {}
    for repo, path in files:
        module_id = module_of(repo, path)
        content = path.read_text(encoding="utf-8", errors="ignore")
        table = table_re.search(content)
        if not module_id or not table:
            continue
        rel = ws.rel_path(repo, path)
        full_access = full_re is not None and full_re.search(content) is not None
        modes = {"read", "write"} if full_access else set()
        if SQL_WRITE_RE.search(content):
            modes.add("write")
        if SQL_READ_RE.search(content):
            modes.add("read")
        evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(content, table.start()))
        access = accesses.setdefault((module_id, table.group("table")), Access())
        access.modes.update(modes or {"read"})
        access.evidence.append(evidence)
        history = history_re.search(content) if history_re else None
        if history:
            collected.nodes.append(
                Node(
                    id=f"ds:sql:{table.group('table')}",
                    type=NodeType.DATA_STORE,
                    kind="sql_table",
                    plane=Plane.DESIGN,
                    name=table.group("table"),
                    properties={"history_table": history.group("table")},
                    provenance=provenance([evidence]),
                )
            )
            if full_access:
                history_access = accesses.setdefault((module_id, history.group("table")), Access())
                history_access.modes.add("write")
                history_access.evidence.append(
                    Evidence(repo=repo, file_path=rel, line_start=line_of(content, history.start()))
                )

    for (module_id, table_name), access in accesses.items():
        mode = "read_write" if len(access.modes) > 1 else next(iter(access.modes))
        collected.edges.append(
            make_edge(module_id, f"ds:sql:{table_name}", EdgeType.ACCESSES, Plane.DESIGN, {"mode": mode}, access.evidence)
        )
    error = None if accesses else "table_pattern matches no file owned by a module"
    return ConventionOutcome(kind="table_template", index=position, matches=len(accesses), error=error)
