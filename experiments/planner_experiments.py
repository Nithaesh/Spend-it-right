"""Controlled planner experiments on the five plan dates.

Runs the real planner with a fixed budget and compares actual 28-day results.
No test data is edited. No baseline is changed.

Usage: python experiments/planner_experiments.py
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import d_planner  # noqa: E402
from common import TEST_START, load  # noqa: E402

BUDGET = d_planner.DEFAULT_BUDGET
DATES = [TEST_START + pd.Timedelta(days=7 * i) for i in range(5)]


def evaluate(score_params=None, toggles=None, budget=BUDGET):
    """Return (total_actual, per_date_actual, total_expected)."""
    _, posts = load()
    toggles = toggles or {}
    rows, expected = [], 0
    for d in DATES:
        plan = d_planner.run(d, budget, save=False, include_sensitivity=False,
                             score_params=score_params, **toggles)
        rows.append(d_planner.actual_28d_result(plan["creators"], posts, d))
        expected += plan["total"]["mid"]
    return sum(rows), rows, expected


def baselines():
    _, posts = load()
    plan = d_planner.run(TEST_START, BUDGET, use_trend=False, use_audit=False,
                         use_intel=False, save=False, include_sensitivity=False)
    baseline_total = sum(
        d_planner.actual_28d_result(plan["creators"], posts, d) for d in DATES
    )
    return baseline_total


def main():
    results = []

    def record(label, score_params=None, toggles=None):
        t0 = time.perf_counter()
        total, rows, expected = evaluate(score_params, toggles)
        secs = round(time.perf_counter() - t0, 1)
        results.append({"label": label, "total": total, "rows": rows,
                        "expected_mid": expected, "seconds": secs})
        print(f"{label:<48} total={total:>10,} rows={rows} ({secs}s)", flush=True)

    # Baseline 1: most-followed uses the same eligible pool; compute directly.
    record("full default (mean, ra=0.10, tw=1.0, ap=0.15)")
    record("point=mid", {"point": "mid"})
    record("risk_aversion=0.25", {"risk_aversion": 0.25})
    record("risk_aversion=0.50", {"risk_aversion": 0.50})
    record("risk_aversion=1.00", {"risk_aversion": 1.00})
    record("risk_aversion=2.00", {"risk_aversion": 2.00})
    record("audit_penalty=0.50", {"audit_penalty": 0.50})
    record("audit_penalty=1.00", {"audit_penalty": 1.00})
    record("trend_weight=0.0", {"trend_weight": 0.0})
    record("trend_weight=2.0", {"trend_weight": 2.0})
    record("point=mid + ra=0.25", {"point": "mid", "risk_aversion": 0.25})
    record("point=mid + ra=0.5 + ap=0.5", {"point": "mid", "risk_aversion": 0.5, "audit_penalty": 0.5})

    out = ROOT / "outputs" / "planner_experiments.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("Wrote", out)


if __name__ == "__main__":
    main()
