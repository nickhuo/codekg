import re
from pathlib import Path

from codekg.conventions.spec import (
    ConventionOutcome,
    EnvMapping,
    EventBus,
    ExtractionPattern,
    NodeRef,
    ProjectConventions,
    TableTemplate,
)
from codekg.extractors.config import property_node
from codekg.extractors.deploy import env_node
from codekg.extractors.java_source import JavaFile, JavaIndex, line_of, load_java_index
from codekg.extractors.maven import ModuleOwners
from codekg.extractors.sql import TableAccesses, table_node
from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import (
    NODE_PLANES,
    EdgeType,
    Evidence,
    ExtractionMethod,
    NodeType,
    Plane,
)

MEMBER_LINE_RE = re.compile(r"^ {4}(?![ }])", re.MULTILINE)
TYPE_DECLARATION_NAME_RE = re.compile(r"\b(?:interface|class)\s+(\w+)\b")
SHELL_CONDITION_RE = re.compile(r"^\s*(if|elif)\s+\[\s+!\s+-z\s+\$\{([A-Z][A-Z0-9_]*)\+x\}\s+\]")
SQL_WRITE_RE = re.compile(r"\b(?:insert\s+into|update\s+<?\w|delete\s+from)\b", re.IGNORECASE)
SQL_READ_RE = re.compile(r"\bselect\b", re.IGNORECASE)
TEMPLATE_FIELD_RE = re.compile(r"\{(\w+)\}")
KIND_PLANES = {"java_property": Plane.DESIGN}


class UnusableConvention(ValueError):
    pass


def apply_conventions(
    spec: ProjectConventions, ws: Workspace, known_planes: dict[str, Plane]
) -> tuple[GraphDelta, list[ConventionOutcome]]:
    builder = DeltaBuilder("llm_conventions_agent", ExtractionMethod.HYBRID)
    owners = ModuleOwners(ws)
    index = load_java_index(ws)
    attempts = [
        *(
            ("event_bus", bus.name, lambda bus=bus: (apply_event_bus(bus, index, owners, builder), 0))
            for bus in spec.event_buses
        ),
        *(
            ("env_mapping", mapping.file_glob, lambda mapping=mapping: (apply_env_mapping(mapping, ws, builder), 0))
            for mapping in spec.env_mappings
        ),
        *(
            (
                "table_template",
                template.file_glob,
                lambda template=template: (apply_table_template(template, ws, owners, builder), 0),
            )
            for template in spec.table_templates
        ),
        *(
            ("pattern", pattern.relation, lambda pattern=pattern: apply_pattern(pattern, ws, owners, known_planes, builder))
            for pattern in spec.patterns
        ),
    ]
    outcomes: list[ConventionOutcome] = []
    for kind, label, attempt in attempts:
        try:
            matches, unknown = attempt()
            error = None if matches else "nothing matched"
            if matches and unknown == matches:
                error = "every match points to a node that does not exist"
            outcomes.append(
                ConventionOutcome(kind=kind, label=label, matches=matches, unknown_endpoints=unknown, error=error)
            )
        except UnusableConvention as problem:
            outcomes.append(ConventionOutcome(kind=kind, label=label, matches=0, error=str(problem)))
    combine_access_modes(builder.delta)
    return builder.delta, outcomes


def combine_access_modes(delta: GraphDelta) -> None:
    modes: dict[str, set[str]] = {}
    for edge in delta.edges:
        if edge.type == EdgeType.ACCESSES and "mode" in edge.properties:
            mode = edge.properties["mode"]
            modes.setdefault(edge.id, set()).update({"read", "write"} if mode == "read_write" else {mode})
    for edge in delta.edges:
        if len(modes.get(edge.id, ())) > 1:
            edge.properties["mode"] = "read_write"


