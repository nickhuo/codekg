from codekg.evaluation.qa import (
    FactQuestion,
    FactVerdict,
    Judgement,
    QaRun,
    render_graph,
    summarize,
)
from codekg.models.delta import DeltaBuilder
from codekg.models.schema import EdgeType, Evidence, KnowledgeGraph, NodeType, Plane

QUESTIONS = [FactQuestion(id="q1", question="Who reads it?", facts=["fact a", "fact b"])]


def run(arm: str, sample: int, verdicts: list[str], cost: float) -> QaRun:
    facts = [FactVerdict(fact=f"fact {i}", verdict=v, reason="") for i, v in enumerate(verdicts)]
    return QaRun(
        question_id="q1",
        arm=arm,
        sample=sample,
        answer="",
        answer_cost_usd=cost,
        turns=1,
        reads_outside_folder=[],
        judgement=Judgement(facts=facts),
        judge_cost_usd=0.0,
    )


def test_summary_averages_facts_over_samples() -> None:
    runs = [
        run("graph", 0, ["found", "found"], 0.1),
        run("graph", 1, ["found", "missed"], 0.3),
        run("none", 0, ["contradicted", "missed"], 0.0),
        run("none", 1, ["missed", "missed"], 0.0),
    ]
    summary = summarize(QUESTIONS, runs)
    assert "| graph | 1.5 | 0.0 | $0.200 | 0 |" in summary
    assert "| none | 0.0 | 0.5 | $0.000 | 0 |" in summary
    assert "| q1 | 2 | 1.5 | 0.0 |" in summary


def test_rendered_graph_lists_nodes_relations_and_evidence() -> None:
    builder = DeltaBuilder("rules")
    cited = Evidence(repo="app", file_path="pom.xml", line_start=3)
    builder.node("mod:a", NodeType.CODE_MODULE, "maven_module", Plane.DESIGN, "a", cited)
    builder.node("cfg:x", NodeType.CONFIG_ITEM, "java_property", Plane.DESIGN, "x", cited)
    builder.edge("mod:a", EdgeType.ACCESSES, "cfg:x", Plane.DESIGN, [cited], {"mode": "read"})
    text = render_graph(KnowledgeGraph(nodes=builder.delta.nodes, edges=builder.delta.edges))
    assert "mod:a | CodeModule/maven_module | a |  | {} | app/pom.xml:3" in text
    assert 'mod:a -ACCESSES-> cfg:x | {"mode": "read"} |  | app/pom.xml:3' in text
