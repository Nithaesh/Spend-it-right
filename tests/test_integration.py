"""End-to-end checks of the three-agent planner workflow."""
import json

import contracts
import d_planner
from common import ROOT, TEST_START, load


def test_three_agent_pipeline_produces_a_complete_plan():
    plan = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=True)
    contracts.PlanOutput(**plan)
    assert plan["toggles"] == {"use_trend": True, "use_audit": True, "use_intel": True}
    assert plan["disagreements"] is not None
    assert len(plan["flip_points"]) == len(plan["creators"])
    assert plan["what_would_change_it"]
    assert plan["total"]["low"] <= plan["total"]["mid"] <= plan["total"]["high"]
    assert plan["approved"] is False


def test_planted_fault_removes_the_flagged_creator_from_the_plan():
    before = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False)
    target = before["creators"][0]["creator_id"]
    fault = {target: {"risk": 0.95, "reason": "test planted spike"}}
    after = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False,
                          extra_faults=fault)
    assert target not in {c["creator_id"] for c in after["creators"]}
    assert any(r["creator_id"] == target for r in after["rejected"])
    d_planner.validate(after)


def test_budget_change_keeps_custom_brief_and_rebuilds_the_plan():
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    custom = {**brief, "brand": "Custom Brand", "goal": "Launch a new SPF line"}
    a = d_planner.run(TEST_START, 800_000, save=False, brief_override=custom, include_sensitivity=False)
    b = d_planner.run(TEST_START, 600_000, save=False, brief_override=custom, include_sensitivity=False)
    assert a["budget"] == 800_000 and b["budget"] == 600_000
    assert b["spent"] <= 600_000
    d_planner.validate(a)
    d_planner.validate(b)


def test_decision_ledger_compares_plans_with_and_without_audit_decisions():
    ledger = d_planner.disagreement_ledger(TEST_START, 1_000_000)
    for key in ("decisions_applied", "actual_with_decisions", "actual_ignoring_decisions", "net_gain"):
        assert key in ledger
    assert ledger["net_gain"] == ledger["actual_with_decisions"] - ledger["actual_ignoring_decisions"]
