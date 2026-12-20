import json
from pathlib import Path
from statistics import mean

from pydantic import BaseModel

METRICS = ("reward", "file_recall", "file_precision", "other_repo_recall")


class Trial(BaseModel):
    task: str
    arm: str
    rewards: dict[str, float]
    cost_usd: float
    failed: bool


def load_trials(job_dir: Path) -> list[Trial]:
    trials: list[Trial] = []
    for path in sorted(job_dir.glob("*/result.json")):
        result = json.loads(path.read_text(encoding="utf-8"))
        task_path = Path(result["config"]["task"]["path"])
        verifier = result.get("verifier_result") or {}
        agent = result.get("agent_result") or {}
        trials.append(
            Trial(
                task=task_path.name,
                arm=task_path.parent.name,
                rewards=verifier.get("rewards") or {},
                cost_usd=agent.get("cost_usd") or 0.0,
                failed=result.get("exception_info") is not None or not verifier.get("rewards"),
            )
        )
    return trials


def task_means(trials: list[Trial]) -> dict[tuple[str, str], dict[str, float]]:
    grouped: dict[tuple[str, str], list[Trial]] = {}
    for trial in trials:
        grouped.setdefault((trial.task, trial.arm), []).append(trial)
    means: dict[tuple[str, str], dict[str, float]] = {}
    for key, group in grouped.items():
        scored = [t for t in group if not t.failed]
        means[key] = {
            metric: mean(t.rewards[metric] for t in scored)
            for metric in METRICS
            if scored and metric in scored[0].rewards
        } | {"cost_usd": mean(t.cost_usd for t in group), "trials": len(group), "failed": len(group) - len(scored)}
    return means


def summarize_trials(trials: list[Trial], groups: dict[str, list[str]]) -> str:
    means = task_means(trials)
    arms = list(dict.fromkeys(t.arm for t in trials))
    lines = [
        "| Tasks | Arm | F1 | Recall | Precision | Other-repo recall | Cost per trial | Failed trials |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for group, tasks in groups.items():
        for arm in arms:
            rows = [means[(task, arm)] for task in tasks if (task, arm) in means]
            cells = []
            for metric in (*METRICS, "cost_usd"):
                values = [row[metric] for row in rows if metric in row]
                if not values:
                    cells.append("")
                elif metric == "cost_usd":
                    cells.append(f"${mean(values):.3f}")
                else:
                    cells.append(f"{mean(values):.2f}")
            failed = sum(int(row["failed"]) for row in rows)
            lines.append(f"| {group} ({len(rows)}) | {arm} | " + " | ".join(cells) + f" | {failed} |")
    lines += ["", "| Task | " + " | ".join(f"F1 {arm}" for arm in arms) + " |", "|---|" + "---|" * len(arms)]
    for task in sorted({t.task for t in trials}):
        cells = " | ".join(f"{means[(task, arm)].get('reward', 0.0):.2f}" for arm in arms if (task, arm) in means)
        lines.append(f"| {task} | {cells} |")
    return "\n".join(lines) + "\n"
