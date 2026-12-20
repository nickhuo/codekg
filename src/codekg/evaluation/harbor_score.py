import json
import sys
from pathlib import Path


def same_file(answer: str, required: str) -> bool:
    return answer == required or answer == required.split("/", 1)[1] or required.endswith(f"/{answer}")


def score(answered: list[str], seed_file: str, affected_files: list[str]) -> dict[str, dict[str, float] | list[str]]:
    paths = [p.strip().removeprefix("/workspace/").removeprefix("./") for p in answered]
    paths = [p for p in dict.fromkeys(paths) if not same_file(p, seed_file)]
    hits = [f for f in affected_files if any(same_file(p, f) for p in paths)]
    extras = [p for p in paths if not any(same_file(p, f) for f in affected_files)]
    recall = len(hits) / len(affected_files)
    precision = len(hits) / (len(hits) + len(extras)) if hits else 0.0
    other_repo = [f for f in affected_files if f.split("/")[0] != seed_file.split("/")[0]]
    rewards = {
        "reward": 2 * precision * recall / (precision + recall) if hits else 0.0,
        "file_recall": recall,
        "file_precision": precision,
    }
    if other_repo:
        rewards["other_repo_recall"] = sum(1 for f in other_repo if f in hits) / len(other_repo)
    return {
        "rewards": rewards,
        "hits": hits,
        "misses": [f for f in affected_files if f not in hits],
        "extras": extras,
    }


def main(answer_path: Path, truth_path: Path, out_dir: Path) -> None:
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    answered = json.loads(answer_path.read_text(encoding="utf-8"))["files"] if answer_path.exists() else []
    result = score(answered, truth["seed_file"], truth["affected_files"])
    (out_dir / "reward.json").write_text(json.dumps(result["rewards"]), encoding="utf-8")
    (out_dir / "details.json").write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
