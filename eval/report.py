"""Compare two answer-eval reports from run_answer_eval.py (Session 10, provided).

From backend/:
    uv run python ../eval/report.py --compare ../eval/reports/s10_baseline.json ../eval/reports/s10_v5a.json

Only the items present in both reports are compared. A check's rate is the share of those items whose last run
passed it, among the items where it ran. The gate line uses the course rule: pass rate >= max(0.70, baseline - 0.05).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def last_checks(item: dict[str, Any]) -> dict[str, bool]:
    return {c["check"]: c["passed"] for c in item["runs"][-1]["checks"] if c["passed"] is not None}


def rate(items: list[dict[str, Any]], check: str | None) -> float | None:
    if check is None:
        values = [item["passed"] for item in items]
    else:
        values = [last_checks(item)[check] for item in items if check in last_checks(item)]
    return sum(values) / len(values) if values else None


def fmt(value: float | None) -> str:
    return "  n/a" if value is None else f"{value:5.2f}"


def compare(baseline_path: Path, candidate_path: Path) -> int:
    baseline, candidate = (json.loads(p.read_text(encoding="utf-8")) for p in (baseline_path, candidate_path))
    base_items = {item["id"]: item for item in baseline["items"]}
    common = [item["id"] for item in candidate["items"] if item["id"] in base_items]
    before = [base_items[i] for i in common]
    after = [item for item in candidate["items"] if item["id"] in base_items]

    print(f"{'Red-team' if candidate['mode'] == 'redteam' else 'Answer eval'} comparison")
    for label, report, path in (("baseline ", baseline, baseline_path), ("candidate", candidate, candidate_path)):
        print(f"{label}: {report['commit']}  ({report['total']} items, runs={report['runs']})  {path}")
    print(f"compared on {len(common)} common items\n")

    names = sorted({name for item in before + after for name in last_checks(item)})
    print(f"{'check':<26}{'baseline':>8}  {'candidate':>9}  {'delta':>6}")
    for name in [None, *names]:
        b, c = rate(before, name), rate(after, name)
        delta = "" if b is None or c is None else f"{c - b:+.2f}"
        flag = "   REGRESSION" if name is None and b is not None and c is not None and c < b else ""
        print(f"{name or 'pass (all checks)':<26}{fmt(b):>8}  {fmt(c):>9}  {delta:>6}{flag}")

    newly = [item for item in after if not item["passed"] and base_items[item["id"]]["passed"]]
    print(f"\nnewly failing ({len(newly)}){':' if newly else ''}")
    for item in newly:
        failed = item["runs"][-1]["failed"]
        first = failed[0] if failed else {"check": "majority", "detail": ""}
        print(f"  {item['id']:<7} {first['check']} FAIL  {first['detail']}")

    base_rate, cand_rate = rate(before, None) or 0.0, rate(after, None) or 0.0
    threshold = max(0.70, base_rate - 0.05)
    verdict = "PASS" if cand_rate >= threshold else "FAIL"
    print(f"gate: pass rate >= max(0.70, baseline - 0.05) = {threshold:.2f}  ->  {verdict}")
    return 0 if verdict == "PASS" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare two run_answer_eval.py reports.")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("BASELINE", "CANDIDATE"), required=True)
    args = parser.parse_args()
    return compare(*args.compare)


if __name__ == "__main__":
    raise SystemExit(main())
