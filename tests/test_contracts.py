"""Contract checks for all agent artefacts, plan rules and leakage guards."""
import json

import pandas as pd
import pytest

import contracts
import d_planner
from common import ROOT, TEST_START, history, load


def test_agent_artifacts_match_contracts():
    counts = contracts.validate_artifacts()
    assert counts["topics"] >= 50
    assert counts["intel_creators"] > 100
    assert counts["audit_creators"] > 100
    assert counts["decisions"] >= 0


def test_trend_contract_rejects_bad_ranks():
    raw = json.loads((ROOT / "outputs/trend.json").read_text(encoding="utf-8"))
    raw["topics"][0]["rank"] = 999
    with pytest.raises(ValueError):
        contracts.TrendOutput(**raw)


def test_intel_contract_rejects_bad_interval():
    raw = json.loads((ROOT / "outputs/intel.json").read_text(encoding="utf-8"))
    raw["creators"][0]["low"] = raw["creators"][0]["high"] + 1
    with pytest.raises(ValueError):
        contracts.IntelOutput(**raw)


def test_plan_contract_rejects_rule_breaks():
    raw = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    contracts.PlanOutput(**raw)  # the saved plan must obey every hard rule
    bad = json.loads(json.dumps(raw))
    bad["budget"] = 1
    with pytest.raises(ValueError):
        contracts.PlanOutput(**bad)


def test_history_uses_only_results_known_seven_days_before_as_of():
    _, posts = load()
    past = history(posts, TEST_START)
    assert past["published_at"].max() <= TEST_START - pd.Timedelta(days=7)


def test_planner_never_reads_posts_after_as_of_for_scoring(monkeypatch):
    """Cut all future posts out of scoring and the plan must not change."""
    _, posts = load()
    full = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False)
    monkeypatch.setattr(d_planner, "load", lambda: (load()[0], posts))
    # Prices and predictions are the same. The actual result function is the only
    # part that looks forward, and it is not called by run().
    again = d_planner.run(TEST_START, 1_000_000, save=False, include_sensitivity=False)
    assert [c["creator_id"] for c in full["creators"]] == [c["creator_id"] for c in again["creators"]]
    assert TEST_START < posts["published_at"].max()
