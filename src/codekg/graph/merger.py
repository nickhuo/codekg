from codekg.models.delta import GraphDelta, NodePatch
from codekg.models.schema import (
    Edge,
    Evidence,
    ExtractionMethod,
    KnowledgeGraph,
    Node,
    Provenance,
)

_PRIORITY = {
    ExtractionMethod.DETERMINISTIC: 3,
    ExtractionMethod.HYBRID: 2,
    ExtractionMethod.LLM_INFERRED: 1,
}


def _merge_evidence(a: list[Evidence], b: list[Evidence]) -> list[Evidence]:
    seen = {
        (e.repo, e.file_path, e.line_start, e.line_end): e for e in (*a, *b)
    }
    return sorted(
        seen.values(),
        key=lambda e: (e.repo, e.file_path, e.line_start or 0, e.line_end or 0),
    )


def _merge_provenance(a: Provenance, b: Provenance) -> Provenance:
    method = a.method if a.method == b.method else ExtractionMethod.HYBRID
    winner = a if _PRIORITY[a.method] >= _PRIORITY[b.method] else b
    return Provenance(
        method=method,
        extractor=winner.extractor,
        evidence=_merge_evidence(a.evidence, b.evidence),
    )


def _merge_node(existing: Node, incoming: Node) -> Node:
    high, low = (
        (existing, incoming)
        if _PRIORITY[existing.provenance.method] >= _PRIORITY[incoming.provenance.method]
        else (incoming, existing)
    )
    return Node(
        id=high.id,
        type=high.type,
        kind=high.kind or low.kind,
        plane=high.plane,
        name=high.name,
        summary=high.summary or low.summary,
        properties={**low.properties, **high.properties},
        provenance=_merge_provenance(existing.provenance, incoming.provenance),
    )


def _merge_edge(existing: Edge, incoming: Edge) -> Edge:
    high, low = (
        (existing, incoming)
        if _PRIORITY[existing.provenance.method] >= _PRIORITY[incoming.provenance.method]
        else (incoming, existing)
    )
    return Edge(
        id=high.id,
        source=high.source,
        target=high.target,
        type=high.type,
        plane=high.plane,
        description=high.description or low.description,
        properties={**low.properties, **high.properties},
        provenance=_merge_provenance(existing.provenance, incoming.provenance),
    )


def merge_deltas(
    repos: dict[str, str],
    deltas: list[GraphDelta],
    base_graph: KnowledgeGraph | None = None,
) -> KnowledgeGraph:
    nodes: dict[str, Node] = {n.id: n for n in (base_graph.nodes if base_graph else [])}
    edges: dict[str, Edge] = {e.id: e for e in (base_graph.edges if base_graph else [])}
    metrics = dict(base_graph.run_metrics) if base_graph else {}
    patches: list[NodePatch] = []

    for delta in deltas:
        for node in delta.nodes:
            nodes[node.id] = _merge_node(nodes[node.id], node) if node.id in nodes else node
        patches.extend(delta.node_patches)

    dropped_patches = 0
    for patch in patches:
        if patch.target_id not in nodes:
            dropped_patches += 1
            continue
        cur = nodes[patch.target_id]
        nodes[patch.target_id] = cur.model_copy(
            update={
                "summary": cur.summary or patch.summary,
                "properties": {**patch.properties_add, **cur.properties},
                "provenance": Provenance(
                    method=(
                        ExtractionMethod.HYBRID
                        if cur.provenance.method == ExtractionMethod.DETERMINISTIC
                        else cur.provenance.method
                    ),
                    extractor=cur.provenance.extractor,
                    evidence=_merge_evidence(cur.provenance.evidence, patch.evidence),
                ),
            }
        )

    dropped_edges = 0
    for delta in deltas:
        for edge in delta.edges:
            if edge.source not in nodes or edge.target not in nodes:
                dropped_edges += 1
                continue
            edges[edge.id] = _merge_edge(edges[edge.id], edge) if edge.id in edges else edge

    metrics["dropped_dangling_edges"] = (
        metrics.get("dropped_dangling_edges", 0) + dropped_edges
    )
    if dropped_patches:
        metrics["dropped_orphan_patches"] = (
            metrics.get("dropped_orphan_patches", 0) + dropped_patches
        )

    return KnowledgeGraph(
        repos=repos,
        nodes=sorted(nodes.values(), key=lambda n: n.id),
        edges=sorted(edges.values(), key=lambda e: e.id),
        run_metrics=metrics,
    )
