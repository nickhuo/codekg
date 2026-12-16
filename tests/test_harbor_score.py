from codekg.evaluation.harbor_score import score

SEED = "app/core/Config.java"
AFFECTED = ["app/web/Use.java", "deploy/start.sh"]


def test_score_accepts_repo_relative_paths_and_ignores_the_seed() -> None:
    result = score(["/workspace/deploy/start.sh", "core/Config.java", "app/web/Wrong.java"], SEED, AFFECTED)
    assert result["rewards"] == {"reward": 0.5, "file_recall": 0.5, "file_precision": 0.5, "other_repo_recall": 1.0}
    assert result["misses"] == ["app/web/Use.java"]


def test_score_is_zero_without_an_answer() -> None:
    assert set(score([], SEED, AFFECTED)["rewards"].values()) == {0.0}
