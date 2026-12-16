from pathlib import Path

import networkx as nx

from codekg.models.schema import Edge, KnowledgeGraph, Node, Plane


def export_skeleton_index(kg: KnowledgeGraph, out_path: Path) -> None:
    """Export a compact node directory for Claude Agent Read/Grep lookup."""
    lines = [
        "# Skeleton Knowledge Graph Index",
        "",
        "| ID | Plane | Type | Name | Primary Evidence |",
        "|---|---|---|---|---|",
    ]
    for n in kg.nodes:
        ev = n.provenance.evidence[0]
        loc = f"{ev.repo}:{ev.file_path}"
        lines.append(f"| `{n.id}` | {n.plane.value} | {n.type.value} | {n.name} | {loc} |")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class GraphQuery:
    """Lightweight in-memory query helper for downstream Coding Agents or CLI."""

    def __init__(self, kg: KnowledgeGraph) -> None:
        self.kg = kg
        self.nodes_by_id: dict[str, Node] = {n.id: n for n in kg.nodes}
        self.g = nx.DiGraph()
        for n in kg.nodes:
            self.g.add_node(n.id, node=n)
        for e in kg.edges:
            self.g.add_edge(e.source, e.target, edge=e)

    def by_plane(self, plane: Plane) -> list[Node]:
        return [n for n in self.kg.nodes if n.plane == plane]

    def neighbors(self, node_id: str) -> list[Edge]:
        return [e for e in self.kg.edges if e.source == node_id or e.target == node_id]

    def shortest_path(self, source_id: str, target_id: str) -> list[str]:
        if source_id not in self.g or target_id not in self.g:
            return []
        try:
            return list(nx.shortest_path(self.g, source_id, target_id))
        except nx.NetworkXNoPath:
            return []
