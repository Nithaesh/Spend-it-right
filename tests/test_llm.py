"""LLM service: brief validation, budget update, fallback flags."""
import json

import c_audit
from backend import llm_service
from common import ROOT

TOGGLES = {"use_trend": True, "use_audit": True, "use_intel": True}
LIMITS = {"min_creators": 4, "max_mega": 2, "max_posts": 3, "max_share": 0.35}


def _topics():
    return c_audit.read_topics()


def test_clean_brief_filters_topics_and_clamps_budget():
    valid = list(_topics())[:2]
    raw = {"brand": "  Test Brand ", "goal": "Goal", "topics": [valid[0], "not_a_topic"],
           "avoid": ["medical claims", ""], "budget": -50}
    out = llm_service.clean_brief(raw, _topics(), 1_000_000)
    assert out["topics"] == [valid[0]]
    assert out["budget"] == llm_service.BRIEF_BUDGET_MIN
    assert out["avoid"] == ["medical claims"]
    assert out["brand"] == "Test Brand"
    huge = llm_service.clean_brief({**raw, "budget": 10**12}, _topics(), 1_000_000)
    assert huge["budget"] == llm_service.BRIEF_BUDGET_MAX


def test_parse_brief_falls_back_when_llm_is_not_available(monkeypatch):
    def no_llm(*args, **kwargs):
        return None, {"mode": "rule_fallback", "fallback": True, "tokens_in": 0,
                      "tokens_out": 0, "cost_usd": 0.0, "latency_ms": 0.0, "cached": False}

    monkeypatch.setattr(llm_service, "_call_chat_json", no_llm)
    brief, tel = llm_service.parse_brief_with_llm("Skincare brand with 500000 budget", 1_000_000)
    assert tel["fallback"] is True
    assert set(brief) == {"brand", "goal", "topics", "avoid", "budget"}
    assert 0 < brief["budget"] <= llm_service.BRIEF_BUDGET_MAX


