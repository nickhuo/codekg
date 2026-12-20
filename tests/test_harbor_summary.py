import json
from pathlib import Path

from codekg.evaluation.harbor_summary import load_trials, summarize_trials


def write_trial(job: Path, name: str, arm: str, task: str, rewards: dict[str, float] | None, cost: float) -> None:
    folder = job / name
    folder.mkdir(parents=True)
    result = {
        "config": {"task": {"path": f"/tasks/{arm}/{task}"}},
        "verifier_result": {"rewards": rewards} if rewards else None,
        "agent_result": {"cost_usd": cost},
        "exception_info": None if rewards else {"type": "AgentTimeout"},
    }
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")


def test_summary_averages_per_task_then_over_tasks(tmp_path: Path) -> None:
    write_trial(tmp_path, "a1", "graph", "t1", {"reward": 1.0, "file_recall": 1.0, "file_precision": 1.0}, 0.2)
    write_trial(tmp_path, "a2", "graph", "t1", {"reward": 0.0, "file_recall": 0.0, "file_precision": 0.0}, 0.2)
    write_trial(tmp_path, "a3", "graph", "t2", {"reward": 1.0, "file_recall": 1.0, "file_precision": 1.0}, 0.2)
    write_trial(tmp_path, "a4", "graph", "t2", None, 0.0)
    summary = summarize_trials(load_trials(tmp_path), {"all": ["t1", "t2"]})
    assert "| all (2) | graph | 0.75 | 0.75 | 0.75 |  | $0.150 | 1 |" in summary
    assert "| t1 | 0.50 |" in summary
