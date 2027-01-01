"""Walk-forward evaluation with per-date agent recomputation.

Every weekly plan date rebuilds the Trend Scout, Influencer Intel and Campaign
Auditor outputs from data available before that date (walkforward.py), then
runs the 9-configuration ablation and scores the real 28-day results.

Writes:
- outputs/walkforward_{n}date.json  (summary + rows)
- outputs/ablation_5date.json       (first 5 dates, official 5-date benchmark)
- outputs/ablation_9date.json       (summary + rows when n >= 9)

Usage: python experiments/walkforward_eval.py [n_dates]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import d_planner  # noqa: E402
from common import ROOT as ROOT_PATH  # noqa: E402

BUDGET = d_planner.DEFAULT_BUDGET
KEYS = ("full", "most_followed", "planner_baseline", "no_trend", "no_audit", "no_intel",
        "trend_intel", "trend_audit", "intel_audit")


def summarize(rows, seconds):
    totals = {k: sum(r[k] for r in rows) for k in KEYS}
    full = totals["full"]
    lead = full - totals["planner_baseline"]
    rows_5 = rows[:5]
    totals_5 = {k: sum(r[k] for r in rows_5) for k in KEYS}
    lead_5 = totals_5["full"] - totals_5["planner_baseline"]
    return {
        "n_dates": len(rows),
        "start": rows[0]["date"] if rows else None,
        "end": rows[-1]["date"] if rows else None,
        "budget": BUDGET,
        "artifacts": "recomputed per plan date from pre-plan data (no static snapshot)",
        "totals": totals,
        "full_vs_planner_baseline": lead,
        "full_vs_planner_baseline_pct": round(100.0 * lead / totals["planner_baseline"], 4) if totals["planner_baseline"] else None,
        "full_vs_most_followed": full - totals["most_followed"],
        "dates_full_beats_planner_baseline": sum(r["full"] > r["planner_baseline"] for r in rows),
        "dates_full_equals_planner_baseline": sum(r["full"] == r["planner_baseline"] for r in rows),
        "first5_totals": totals_5,
        "first5_full_vs_planner_baseline": lead_5,
        "first5_full_vs_planner_baseline_pct": round(100.0 * lead_5 / totals_5["planner_baseline"], 4) if totals_5["planner_baseline"] else None,
        "seconds": round(seconds, 1),
    }


def main(n_dates=9):
    t0 = time.perf_counter()
    rows = d_planner.backtest_dates(n_dates, BUDGET)
    summary = summarize(rows, time.perf_counter() - t0)
    out_dir = ROOT_PATH / "outputs"
    (out_dir / f"walkforward_{n_dates}date.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    if n_dates >= 5:
        (out_dir / "ablation_5date.json").write_text(json.dumps(rows[:5], indent=1), encoding="utf-8")
    if n_dates >= 9:
        (out_dir / "ablation_9date.json").write_text(
            json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1), flush=True)
    return summary


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 9)
