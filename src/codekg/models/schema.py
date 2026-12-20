from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Plane(str, Enum):
    DESIGN = "design"
    BUILD = "build"
    DEPLOY = "deploy"
    CROSS_PLANE = "cross_plane"


class ExtractionMethod(str, Enum):
    DETERMINISTIC = "deterministic"
    LLM_INFERRED = "llm_inferred"
    HYBRID = "hybrid"


class NodeType(str, Enum):
    # design
    REPOSITORY = "Repository"
    SUBSYSTEM = "Subsystem"
    CODE_MODULE = "CodeModule"
    INTERFACE = "Interface"
    EVENT = "Event"
    DATA_STORE = "DataStore"
    # build
    BUILD_PIPELINE = "BuildPipeline"
    ARTIFACT = "Artifact"
    # deploy
    RUNTIME_SERVICE = "RuntimeService"
    CONFIG_ITEM = "ConfigItem"
    INFRA_DEPENDENCY = "InfraDependency"


NODE_PLANES: dict[NodeType, Plane] = {
    NodeType.REPOSITORY: Plane.DESIGN,
    NodeType.SUBSYSTEM: Plane.DESIGN,
    NodeType.CODE_MODULE: Plane.DESIGN,
    NodeType.INTERFACE: Plane.DESIGN,
    NodeType.EVENT: Plane.DESIGN,
    NodeType.DATA_STORE: Plane.DESIGN,
    NodeType.BUILD_PIPELINE: Plane.BUILD,
    NodeType.ARTIFACT: Plane.BUILD,
    NodeType.RUNTIME_SERVICE: Plane.DEPLOY,
    NodeType.CONFIG_ITEM: Plane.DEPLOY,
    NodeType.INFRA_DEPENDENCY: Plane.DEPLOY,
}


class EdgeType(str, Enum):
    CONTAINS = "CONTAINS"
    DEPENDS_ON = "DEPENDS_ON"
    PROVIDES = "PROVIDES"
    USES = "USES"
    ACCESSES = "ACCESSES"
    CONFIGURES = "CONFIGURES"
    BUILDS = "BUILDS"
    RUNS = "RUNS"
    RELATES_TO = "RELATES_TO"


class Evidence(BaseModel):
    repo: str
    file_path: str
    line_start: int | None = None
    line_end: int | None = None


class Provenance(BaseModel):
    method: ExtractionMethod
    extractor: str
    evidence: list[Evidence] = Field(min_length=1)


class Node(BaseModel):
    id: str
    type: NodeType
    kind: str | None = None
    plane: Plane
    name: str
    summary: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)
    provenance: Provenance


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: EdgeType
    plane: Plane
    description: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)
    provenance: Provenance


