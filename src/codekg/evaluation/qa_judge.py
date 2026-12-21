import json
import subprocess
import sys
from pathlib import Path

JUDGE_MODEL = "claude-opus-5-5"
VERDICTS = ("found", "missed", "contradicted")
SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string"},
                    "verdict": {"type": "string", "enum": list(VERDICTS)},
                    "reason": {"type": "string"},
                },
                "required": ["fact", "verdict", "reason"],
            },
        }
    },
    "required": ["facts"],
}


def judge_prompt(question: str, facts: list[str], answer: str) -> str:
    listed = "\n".join(f"- {fact}" for fact in facts)
    return f"""You grade an answer against a list of expected facts. For each expected fact, in the given order, say
whether the answer states it (`found`), does not state it (`missed`), or states something that contradicts it
(`contradicted`). A fact counts as found when the answer says the same thing in other words; partial or vaguer
statements count as missed. Give a one-sentence reason for each.

Question: {question}

Expected facts:
{listed}

Answer:
{answer}
"""


def rewards(verdicts: list[str]) -> dict[str, float]:
    return {
        "reward": verdicts.count("found") / len(verdicts),
        "facts_found": float(verdicts.count("found")),
        "facts_contradicted": float(verdicts.count("contradicted")),
    }


def final_message(transcript_path: Path) -> str:
    results = [
        event["result"]
        for line in transcript_path.read_text(encoding="utf-8").splitlines()
        if line.startswith("{") and (event := json.loads(line)).get("type") == "result" and event.get("result")
    ]
    return results[-1] if results else ""


def main(answer_path: Path, truth_path: Path, out_dir: Path, transcript_path: Path) -> None:
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    if answer_path.exists():
        answer = answer_path.read_text(encoding="utf-8")
    elif transcript_path.exists():
        answer = final_message(transcript_path)
    else:
        answer = ""
    if not answer.strip():
        verdicts = [{"fact": fact, "verdict": "missed", "reason": "No answer."} for fact in truth["facts"]]
    else:
        completed = subprocess.run(
            [
                "claude",
                "-p",
                judge_prompt(truth["question"], truth["facts"], answer),
                "--model",
                JUDGE_MODEL,
                "--output-format",
                "json",
                "--json-schema",
                json.dumps(SCHEMA),
                "--tools",
                "",
            ],
            check=True,
            capture_output=True,
            text=True,
            cwd="/tmp",
        )
        verdicts = json.loads(completed.stdout)["structured_output"]["facts"]
    assert len(verdicts) == len(truth["facts"]), f"judged {len(verdicts)} of {len(truth['facts'])} facts"
    (out_dir / "reward.json").write_text(json.dumps(rewards([v["verdict"] for v in verdicts])), encoding="utf-8")
    (out_dir / "details.json").write_text(json.dumps({"answer": answer, "facts": verdicts}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
