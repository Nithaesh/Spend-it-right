"""One-command reproduction: runs full pipeline, contract checks, 5-date backtests, and unit tests."""
import os
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import a_trend
import b_intel
import c_audit
import d_planner
from common import TEST_START, load
import json
from pathlib import Path


def main():
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    print("=== 1. Running full 4-agent pipeline + contract check ===")
    subprocess.run([sys.executable, "run_all.py"], check=True, env=env)

    print("\n=== 2. Trend Scout 5-date backtest ===")
    _, posts = load()
    topics = json.loads((Path(__file__).parent / "data/topics.json").read_text())
    for row in a_trend.backtest_5_dates(posts, topics, TEST_START):
        print(f"  {row['date']}: model={row['model_hits']}/{row['top_k']}, baseline={row['baseline_hits']}/{row['top_k']}, random={row['random_expected']}")

    print("\n=== 3. Campaign Auditor scoreboard ===")
    c_audit.scoreboard()

    print("\n=== 4. Planner 5-date spending backtest (₹1,000,000) ===")
    for row in d_planner.backtest_5_dates(1_000_000):
        print(f"  {row['date']}: full={row['full']:,} | most_followed={row['most_followed']:,} | baseline={row['planner_baseline']:,} | no_audit={row['no_audit']:,}")

    print("\n=== 5. Auditor 20%-fault removal test ===")
    rem = d_planner.auditor_removal_test(1_000_000)
    print(f"  Altered {rem['n_altered']} creators: with_auditor={rem['with_auditor']:,}, without_auditor={rem['without_auditor']:,}, saved={rem['saved_results']:,}")

    print("\n=== 6. Day 2 checks & data/tests ===")
    subprocess.run([sys.executable, "test_day2.py"], check=True, env=env)
    subprocess.run([sys.executable, "-m", "pytest", "data/tests", "-q"], check=True, env=env)
    print("\nALL REPRODUCTION CHECKS PASSED.")


if __name__ == "__main__":
    main()