class KnowledgeGraph(BaseModel):
    schema_version: str = "2.0"
    repos: dict[str, str] = Field(default_factory=dict)
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    run_metrics: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class Endpoint:
    sources: frozenset[NodeType]
    targets: frozenset[NodeType]
    required: dict[str, frozenset[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class EdgeRule:
    meaning: str
    endpoints: tuple[Endpoint, ...]
    needs_description: bool = False


def types(*names: NodeType) -> frozenset[NodeType]:
    return frozenset(names)


ACCESS_MODES = frozenset({"read", "write", "read_write"})

EDGE_RULES: dict[EdgeType, EdgeRule] = {
    EdgeType.CONTAINS: EdgeRule(
        meaning="A is made of B.",
        endpoints=(
            Endpoint(
                types(NodeType.REPOSITORY),
                types(
                    NodeType.CODE_MODULE,
                    NodeType.BUILD_PIPELINE,
                    NodeType.RUNTIME_SERVICE,
                    NodeType.INFRA_DEPENDENCY,
                    NodeType.DATA_STORE,
                ),
            ),
            Endpoint(types(NodeType.SUBSYSTEM), types(NodeType.CODE_MODULE)),
            Endpoint(types(NodeType.CODE_MODULE), types(NodeType.DATA_STORE)),
            Endpoint(
                types(NodeType.ARTIFACT),
                types(NodeType.ARTIFACT),
                {"installed_at": frozenset({"build", "startup"})},
            ),
        ),
    ),
    EdgeType.DEPENDS_ON: EdgeRule(
        meaning="A cannot work as intended without B.",
        endpoints=(
            Endpoint(types(NodeType.CODE_MODULE), types(NodeType.CODE_MODULE, NodeType.INFRA_DEPENDENCY)),
            Endpoint(types(NodeType.RUNTIME_SERVICE), types(NodeType.RUNTIME_SERVICE, NodeType.INFRA_DEPENDENCY)),
            Endpoint(types(NodeType.ARTIFACT), types(NodeType.ARTIFACT, NodeType.INFRA_DEPENDENCY)),
            Endpoint(types(NodeType.INFRA_DEPENDENCY), types(NodeType.INFRA_DEPENDENCY)),
        ),
    ),
    EdgeType.PROVIDES: EdgeRule(
        meaning="A offers B to others: exposes an Interface or publishes an Event.",
        endpoints=(Endpoint(types(NodeType.CODE_MODULE), types(NodeType.INTERFACE, NodeType.EVENT)),),
    ),
    EdgeType.USES: EdgeRule(
        meaning="A calls an Interface or subscribes to an Event.",
        endpoints=(
            Endpoint(
                types(NodeType.CODE_MODULE, NodeType.RUNTIME_SERVICE),
                types(NodeType.INTERFACE, NodeType.EVENT),
            ),
        ),
    ),
    EdgeType.ACCESSES: EdgeRule(
        meaning="A reads or writes data or configuration held in B.",
        endpoints=(
            Endpoint(
                types(NodeType.CODE_MODULE),
                types(NodeType.DATA_STORE, NodeType.CONFIG_ITEM),
                {"mode": ACCESS_MODES},
            ),
        ),
    ),
    EdgeType.CONFIGURES: EdgeRule(
        meaning="A sets a value that B uses at build, deploy or start time.",
        endpoints=(
            Endpoint(
                types(NodeType.CONFIG_ITEM),
                types(NodeType.RUNTIME_SERVICE, NodeType.INFRA_DEPENDENCY, NodeType.ARTIFACT, NodeType.CONFIG_ITEM),
            ),
            Endpoint(types(NodeType.CODE_MODULE), types(NodeType.CONFIG_ITEM), {"value": frozenset()}),
        ),
    ),
    EdgeType.BUILDS: EdgeRule(
        meaning="A produces artifact B.",
        endpoints=(
            Endpoint(
                types(NodeType.REPOSITORY, NodeType.CODE_MODULE, NodeType.BUILD_PIPELINE),
                types(NodeType.ARTIFACT),
            ),
        ),
    ),
    EdgeType.RUNS: EdgeRule(
        meaning="Runtime service A executes artifact B.",
        endpoints=(Endpoint(types(NodeType.RUNTIME_SERVICE), types(NodeType.ARTIFACT)),),
    ),
    EdgeType.RELATES_TO: EdgeRule(
        meaning="Fallback: a real relation no other type expresses; the description says what it is and why.",
        endpoints=(Endpoint(frozenset(NodeType), frozenset(NodeType)),),
        needs_description=True,
    ),
}


def edge_violation(edge: Edge, source_type: NodeType, target_type: NodeType) -> str | None:
    rule = EDGE_RULES[edge.type]
    if rule.needs_description and not (edge.description or "").strip():
        return f"{edge.type.value} needs a description"
    matching = [e for e in rule.endpoints if source_type in e.sources and target_type in e.targets]
    if not matching:
        return f"{edge.type.value} does not allow {source_type.value} -> {target_type.value}"
    for name, allowed in matching[0].required.items():
        value = edge.properties.get(name)
        if value is None or value == "" or (allowed and value not in allowed):
            expected = sorted(allowed) if allowed else "a value"
            return f"{edge.type.value} {source_type.value} -> {target_type.value} needs property {name}: {expected}"
    return None


def describe_edge_rules() -> str:
    lines = ["| Type | Meaning | Source -> Target | Required properties |", "|---|---|---|---|"]
    for edge_type, rule in EDGE_RULES.items():
        for endpoint in rule.endpoints:
            sources = "any" if endpoint.sources == frozenset(NodeType) else ", ".join(sorted(t.value for t in endpoint.sources))
            targets = "any" if endpoint.targets == frozenset(NodeType) else ", ".join(sorted(t.value for t in endpoint.targets))
            required = ", ".join(
                f"`{name}`" + (f" in {sorted(allowed)}" if allowed else "") for name, allowed in endpoint.required.items()
            )
            if rule.needs_description:
                required = "non-empty `description`"
            lines.append(f"| {edge_type.value} | {rule.meaning} | {sources} -> {targets} | {required} |")
    return "\n".join(lines)
