"""Day 2 check. Run: python test_day2.py (does not overwrite outputs/plan.json)."""
import d_planner as d
from common import TEST_START

off = lambda *names: {f"use_{n}": False for n in names}
CASES = {"full": {}, "no trend": off("trend"), "no audit": off("audit"), "no intel": off("intel"),
         "baseline": off("trend", "audit", "intel")}
print(f"{'budget':>10} {'case':<9} {'spend':>10} {'n':>2}  {'range (80%)':<17} intel yardstick")
for budget in (1_000_000, 600_000):
    for name, flags in CASES.items():
        p = d.run(TEST_START, budget, save=False, **flags)   # run() validates every hard rule
        t, y = p["total"], p["total_on_intel"]
        print(f"{budget:>10,} {name:<9} {p['spent']:>10,} {len(p['creators']):>2}  "
              f"{t['low']:,}–{t['high']:,}".ljust(52) + f"{y['low']:,}–{y['high']:,}")
for budget in (0, 15_000):
    try:
        d.run(TEST_START, budget, save=False)
    except d.PlanError as err:
        print("OK, clean error:", err)
    else:
        raise AssertionError(f"budget {budget} should have failed")
d.run(TEST_START, 20_000, save=False)   # smallest budget that works on the mock data
mk = lambda i, lo, hi: dict(creator_id=i, price=5000, mean=100, low=lo, high=hi, trend=1.0, action="keep")
found = d.find_disagreements([mk("a", 80, 120), mk("b", 20, 300)], [], {"a"})
assert [f["type"] for f in found] == ["similar_mean_different_range"], found
print("All Day 2 checks passed")
