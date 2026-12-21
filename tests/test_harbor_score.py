import json
from pathlib import Path

from codekg.evaluation.harbor_score import score
from codekg.evaluation.harbor_tasks import load_pull_request_tasks

SEED = "app/core/Config.java"
AFFECTED = ["app/web/Use.java", "deploy/start.sh"]


def test_score_accepts_repo_relative_paths_and_ignores_the_seed() -> None:
    result = score(["/workspace/deploy/start.sh", "core/Config.java", "app/web/Wrong.java"], SEED, AFFECTED)
    assert result["rewards"] == {"reward": 0.5, "file_recall": 0.5, "file_precision": 0.5, "other_repo_recall": 1.0}
    assert result["misses"] == ["app/web/Use.java"]


def test_score_is_zero_without_an_answer() -> None:
    assert set(score([], SEED, AFFECTED)["rewards"].values()) == {0.0}


def test_same_repository_answers_have_no_other_repo_recall() -> None:
    rewards = score(["app/core/Config.java"], "app/core/Seed.java", ["app/core/Config.java"])["rewards"]
    assert rewards == {"reward": 1.0, "file_recall": 1.0, "file_precision": 1.0}


def test_pull_request_tasks_prefer_compiler_truth(tmp_path: Path) -> None:
    pr = {
        "issue_title": "Remove a setting",
        "snapshot": {"app": "abc"},
        "seed_file": "app/Seed.java",
        "seed_diff": "-x",
    }
    (tmp_path / "pr.json").write_text(
        json.dumps(
            [
                pr | {"id": "compiled", "required_files": ["app/Seed.java", "app/A.java", "app/B.java"]},
                pr | {"id": "plain", "required_files": ["app/Seed.java", "app/C.java"]},
            ]
        ),
        encoding="utf-8",
    )
    (tmp_path / "truth.json").write_text(json.dumps([{"id": "compiled", "required_files": ["app/A.java"]}]))
    tasks = {t.id: t for t in load_pull_request_tasks(tmp_path / "pr.json", tmp_path / "truth.json")}
    assert tasks["compiled"].affected_files == ["app/A.java"]
    assert tasks["plain"].affected_files == ["app/C.java"]
    assert (tasks["plain"].title, tasks["plain"].snapshot) == ("Remove a setting", {"app": "abc"})
