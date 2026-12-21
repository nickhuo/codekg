import json
from pathlib import Path

from codekg.evaluation.qa import FactQuestion, render_graph, write_qa_tasks
from codekg.evaluation.qa_judge import final_message, main, rewards
from codekg.models.delta import DeltaBuilder
from codekg.models.schema import EdgeType, Evidence, KnowledgeGraph, NodeType, Plane

QUESTION = FactQuestion(id="q1", question="Who reads it?", facts=["fact a", "fact b"])


def test_rendered_graph_lists_nodes_relations_and_evidence() -> None:
    builder = DeltaBuilder("rules")
    cited = Evidence(repo="app", file_path="pom.xml", line_start=3)
    builder.node("mod:a", NodeType.CODE_MODULE, "maven_module", Plane.DESIGN, "a", cited)
    builder.node("cfg:x", NodeType.CONFIG_ITEM, "java_property", Plane.DESIGN, "x", cited)
    builder.edge("mod:a", EdgeType.ACCESSES, "cfg:x", Plane.DESIGN, [cited], {"mode": "read"})
    text = render_graph(KnowledgeGraph(nodes=builder.delta.nodes, edges=builder.delta.edges))
    assert "mod:a | CodeModule/maven_module | a |  | {} | app/pom.xml:3" in text
    assert 'mod:a -ACCESSES-> cfg:x | {"mode": "read"} |  | app/pom.xml:3' in text


def test_each_arm_gets_a_dataset_with_its_own_image_and_material(tmp_path: Path) -> None:
    datasets = write_qa_tasks([QUESTION], {"graph": "img-graph", "none": "img-none"}, tmp_path)
    assert datasets == [tmp_path / "qa-graph", tmp_path / "qa-none"]
    task = tmp_path / "qa-graph" / "q1"
    assert 'docker_image = "img-graph"' in (task / "task.toml").read_text()
    assert "graph.md" in (task / "instruction.md").read_text()
    assert "no files" in (tmp_path / "qa-none" / "q1" / "instruction.md").read_text()
    assert json.loads((task / "tests" / "truth.json").read_text())["facts"] == ["fact a", "fact b"]
    assert (task / "tests" / "qa_judge.py").exists()


def test_reward_is_the_share_of_facts_found() -> None:
    assert rewards(["found", "missed", "contradicted", "found"]) == {
        "reward": 0.5,
        "facts_found": 2.0,
        "facts_contradicted": 1.0,
    }


def test_missing_answer_misses_every_fact_without_calling_the_judge(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    truth.write_text(json.dumps({"question": QUESTION.question, "facts": QUESTION.facts}))
    main(tmp_path / "answer.md", truth, tmp_path, tmp_path / "claude-code.txt")
    assert json.loads((tmp_path / "reward.json").read_text())["reward"] == 0.0


def test_final_message_is_the_last_result_in_the_transcript(tmp_path: Path) -> None:
    transcript = tmp_path / "claude-code.txt"
    events = [{"type": "assistant"}, {"type": "result", "result": "first"}, {"type": "result", "result": "last"}]
    transcript.write_text("not json\n" + "\n".join(json.dumps(e) for e in events))
    assert final_message(transcript) == "last"