def test_budget_change_keeps_the_custom_brief(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    brief = {**brief, "brand": "My Custom Brand", "goal": "Custom goal", "topics": ["sunscreen", "skincare"]}
    captured = {}

    def fake_run(as_of, budget=None, **kwargs):
        captured["budget"] = budget
        captured["kwargs"] = kwargs
        return {"budget": budget, "spent": 5000, "creators": [], "total": {"low": 1, "mid": 2, "high": 3}}

    monkeypatch.setattr(llm_service.d_planner, "run", fake_run)
    res = llm_service.answer_plan_question("Cut the budget to 600000", plan, TOGGLES, LIMITS, brief=brief)
    assert res["suggested_budget"] == 600000
    assert captured["budget"] == 600000
    assert captured["kwargs"]["brief_override"] == brief
    assert captured["kwargs"]["save"] is False
    assert res["brief_preserved"] is True
    assert "brief is unchanged" in res["answer"]


def test_budget_update_rejects_out_of_range_value(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    called = []
    monkeypatch.setattr(llm_service.d_planner, "run", lambda *a, **k: called.append(1))
    res = llm_service.answer_plan_question("Set budget to 99999999", plan, TOGGLES, LIMITS)
    assert "did not change" in res["answer"]
    assert not called


def test_topic_exclusion_reruns_without_that_topic(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    brief = {**brief, "topics": ["glass_skin", "sunscreen_review", "beauty"]}
    captured = {}

    def fake_run(as_of, budget=None, **kwargs):
        captured["brief"] = kwargs.get("brief_override")
        return {"budget": budget, "spent": 5000, "creators": [], "total": {"low": 1, "mid": 2, "high": 3}}

    monkeypatch.setattr(llm_service.d_planner, "run", fake_run)
    res = llm_service.answer_plan_question("Exclude the topic glass skin", plan, TOGGLES, LIMITS, brief=brief)
    assert res["excluded_topic"] == "glass_skin"
    assert res["brief_updated"] is True
    assert captured["brief"]["topics"] == ["sunscreen_review", "beauty"]
    assert captured["brief"]["brand"] == brief["brand"]
    assert "glass skin" in res["answer"]
    assert "glass_skin" in brief["topics"]  # original brief is not changed in place


def test_topic_exclusion_reports_when_topic_is_not_in_brief(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    called = []
    monkeypatch.setattr(llm_service.d_planner, "run", lambda *a, **k: called.append(1))
    res = llm_service.answer_plan_question("Drop topic acne_care", plan, TOGGLES, LIMITS, brief=brief)
    assert "not in the current brief" in res["answer"]
    assert not called


def test_risk_tolerance_changes_the_uncertainty_penalty(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    captured = {}

    def fake_run(as_of, budget=None, **kwargs):
        captured["score_params"] = kwargs.get("score_params")
        return {"budget": budget, "spent": 5000, "creators": [], "total": {"low": 1, "mid": 2, "high": 3}}

    monkeypatch.setattr(llm_service.d_planner, "run", fake_run)
    low = llm_service.answer_plan_question("Set risk tolerance to low", plan, TOGGLES, LIMITS)
    assert low["risk_tolerance"] == "low"
    assert captured["score_params"]["risk_aversion"] == 0.15
    high = llm_service.answer_plan_question("Use a high risk tolerance", plan, TOGGLES, LIMITS)
    assert high["risk_tolerance"] == "high"
    assert captured["score_params"]["risk_aversion"] == 0.0


def test_topic_exclusion_accepts_a_plain_brief_topic(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    captured = {}

    def fake_run(as_of, budget=None, **kwargs):
        captured["brief"] = kwargs.get("brief_override")
        return {"budget": budget, "spent": 246000, "creators": [{}, {}], "total": {"low": 1, "mid": 2, "high": 3}}

    monkeypatch.setattr(llm_service.d_planner, "run", fake_run)
    res = llm_service.answer_plan_question("Exclude the topic skincare", plan, TOGGLES, LIMITS, brief=brief)
    assert res["excluded_topic"] == "skincare"
    assert res["brief_updated"] is True
    assert "skincare" not in captured["brief"]["topics"]
    assert "sunscreen" in captured["brief"]["topics"]
    assert "Done. I removed skincare" in res["answer"]
    assert "Topics now:" in res["answer"]
    assert "skincare" in brief["topics"]


def test_topic_exclusion_never_removes_the_last_topic(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    brief = {**json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8")), "topics": ["skincare"]}
    called = []
    monkeypatch.setattr(llm_service.d_planner, "run", lambda *a, **k: called.append(1))
    res = llm_service.answer_plan_question("Exclude the topic skincare", plan, TOGGLES, LIMITS, brief=brief)
    assert "last topic" in res["answer"]
    assert not called


def test_general_answer_rejects_a_list_of_bare_numbers(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(
        llm_service, "_call_chat_json",
        lambda *a, **k: ({"answer": "250000, 246000, 7, 140377, 287602, 620039, 0.17"}, {"mode": "live_llm"}),
    )
    res = llm_service.answer_plan_question("How does this plan look?", plan, TOGGLES, LIMITS)
    assert "Current plan spends" in res["answer"]
    assert res["telemetry"]["mode"] == "rule_fallback"


def test_general_answer_marks_the_rule_fallback(monkeypatch):
    plan = json.loads((ROOT / "outputs/plan.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(
        llm_service, "_call_chat_json",
        lambda *a, **k: (None, {"mode": "rule_fallback", "fallback": True, "cost_usd": 0.0, "latency_ms": 0.0}),
    )
    res = llm_service.answer_plan_question("How reliable is this plan?", plan, TOGGLES, LIMITS)
    assert res["telemetry"]["fallback"] is True
    assert "language model is not available" in res["answer"]


def test_number_guardrail_accepts_grounded_and_rejects_invented_numbers():
    assert c_audit.validate_numbers("Risk is 0.81 with 3 posts.", [0.81, 3, 1]) == []
    errs = c_audit.validate_numbers("This creator will get 987654 views.", [0.81, 3])
    assert errs
