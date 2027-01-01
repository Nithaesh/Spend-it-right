"""9-date evaluation (extended benchmark).

Thin wrapper around experiments/walkforward_eval.py with n_dates=9. Every plan
date rebuilds the agent outputs from pre-plan data; see walkforward.py.
Writes outputs/walkforward_9date.json, outputs/ablation_5date.json and
outputs/ablation_9date.json. The Trend Scout 9-date scoreboard is in
outputs/trend_9date.json (produced by experiments/trend_eval.py or the
extended_eval command below).

Usage: python experiments/extended_eval.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))

import a_trend  # noqa: E402
import walkforward_eval  # noqa: E402
from common import ROOT as ROOT_PATH, TEST_START, load  # noqa: E402


def main():
    _, posts = load()
    topics = json.loads((ROOT_PATH / "data" / "topics.json").read_text(encoding="utf-8"))
    trend_rows = a_trend.backtest_dates(posts, topics, TEST_START, 9)
    (ROOT_PATH / "outputs" / "trend_9date.json").write_text(json.dumps(trend_rows, indent=1), encoding="utf-8")
    walkforward_eval.main(9)


if __name__ == "__main__":
    main()
