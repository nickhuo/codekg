from codekg.graph.merger import merge_deltas
from codekg.models.delta import GraphDelta, NodePatch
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


def make_node(nid: str, method: ExtractionMethod, summary: str | None = None) -> Node:
    return Node(
        id=nid,
        type=NodeType.CODE_MODULE,
        kind="maven_module",
        plane=Plane.DESIGN,
        name=nid.split(":")[-1],
        summary=summary,
        provenance=Provenance(
            method=method,
            extractor="test_" + method.value,
            evidence=[Evidence(repo="killbill", file_path=f"{nid}/pom.xml")],
        ),
    )


def test_deterministic_priority_and_hybrid_upgrade():
    d1 = GraphDelta(
        extractor="maven",
        nodes=[make_node("mod:kb:invoice", ExtractionMethod.DETERMINISTIC)],
    )
    d2 = GraphDelta(
        extractor="llm",
        nodes=[make_node("mod:kb:invoice", ExtractionMethod.LLM_INFERRED, summary="Handles billing")],
    )
    kg = merge_deltas(repos={"killbill": "abc"}, deltas=[d1, d2])
    assert len(kg.nodes) == 1
    n = kg.nodes[0]
    assert n.summary == "Handles billing"
    assert n.provenance.method == ExtractionMethod.HYBRID
    assert n.provenance.extractor == "test_deterministic"


def test_dangling_edges_are_pruned():
    d1 = GraphDelta(
        extractor="maven",
        nodes=[make_node("mod:kb:invoice", ExtractionMethod.DETERMINISTIC)],
        edges=[
            Edge(
                id="mod:kb:invoice--DEPENDS_ON-->mod:com.google:guava",
                source="mod:kb:invoice",
                target="mod:com.google:guava",
                type=EdgeType.DEPENDS_ON,
                plane=Plane.DESIGN,
                provenance=Provenance(
                    method=ExtractionMethod.DETERMINISTIC,
                    extractor="maven",
                    evidence=[Evidence(repo="killbill", file_path="invoice/pom.xml")],
                ),
            )
        ],
    )
    kg = merge_deltas(repos={"killbill": "abc"}, deltas=[d1])
    assert len(kg.edges) == 0
    assert kg.run_metrics["dropped_dangling_edges"] == 1


def test_node_patch_supplements_summary():
    d1 = GraphDelta(
        extractor="maven",
        nodes=[make_node("mod:kb:payment", ExtractionMethod.DETERMINISTIC)],
    )
    d2 = GraphDelta(
        extractor="llm_subsystems",
        node_patches=[
            NodePatch(
                target_id="mod:kb:payment",
                summary="Processes payments via OSGi plugins.",
                evidence=[Evidence(repo="killbill", file_path="payment/README.md")],
            )
        ],
    )
    kg = merge_deltas(repos={"killbill": "abc"}, deltas=[d1, d2])
    assert kg.nodes[0].summary == "Processes payments via OSGi plugins."
    assert kg.nodes[0].provenance.method == ExtractionMethod.HYBRID
