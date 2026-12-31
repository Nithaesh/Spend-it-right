"""Build the static example plans for the landing page.

Run: python make_example_plans.py

Calls the real planner at several budgets with save=False, so outputs/ is not
changed. Creators get anonymous labels (Creator A, B, C ...) in rank order and
no names or IDs are written. The result goes to frontend/lib/data/example-plans.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import d_planner
from common import TEST_START, load

BUDGETS = [20_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_500_000, 5_000_000, 10_000_000]
OUT = ROOT / "frontend" / "lib" / "data" / "example-plans.json"


def label(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    out = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def main() -> None:
    creators, posts = load()
    meta = json.loads((ROOT / "data" / "metadata.json").read_text(encoding="utf-8"))
    topics = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))
    dataset = {
        "creators": int(len(creators)),
        "posts": int(len(posts)),
        "topics": int(len(topics)),
        "unseen_creators": int(meta.get("unseen", {}).get("selected_creators", 0)),
        "collected": str(meta.get("collection_date", "")),
        "test_start": str(TEST_START.date()),
    }

    plans = []
    for budget in BUDGETS:
        started = time.time()
        try:
            plan = d_planner.run(TEST_START, budget=budget, save=False)
        except SystemExit as err:
            print(f"budget {budget}: no plan ({err})", flush=True)
            continue
        rows = []
        for idx, c in enumerate(plan["creators"]):
            rows.append(
                {
                    "key": str(c["creator_id"]),
                    "label": f"Creator {label(idx)}",
                    "followers": int(c["followers"]),
                    "price_per_post": int(c["price_per_post"]),
                    "posts": int(c["posts"]),
                    "amount": int(c["amount"]),
                    "low": int(c["low"]),
                    "mid": int(c["mid"]),
                    "high": int(c["high"]),
                    "expected": int(c["expected"]),
                    "audit_risk": (None if c.get("audit_risk") is None else float(c["audit_risk"])),
                }
            )
        plans.append(
            {
                "budget": int(plan["budget"]),
                "spent": int(plan["spent"]),
                "remaining": int(plan["remaining"]),
                "total": {k: int(v) for k, v in plan["total"].items()},
                "creators": rows,
                "rejected_count": int(len(plan.get("rejected", []))),
                "toggles": {k: bool(v) for k, v in plan.get("toggles", {}).items()},
                "runtime_seconds": round(float(plan.get("runtime_seconds") or 0), 2),
            }
        )
        print(
            f"budget {budget}: {len(rows)} creators, spent {plan['spent']}, "
            f"rejected {len(plan.get('rejected', []))}, {time.time() - started:.1f}s",
            flush=True,
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"dataset": dataset, "plans": plans}, indent=1), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} with {len(plans)} plans", flush=True)


if __name__ == "__main__":
    main()
