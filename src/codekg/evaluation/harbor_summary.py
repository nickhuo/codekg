import json
from pathlib import Path
from statistics import mean

from pydantic import BaseModel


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
        metrics = dict.fromkeys(metric for t in scored for metric in t.rewards)
        means[key] = {
            metric: mean(t.rewards[metric] for t in scored if metric in t.rewards) for metric in metrics
        } | {"cost_usd": mean(t.cost_usd for t in group), "trials": len(group), "failed": len(group) - len(scored)}
    return means


def summarize_trials(trials: list[Trial], groups: dict[str, list[str]]) -> str:
    means = task_means(trials)
    arms = list(dict.fromkeys(t.arm for t in trials))
    metrics = list(dict.fromkeys(metric for t in trials for metric in t.rewards))
    lines = [
        "| Tasks | Arm | " + " | ".join(metrics) + " | Cost per trial | Failed trials |",
        "|---|---|" + "---|" * (len(metrics) + 2),
    ]
    for group, tasks in groups.items():
        for arm in arms:
            rows = [means[(task, arm)] for task in tasks if (task, arm) in means]
            if not rows:
                continue
            else:
                cells = []
                for metric in metrics:
                    values = [row[metric] for row in rows if metric in row]
                    cells.append(f"{mean(values):.2f}" if values else "")
                failed = sum(int(row["failed"]) for row in rows)
                cost = mean(row["cost_usd"] for row in rows)
                lines.append(f"| {group} ({len(rows)}) | {arm} | " + " | ".join(cells) + f" | ${cost:.3f} | {failed} |")
    lines += ["", "| Task | " + " | ".join(f"reward {arm}" for arm in arms) + " |", "|---|" + "---|" * len(arms)]
    for task in sorted({t.task for t in trials}):
        cells = " | ".join(f"{means[(task, arm)].get('reward', 0.0):.2f}" if (task, arm) in means else "" for arm in arms)
        lines.append(f"| {task} | {cells} |")
    return "\n".join(lines) + "\n"
