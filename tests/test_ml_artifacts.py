"""Model artefact and evaluation evidence checks (no retraining)."""
import json
import pickle

import b_intel
from common import ROOT, TEST_START, load


def _bundle():
    with (ROOT / "ML" / "models.pkl").open("rb") as f:
        return pickle.load(f)


def test_intel_bundle_predicts_ordered_intervals_for_unseen_creators():
    creators, posts = load()
    unseen = set(creators.loc[creators["unseen"] == 1, "creator_id"])
    subset = posts[posts["creator_id"].isin(list(unseen)[:5])]
    rows = b_intel.forecast_rows(subset, creators, TEST_START, _bundle(), variant="planning")
    assert rows, "expected predictions for unseen creators"
    for r in rows:
        assert {"creator_id", "usual", "low", "mid", "high", "mean"} <= set(r)
        assert 0 <= r["low"] <= r["mid"] <= r["high"]
        assert r["creator_id"] in unseen


def test_ml_evaluation_reports_required_evidence():
    ev = json.loads((ROOT / "ML" / "evaluation_and_config.json").read_text(encoding="utf-8"))
    assert ev["is_mock_data"] is False
    ft = {r["label"]: r for r in ev["final_test"]}
    base = ft["Baseline (All Test)"]
    main = ft["Main [historical_plus_topic_plus_caption] (All Test)"]
    assert main["mae"] < base["mae"]
    assert 0.75 <= main["coverage"] <= 0.85
    boot = ev["bootstrap_main"]
    assert boot["n_creators"] >= 100
    assert boot["ci_95_low"] > 0 and boot["clear_win"] is True
    # Unseen creators are reported, with the honest result for the 3-post scenario.
    assert any("Unseen" in k for k in ft)
    assert ev["bootstrap_unseen_planning"]["clear_win"] is False
    assert ev["reproducibility"]["n_bootstrap"] == 1000


def test_auditor_evaluation_beats_the_jump_baseline_on_all_four_readings():
    ev = json.loads((ROOT / "AUDIT" / "evaluation_and_config.json").read_text(encoding="utf-8"))
    draws = ev["final_eval_20_draws"]
    assert len(draws) == 4
    for d in draws:
        assert d["auditor_avg"]["total"] > d["jump_baseline_avg"]["total"]
        assert d["auditor_avg"]["total"] >= 7.5


def test_llm_baseline_artifact_is_complete_and_intel_wins():
    path = ROOT / "outputs" / "llm_baseline.json"
    assert path.exists()
    lb = json.loads(path.read_text(encoding="utf-8"))
    assert lb["n_sample"] == 200 and lb["n_scored"] == 200
    assert lb["fallbacks"] == 0
    assert len(lb["prompt_sha256"]) == 64
    assert lb["intel_planning_mae"] < lb["baseline_usual_mae"]
    assert lb["intel_planning_mae"] < lb["llm_mae"]
    assert lb["intel_beats_llm"] is True
    assert len(lb["rows"]) == 200


def test_trend_evaluation_beats_previous_growth_and_random():
    rows = json.loads((ROOT / "outputs" / "scoreboards_cache.json").read_text(encoding="utf-8"))["data"]["trend_5date"]
    model = sum(r["model_hits"] for r in rows) / len(rows)
    base = sum(r["baseline_hits"] for r in rows) / len(rows)
    rand = sum(r["random_expected"] for r in rows) / len(rows)
    assert model > base and model > rand
    assert len(rows) == 5
