"""Day 2 checks. Run: python test_day2.py (does not overwrite outputs/plan.json).

The heavy checks run only when this file is executed directly, not when pytest
collects it as a test module.
"""
import d_planner as d
from common import TEST_START


def test_budgets_and_clean_errors():
    off = lambda *names: {f"use_{n}": False for n in names}
    cases = {"full": {}, "no trend": off("trend"), "no audit": off("audit"),
             "no intel": off("intel"), "baseline": off("trend", "audit", "intel")}
    for name, flags in cases.items():
        p = d.run(TEST_START, 1_000_000, save=False, **flags)  # run() validates every hard rule
        assert p["spent"] <= 1_000_000 and len(p["creators"]) >= 4, name
    for budget in (0, 15_000):
        try:
            d.run(TEST_START, budget, save=False)
        except d.PlanError:
            pass
        else:
            raise AssertionError(f"budget {budget} should have failed")
    d.run(TEST_START, 20_000, save=False)


def test_disagreement_range_rule():
    mk = lambda i, lo, hi: dict(creator_id=i, price=5000, mean=100, low=lo, high=hi, trend=1.0, action="keep")
    found = d.find_disagreements([mk("a", 80, 120), mk("b", 20, 300)], [], {"a"})
    assert [f["type"] for f in found] == ["similar_mean_different_range"], found


def main():
    test_budgets_and_clean_errors()
    test_disagreement_range_rule()
    print("All Day 2 checks passed")


if __name__ == "__main__":
    main()
