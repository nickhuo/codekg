from pydantic import BaseModel, Field

from codekg.conventions.spec import ConventionOutcome, ProjectConventions
from codekg.models.schema import (
    EDGE_RULES,
    EdgeType,
    ExtractionMethod,
    KnowledgeGraph,
    NodeType,
)

MAX_EXAMPLES = 15


class RelationCoverage(BaseModel):
    relation: str
    rule_edges: int
    convention_edges: int
    agent_edges: int
    handling: str | None
    problem: str | None


class GapProbe(BaseModel):
    name: str
    meaning: str
    count: int
    examples: list[str] = Field(default_factory=list)


class CoverageReport(BaseModel):
    relations: list[RelationCoverage]
    probes: list[GapProbe]
    failed_conventions: list[ConventionOutcome]


def relation_name(source: NodeType, edge_type: EdgeType, target: NodeType) -> str:
    return f"{source.value}-{edge_type.value}->{target.value}"


def relation_cells() -> list[str]:
    return [
        relation_name(source, edge_type, target)
        for edge_type, rule in EDGE_RULES.items()
        if edge_type != EdgeType.RELATES_TO
        for endpoint in rule.endpoints
        for source in sorted(endpoint.sources, key=lambda t: t.value)
        for target in sorted(endpoint.targets, key=lambda t: t.value)
    ]


def edge_counts(kg: KnowledgeGraph) -> dict[str, dict[str, int]]:
    types = {n.id: n.type for n in kg.nodes}
    counts: dict[str, dict[str, int]] = {}
    for edge in kg.edges:
        cell = counts.setdefault(relation_name(types[edge.source], edge.type, types[edge.target]), {})
        if edge.provenance.extractor == "llm_conventions_agent":
            origin = "convention"
        elif edge.provenance.method == ExtractionMethod.LLM_INFERRED:
            origin = "agent"
        else:
            origin = "rule"
        cell[origin] = cell.get(origin, 0) + 1
    return counts


def gap_probes(kg: KnowledgeGraph) -> list[GapProbe]:
    nodes = {n.id: n for n in kg.nodes}
    incoming: dict[str, set[EdgeType]] = {}
    outgoing: dict[str, set[EdgeType]] = {}
    outgoing_targets: dict[str, set[NodeType]] = {}
    for edge in kg.edges:
        incoming.setdefault(edge.target, set()).add(edge.type)
        outgoing.setdefault(edge.source, set()).add(edge.type)
        outgoing_targets.setdefault(edge.source, set()).add(nodes[edge.target].type)

    def probe(name: str, meaning: str, found: list[str]) -> GapProbe:
        ordered = sorted(found)
        return GapProbe(name=name, meaning=meaning, count=len(ordered), examples=ordered[:MAX_EXAMPLES])

    def has_in(node_id: str, edge_type: EdgeType) -> bool:
        return edge_type in incoming.get(node_id, set())

    properties = [n for n in kg.nodes if n.kind == "java_property"]
    events = [n for n in kg.nodes if n.type == NodeType.EVENT]
    links = {EdgeType.ACCESSES, EdgeType.PROVIDES, EdgeType.USES}
    return [
        probe(
            "property_set_but_never_read",
            "A Java property is set by a deployment script or bundled file, but no module reads it.",
            [n.name for n in properties if has_in(n.id, EdgeType.CONFIGURES) and not has_in(n.id, EdgeType.ACCESSES)],
        ),
        probe(
            "event_without_publisher",
            "Some module subscribes to the event, but no module publishes it.",
            [n.name for n in events if has_in(n.id, EdgeType.USES) and not has_in(n.id, EdgeType.PROVIDES)],
        ),
        probe(
            "event_without_subscriber",
            "Some module publishes the event, but no module subscribes to it.",
            [n.name for n in events if has_in(n.id, EdgeType.PROVIDES) and not has_in(n.id, EdgeType.USES)],
        ),
        probe(
            "table_without_reader_or_writer",
            "A table is defined, but no module reads or writes it.",
            [n.name for n in kg.nodes if n.type == NodeType.DATA_STORE and not has_in(n.id, EdgeType.ACCESSES)],
        ),
        probe(
            "interface_without_caller",
            "A REST interface is provided, but nothing in the graph calls it.",
            [n.name for n in kg.nodes if n.type == NodeType.INTERFACE and not has_in(n.id, EdgeType.USES)],
        ),
        probe(
            "env_var_not_mapped_to_property",
            "An environment variable is set for an image or service, but is not mapped to any Java property.",
            [
                n.name
                for n in kg.nodes
                if n.kind == "env_var" and NodeType.CONFIG_ITEM not in outgoing_targets.get(n.id, set())
            ],
        ),
        probe(
            "code_module_without_links",
            "A module that packages code reads, writes, provides and uses nothing in the graph.",
            [
                n.name
                for n in kg.nodes
                if n.type == NodeType.CODE_MODULE
                and n.properties.get("packaging") != "pom"
                and not links & outgoing.get(n.id, set())
            ],
        ),
    ]


def coverage_report(
    kg: KnowledgeGraph, spec: ProjectConventions, outcomes: list[ConventionOutcome]
) -> CoverageReport:
    counts = edge_counts(kg)
    findings = {f.relation: f.handling for f in spec.relations}
    relations: list[RelationCoverage] = []
    for cell in relation_cells():
        count = counts.get(cell, {})
        handling = findings.get(cell)
        if handling is None:
            problem = "no finding for this relation"
        elif handling == "pattern" and not count.get("convention"):
            problem = "marked as a pattern, but no convention produced an edge for it"
        elif handling == "rules" and not count.get("rule"):
            problem = "marked as covered by rules, but no rule produced an edge for it"
        else:
            problem = None
        relations.append(
            RelationCoverage(
                relation=cell,
                rule_edges=count.get("rule", 0),
                convention_edges=count.get("convention", 0),
                agent_edges=count.get("agent", 0),
                handling=handling,
                problem=problem,
            )
        )
    return CoverageReport(
        relations=relations,
        probes=gap_probes(kg),
        failed_conventions=[o for o in outcomes if o.error is not None or o.unknown_endpoints],
    )


def render_relations(report: CoverageReport, with_findings: bool) -> str:
    if not with_findings:
        lines = ["| Relation | Edges from rules |", "|---|---|"]
        return "\n".join([*lines, *(f"| `{r.relation}` | {r.rule_edges} |" for r in report.relations)])
    lines = [
        "| Relation | Edges from rules | Edges from conventions | Your handling | Problem |",
        "|---|---|---|---|---|",
    ]
    for r in report.relations:
        lines.append(
            f"| `{r.relation}` | {r.rule_edges} | {r.convention_edges} | {r.handling or ''} | {r.problem or ''} |"
        )
    return "\n".join(lines)


def render_probes(report: CoverageReport) -> str:
    return "\n".join(
        f"- `{p.name}` ({p.count}): {p.meaning}" + (f" Examples: {', '.join(p.examples)}" if p.examples else "")
        for p in report.probes
    )


def render_outcomes(report: CoverageReport) -> str:
    if not report.failed_conventions:
        return "Every convention matched and linked existing nodes."
    return "\n".join(
        f"- {o.kind} `{o.label}`: {o.matches} matches, {o.unknown_endpoints} pointing to missing nodes"
        + (f", error: {o.error}" if o.error else "")
        for o in report.failed_conventions
    )