def apply_event_bus(bus: EventBus, index: JavaIndex, owners: ModuleOwners, builder: DeltaBuilder) -> int:
    known_types = set(index.supertypes) | {t for parents in index.supertypes.values() for t in parents}
    roots = set(bus.event_root_types) & known_types
    if not roots:
        raise UnusableConvention("no event root type exists in the code")
    if not bus.publish_methods or not all(re.fullmatch(r"\w+", m) for m in bus.publish_methods):
        raise UnusableConvention("publish_methods must be plain method names")

    events = roots | {t for t in index.supertypes if index.ancestors(t) & roots}
    annotation = re.escape(bus.subscribe_annotation.rpartition(".")[2])
    subscribe_re = re.compile(rf"@{annotation}\b[\s\S]{{0,300}}?\(\s*(?:final\s+)?([A-Z]\w*)\s+\w+\s*\)")
    methods = "|".join(bus.publish_methods)
    publish_re = re.compile(rf"\.(?:{methods})\s*\(\s*(?:new\s+(\w+)\s*[(<]|(\w+)\s*[,)])")

    def event_node(event: str, evidence: Evidence) -> str:
        return builder.node(
            f"evt:bus:{event}",
            NodeType.EVENT,
            "event_base_type" if event in roots else "bus_event",
            Plane.DESIGN,
            event,
            evidence,
            {"bus": bus.name, "supertypes": sorted(index.supertypes.get(event, set()) & events)},
        )

    matches = 0
    subscriptions: list[tuple[str, str, Evidence]] = []
    for java_file in index.files:
        text = java_file.text
        for declaration in TYPE_DECLARATION_NAME_RE.finditer(text):
            if declaration.group(1) in events:
                event_node(declaration.group(1), java_evidence(java_file, declaration.start()))
        module_id = owners.owner(java_file.repo, java_file.path)
        if not module_id:
            continue
        if f"import {bus.subscribe_annotation};" in text:
            for subscription in subscribe_re.finditer(text):
                if subscription.group(1) in events:
                    evidence = java_evidence(java_file, subscription.start())
                    subscriptions.append((module_id, subscription.group(1), evidence))
                    event_node(subscription.group(1), evidence)
        for publish in publish_re.finditer(text):
            created, variable = publish.groups()
            posted = [created] if created else posted_variable_types(text, publish.start(), variable)
            for event in (t for t in posted if t in events):
                matches += 1
                evidence = java_evidence(java_file, publish.start())
                properties = {"bus": bus.name, "resolved": event not in roots}
                builder.edge(
                    module_id, EdgeType.PROVIDES, event_node(event, evidence), Plane.DESIGN, [evidence], properties
                )

    direct = {(module_id, event) for module_id, event, _ in subscriptions}
    for module_id, event, evidence in subscriptions:
        builder.edge(module_id, EdgeType.USES, f"evt:bus:{event}", Plane.DESIGN, [evidence])
        subtypes = {e for e in events if event in index.ancestors(e)} if bus.subscribers_receive_subtypes else set()
        for subtype in sorted(subtypes):
            if (module_id, subtype) not in direct:
                properties = {"via_supertype": event}
                builder.edge(module_id, EdgeType.USES, f"evt:bus:{subtype}", Plane.DESIGN, [evidence], properties)
    return matches + len(subscriptions)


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


def compile_pattern(pattern: str, groups: set[str]) -> re.Pattern[str]:
    try:
        compiled = re.compile(pattern, re.MULTILINE)
    except re.error as problem:
        raise UnusableConvention(f"invalid regular expression: {problem}") from problem
    missing = sorted(groups - set(compiled.groupindex))
    if missing:
        raise UnusableConvention(f"missing named groups: {missing}")
    return compiled


def matching_files(ws: Workspace, file_glob: str) -> list[tuple[str, Path]]:
    files = [
        (repo, path)
        for repo in ws.repos
        for path in sorted(ws.repo_path(repo).glob(file_glob))
        if path.is_file() and not {"test", "tests", "spec"}.intersection(path.relative_to(ws.repo_path(repo)).parts[:-1])
    ]
    if not files:
        raise UnusableConvention("file_glob matches no file")
    return files


def apply_env_mapping(mapping: EnvMapping, ws: Workspace, builder: DeltaBuilder) -> int:
    pattern = compile_pattern(mapping.line_pattern, {"env", "key"})
    matches = 0
    for repo, path in matching_files(ws, mapping.file_glob):
        checked_variables: list[str] = []
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            condition = SHELL_CONDITION_RE.match(line)
            if condition:
                checked_variables = [*(checked_variables if condition.group(1) == "elif" else []), condition.group(2)]
            elif line.strip() == "fi":
                checked_variables = []
            found = pattern.search(line)
            if not found:
                continue
            matches += 1
            variable, key = found.group("env"), found.group("key")
            if mapping.key_transform == "underscore_to_dot":
                key = key.replace("_", ".")
            evidence = Evidence(repo=repo, file_path=ws.rel_path(repo, path), line_start=line_no)
            properties: dict[str, str | list[str]] = {"via": "project env mapping convention"}
            if len(checked_variables) > 1 and checked_variables[-1] == variable:
                properties["when_unset"] = checked_variables[:-1]
            env_id = env_node(builder, variable, evidence)
            property_id = property_node(builder, mapping.key_prefix + key, evidence)
            builder.edge(env_id, EdgeType.CONFIGURES, property_id, Plane.CROSS_PLANE, [evidence], properties)
    return matches


