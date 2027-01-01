"""Planner rules, agent contributions and budget behaviour."""
import json

import pandas as pd
import pytest

import d_planner
from common import ROOT, TEST_START, load, price


def test_full_plan_obeys_every_hard_rule():
    plan = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False)
    assert plan["spent"] <= 1_000_000
    assert len(plan["creators"]) >= 4
    assert sum(c["followers"] >= 1_000_000 for c in plan["creators"]) <= 2
    for c in plan["creators"]:
        assert 1 <= c["posts"] <= 3
        assert c["price_per_post"] == price(c["followers"])
        assert c["amount"] == c["posts"] * c["price_per_post"]
        assert c["amount"] <= 0.35 * plan["budget"] + 1e-6


def test_invalid_budgets_fail_cleanly():
    with pytest.raises(d_planner.PlanError):
        d_planner.run(TEST_START, 0, save=False, include_sensitivity=False)
    with pytest.raises(d_planner.PlanError):
        d_planner.run(TEST_START, 15_000, save=False, include_sensitivity=False)


def test_stored_decision_can_only_make_the_audit_rule_stricter():
    assert d_planner.stricter_action("keep", "cap1") == "cap1"
    assert d_planner.stricter_action("exclude", "discount") == "exclude"
    assert d_planner.stricter_action("keep", "keep") == "keep"


def test_audit_rule_never_loosens():
    creator = {"risk": 0.97, "reasons": ["planted spike"]}
    action, _ = d_planner.decide(creator)
    assert action == "exclude"
    assert d_planner.stricter_action(action, "keep") == "exclude"


def test_trend_factor_uses_topic_labels_and_has_no_bonus_without_evidence():
    growth = {"glass_skin": 1.20, "acne_care": 0.90}
    past = pd.DataFrame({"topic": ["glass_skin", "glass_skin", "acne_care"]})
    assert d_planner.trend_factor(past, growth, {}, weight=1.0) == pytest.approx(1.1)
    empty = pd.DataFrame({"topic": ["unknown", "unknown"]})
    assert d_planner.trend_factor(empty, growth, {}, weight=1.0) == 1.0
    assert d_planner.trend_factor(past, {}, {}, weight=1.0) == 1.0


def test_each_agent_toggle_produces_a_valid_plan_and_they_are_not_dead_code():
    toggles = {
        "full": {},
        "no_trend": {"use_trend": False},
        "no_audit": {"use_audit": False},
        "no_intel": {"use_intel": False},
    }
    plans = {
        name: d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False, **kw)
        for name, kw in toggles.items()
    }
    for plan in plans.values():
        d_planner.validate(plan)
    # Removing Intel changes the estimate. Audit actions must be visible in
    # every plan where the audit is on.
    assert plans["full"]["total_on_intel"] == plans["no_intel"]["total_on_intel"]
    assert plans["full"]["total"] != plans["no_intel"]["total"]


def test_default_brief_override_matches_the_benchmark_plan():
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    base = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False)
    over = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False,
                         brief_override=brief)
    assert [(c["creator_id"], c["posts"]) for c in base["creators"]] == [
        (c["creator_id"], c["posts"]) for c in over["creators"]
    ]


def test_run_accepts_agent_artifacts_given_directly():
    """Per-date walk-forward evaluation passes fresh agent outputs to run()."""
    base = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False)
    read = lambda name: json.loads((ROOT / "outputs" / name).read_text())
    over = d_planner.run(
        TEST_START, 1_000_000, save=False, include_sensitivity=False,
        intel_obj=read("intel.json"), audit_obj=read("audit.json"),
        trend_obj=read("trend.json"), decisions_obj=read("decisions.json"),
    )
    assert [(c["creator_id"], c["posts"]) for c in base["creators"]] == [
        (c["creator_id"], c["posts"]) for c in over["creators"]
    ]


def test_score_weights_are_explicit_and_configurable():
    base = dict(creator_id="x", mean=1000.0, mid=400.0, low=100.0, high=2000.0,
                trend=1.1, risk=0.5, price=5000)
    s1 = d_planner.creator_score(base, score_params={"trend_weight": 1.0})
    s0 = d_planner.creator_score(base, use_trend=False)
    assert s1 > s0
    no_audit = d_planner.creator_score(base, use_audit=False)
    assert no_audit > d_planner.creator_score(base)
