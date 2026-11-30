"""Score the analyst on a hand-labeled set of 30 listings.

    python evals/run_evals.py            # rule-based analyst, offline, free
    python evals/run_evals.py --claude   # Claude analyst (needs ANTHROPIC_API_KEY, ~30 requests)

Metrics:
- relevance precision / recall: did the jobs you would want reach you, and only those?
- salary accuracy: top of the range within 2% of the label (null must stay null)
- work mode accuracy and bucket accuracy

--min-precision / --min-recall / --min-salary make the script exit non-zero
below a threshold, which is how CI gates the rule-based analyst.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from job_hunt_agent import config  # noqa: E402
from job_hunt_agent.analyst import ClaudeExtractor, Extractor, RuleExtractor, analyze  # noqa: E402
from job_hunt_agent.models import Job  # noqa: E402

CASES = Path(__file__).with_name("labeled_jobs.jsonl")
RESUME = ROOT / "data" / "resume.example.md"


def load_cases() -> list[dict]:
    return [json.loads(line) for line in CASES.read_text().splitlines() if line.strip()]


def salary_match(predicted: float | None, expected: float | None, tol: float = 0.02) -> bool:
    if expected is None or predicted is None:
        return predicted is expected
    return abs(predicted - expected) <= tol * expected


def evaluate(extractor: Extractor, cases: list[dict], resume: str) -> dict:
    tp = fp = fn = salary_ok = mode_ok = bucket_ok = 0
    failures = []
    for case in cases:
        label = case.pop("label")
        a = analyze(Job(**case), resume, extractor)
        case["label"] = label
        shown, want = a.shown, label["relevant"]
        tp += shown and want
        fp += shown and not want
        fn += want and not shown
        s_ok = salary_match(a.salary.top, label["salary_max_cad"])
        m_ok = a.work_mode.value == label["work_mode"]
        b_ok = a.bucket.value == label["bucket"]
        salary_ok += s_ok
        mode_ok += m_ok
        bucket_ok += b_ok
        if not (s_ok and m_ok and b_ok and shown == want):
            failures.append(
                {
                    "id": case["id"],
                    "title": case["title"],
                    "salary": [a.salary.top, label["salary_max_cad"]],
                    "work_mode": [a.work_mode.value, label["work_mode"]],
                    "bucket": [a.bucket.value, label["bucket"]],
                    "fit": a.fit_score,
                    "hidden_reason": a.hidden_reason,
                }
            )
    n = len(cases)
    return {
        "analyst": extractor.name,
        "cases": n,
        "relevance_precision": round(tp / (tp + fp), 3) if tp + fp else 0.0,
        "relevance_recall": round(tp / (tp + fn), 3) if tp + fn else 0.0,
        "salary_accuracy": round(salary_ok / n, 3),
        "work_mode_accuracy": round(mode_ok / n, 3),
        "bucket_accuracy": round(bucket_ok / n, 3),
        "failures": failures,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--claude", action="store_true", help="evaluate the Claude analyst")
    p.add_argument("--min-precision", type=float, default=0.0)
    p.add_argument("--min-recall", type=float, default=0.0)
    p.add_argument("--min-salary", type=float, default=0.0)
    p.add_argument("--out", type=Path, help="write the full report as JSON")
    args = p.parse_args()

    if args.claude and not config.Settings().has_llm:
        print("Set ANTHROPIC_API_KEY to evaluate the Claude analyst.", file=sys.stderr)
        return 2
    extractor = ClaudeExtractor() if args.claude else RuleExtractor()
    report = evaluate(extractor, load_cases(), RESUME.read_text())

    for key in (
        "relevance_precision",
        "relevance_recall",
        "salary_accuracy",
        "work_mode_accuracy",
        "bucket_accuracy",
    ):
        print(f"{key:22} {report[key]:.3f}")
    for f in report["failures"]:
        print(
            f"  miss {f['id']} {f['title']}: salary {f['salary']}, mode {f['work_mode']}, "
            f"bucket {f['bucket']}, fit {f['fit']} ({f['hidden_reason']})"
        )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2))

    gates = [
        ("relevance_precision", args.min_precision),
        ("relevance_recall", args.min_recall),
        ("salary_accuracy", args.min_salary),
    ]
    failed = [f"{k} {report[k]:.3f} < {floor}" for k, floor in gates if report[k] < floor]
    for msg in failed:
        print(f"GATE FAILED: {msg}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