def apply_table_template(
    template: TableTemplate, ws: Workspace, owners: ModuleOwners, builder: DeltaBuilder
) -> int:
    table_re = compile_pattern(template.table_pattern, {"table"})
    history_re = compile_pattern(template.history_table_pattern, {"table"}) if template.history_table_pattern else None
    full_access_re = compile_pattern(template.full_access_pattern, set()) if template.full_access_pattern else None
    accesses = TableAccesses()
    for repo, path in matching_files(ws, template.file_glob):
        content = path.read_text(encoding="utf-8", errors="ignore")
        module_id = owners.owner(repo, path)
        table = table_re.search(content)
        if not module_id or not table:
            continue
        rel = ws.rel_path(repo, path)
        evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(content, table.start()))
        full_access = full_access_re is not None and full_access_re.search(content) is not None
        writes = full_access or SQL_WRITE_RE.search(content) is not None
        reads = full_access or not writes or SQL_READ_RE.search(content) is not None
        modes = {mode for mode, used in (("read", reads), ("write", writes)) if used}
        accesses.record(module_id, table.group("table"), modes, evidence)
        history = history_re.search(content) if history_re else None
        if history:
            table_node(builder, table.group("table"), evidence, {"history_table": history.group("table")})
            if full_access:
                history_evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(content, history.start()))
                accesses.record(module_id, history.group("table"), {"write"}, history_evidence)
    accesses.write_edges(builder)
    return len(accesses.by_module_and_table)


def apply_pattern(
    pattern: ExtractionPattern,
    ws: Workspace,
    owners: ModuleOwners,
    known_planes: dict[str, Plane],
    builder: DeltaBuilder,
) -> tuple[int, int]:
    match_re = compile_pattern(pattern.match_pattern, set())
    filter_re = compile_pattern(pattern.file_filter, set()) if pattern.file_filter else None
    templates = [pattern.source.id, pattern.target.id, *pattern.properties.values()]
    fields = {field for template in templates for field in TEMPLATE_FIELD_RE.findall(template)}
    missing = sorted(fields - set(match_re.groupindex) - {"module"})
    if missing:
        raise UnusableConvention(f"templates use fields that are not named groups: {missing}")
    planes = dict(known_planes)
    matches = 0
    unknown = 0
    for repo, path in matching_files(ws, pattern.file_glob):
        content = path.read_text(encoding="utf-8", errors="ignore")
        if filter_re is not None and not filter_re.search(content):
            continue
        module_id = owners.owner(repo, path)
        if "module" in fields and module_id is None:
            continue
        rel = ws.rel_path(repo, path)
        for found in match_re.finditer(content):
            values = {
                name: transform_group(value or "", pattern.group_transforms.get(name))
                for name, value in found.groupdict().items()
            } | {"module": module_id or ""}
            evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(content, found.start()))
            source_id = pattern_node(pattern.source, values, evidence, builder, planes)
            target_id = pattern_node(pattern.target, values, evidence, builder, planes)
            matches += 1
            if source_id not in planes or target_id not in planes:
                unknown += 1
                continue
            plane = planes[source_id] if planes[source_id] == planes[target_id] else Plane.CROSS_PLANE
            properties = {name: template.format(**values) for name, template in pattern.properties.items()}
            builder.edge(source_id, pattern.edge_type, target_id, plane, [evidence], properties)
    return matches, unknown


def transform_group(value: str, transform: str | None) -> str:
    if transform == "underscore_to_dot":
        return value.replace("_", ".")
    if transform == "lower":
        return value.lower()
    return value


def pattern_node(
    ref: NodeRef, values: dict[str, str], evidence: Evidence, builder: DeltaBuilder, planes: dict[str, Plane]
) -> str:
    node_id = ref.id.format(**values)
    if ref.kind is not None and node_id not in planes:
        planes[node_id] = KIND_PLANES.get(ref.kind, NODE_PLANES[ref.type])
        builder.node(node_id, ref.type, ref.kind, planes[node_id], node_id.split(":")[-1], evidence)
    return node_id
