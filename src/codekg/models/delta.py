from typing import Any

from pydantic import BaseModel, Field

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

MAX_EVIDENCE = 5
PropertyValue = str | bool | None | list[str]


class NodePatch(BaseModel):
    target_id: str
    summary: str | None = None
    properties_add: dict[str, Any] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(min_length=1)


class GraphDelta(BaseModel):
    extractor: str
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    node_patches: list[NodePatch] = Field(default_factory=list)


class DeltaBuilder:
    def __init__(self, extractor: str, method: ExtractionMethod = ExtractionMethod.DETERMINISTIC) -> None:
        self.method = method
        self.delta = GraphDelta(extractor=extractor)

    def node(
        self,
        node_id: str,
        node_type: NodeType,
        kind: str,
        plane: Plane,
        name: str,
        evidence: Evidence,
        properties: dict[str, PropertyValue] | None = None,
    ) -> str:
        self.delta.nodes.append(
            Node(
                id=node_id,
                type=node_type,
                kind=kind,
                plane=plane,
                name=name,
                properties=properties or {},
                provenance=self.provenance([evidence]),
            )
        )
        return node_id

    def edge(
        self,
        source: str,
        edge_type: EdgeType,
        target: str,
        plane: Plane,
        evidence: list[Evidence],
        properties: dict[str, PropertyValue] | None = None,
    ) -> None:
        self.delta.edges.append(
            Edge(
                id=f"{source}--{edge_type.value}-->{target}",
                source=source,
                target=target,
                type=edge_type,
                plane=plane,
                properties=properties or {},
                provenance=self.provenance(evidence),
            )
        )

    def provenance(self, evidence: list[Evidence]) -> Provenance:
        ordered = sorted(evidence, key=lambda e: (e.repo, e.file_path, e.line_start or 0))
        return Provenance(method=self.method, extractor=self.delta.extractor, evidence=ordered[:MAX_EVIDENCE])
