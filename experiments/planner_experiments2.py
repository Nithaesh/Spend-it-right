"""Second planner experiment round: risk aversion, ablations, audit fix.

Usage: python experiments/planner_experiments2.py
"""
from __future__ import annotations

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
    _, posts = load()
    toggles = toggles or {}
    rows = []
    for d in DATES:
        plan = d_planner.run(d, budget, save=False, include_sensitivity=False,
                             score_params=score_params, **toggles)
        rows.append(d_planner.actual_28d_result(plan["creators"], posts, d))
    return sum(rows), rows


def main():
    results = []
    configs = [
        ("ra=0.00 mean", {"risk_aversion": 0.0}),
        ("ra=0.02 mean", {"risk_aversion": 0.02}),
        ("ra=0.05 mean", {"risk_aversion": 0.05}),
        ("ra=0.08 mean", {"risk_aversion": 0.08}),
        ("ra=0.00 + tw=2.0", {"risk_aversion": 0.0, "trend_weight": 2.0}),
        ("ra=0.00 + ap=0.5", {"risk_aversion": 0.0, "audit_penalty": 0.5}),
    ]
    for label, sp in configs:
        t0 = time.perf_counter()
        total, rows = evaluate(sp)
        results.append({"label": label, "total": total, "rows": rows,
                        "seconds": round(time.perf_counter() - t0, 1)})
        print(f"{label:<28} total={total:>10,} rows={rows} ({time.perf_counter()-t0:.1f}s)", flush=True)

    out = ROOT / "outputs" / "planner_experiments2.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("Wrote", out)


if __name__ == "__main__":
    main()
