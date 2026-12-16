from codekg.graph.merger import merge_deltas
from codekg.models.delta import DeltaBuilder, GraphDelta, NodePatch
from codekg.models.schema import (
    EdgeType,
    Evidence,
    ExtractionMethod,
    NodeType,
    Plane,
)

CITED = Evidence(repo="killbill", file_path="pom.xml")


def delta_with(nodes: dict[str, NodeType], extractor: str = "rules", method: ExtractionMethod = ExtractionMethod.DETERMINISTIC) -> DeltaBuilder:
    builder = DeltaBuilder(extractor, method)
    for node_id, node_type in nodes.items():
        builder.node(node_id, node_type, "test", Plane.DESIGN, node_id, CITED)
    return builder


def test_rules_win_over_the_agent_but_keep_its_summary() -> None:
    rules = delta_with({"mod:invoice": NodeType.CODE_MODULE}).delta
    agent = delta_with({"mod:invoice": NodeType.CODE_MODULE}, "agent", ExtractionMethod.LLM_INFERRED).delta
    agent.nodes[0].summary = "Handles billing"
    [node] = merge_deltas(repos={}, deltas=[rules, agent]).nodes
    assert node.summary == "Handles billing"
    assert node.provenance.method == ExtractionMethod.HYBRID
    assert node.provenance.extractor == "rules"


def test_edges_to_unknown_nodes_are_dropped_and_counted() -> None:
    builder = delta_with({"mod:invoice": NodeType.CODE_MODULE})
    builder.edge("mod:invoice", EdgeType.DEPENDS_ON, "mod:guava", Plane.DESIGN, [CITED])
    kg = merge_deltas(repos={}, deltas=[builder.delta])
    assert kg.edges == []
    assert kg.run_metrics["dropped_dangling_edges"] == 1


def test_patch_adds_a_summary() -> None:
    patch = NodePatch(target_id="mod:payment", summary="Processes payments.", evidence=[CITED])
    rules = delta_with({"mod:payment": NodeType.CODE_MODULE}).delta
    [node] = merge_deltas(repos={}, deltas=[rules, GraphDelta(extractor="agent", node_patches=[patch])]).nodes
    assert node.summary == "Processes payments."
    assert node.provenance.method == ExtractionMethod.HYBRID


def test_edges_that_break_the_rules_are_rejected() -> None:
    builder = delta_with(
        {"mod:a": NodeType.CODE_MODULE, "ds:t": NodeType.DATA_STORE, "cfg:p": NodeType.CONFIG_ITEM}
    )
    builder.edge("mod:a", EdgeType.ACCESSES, "ds:t", Plane.DESIGN, [CITED], {"mode": "write"})
    builder.edge("mod:a", EdgeType.ACCESSES, "cfg:p", Plane.DESIGN, [CITED])
    builder.edge("ds:t", EdgeType.PROVIDES, "mod:a", Plane.DESIGN, [CITED])
    builder.edge("mod:a", EdgeType.RELATES_TO, "cfg:p", Plane.DESIGN, [CITED])
    builder.edge("cfg:p", EdgeType.RELATES_TO, "ds:t", Plane.DESIGN, [CITED])
    builder.delta.edges[-1].description = "DDL file name is derived from the property"
    kg = merge_deltas(repos={}, deltas=[builder.delta])
    assert sorted(e.id for e in kg.edges) == ["cfg:p--RELATES_TO-->ds:t", "mod:a--ACCESSES-->ds:t"]
    assert len(kg.run_metrics["rejected_edges"]) == 3
