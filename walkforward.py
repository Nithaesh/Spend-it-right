"""Per-date agent artefacts for the walk-forward evaluation.

At each weekly plan date d, all agent outputs are rebuilt from data available
before d. No forecast is reused from an earlier date:

- Trend Scout: a_trend.forecast(posts, topics, d) (retrained at d).
- Influencer Intel: b_intel.forecast_rows(posts, creators, d, ML/models.pkl)
  with the 7-day history guard.
- Campaign Auditor: AUDIT/models.pkl scores features from posts published
  <= d - 7 days; brief fit uses the same vectorizer and guard.
- Decisions: c_audit.build_decisions on the fresh artefacts.

Both stored bundles were trained before TEST_START. The plan date controls the
input history only; it never changes a fitted model.

The old static-snapshot evaluation (all dates using the 2026-10-02 artefacts)
can still be run with d_planner.backtest_dates(..., artifact_fn=lambda d: {}).
"""
from __future__ import annotations

import json
import pickle
import time
from functools import lru_cache

import pandas as pd

import a_trend
import b_intel
import c_audit
from common import ROOT, history, load


@lru_cache(maxsize=1)
def _bundles():
    with (ROOT / "ML" / "models.pkl").open("rb") as f:
        intel_bundle = pickle.load(f)
    with (ROOT / "AUDIT" / "models.pkl").open("rb") as f:
        audit_bundle = c_audit._BundleUnpickler(f).load()["bundle"]
    return intel_bundle, audit_bundle


def artifacts_for(d_as_of, posts=None, creators=None, brief=None, topics=None, verbose=False):
    """Build fresh trend, intel, audit and decision outputs for one plan date."""
    t0 = time.perf_counter()
    if posts is None or creators is None:
        creators, posts = load()
    if brief is None:
        brief = json.loads((ROOT / "AUDIT" / "brief.json").read_text(encoding="utf-8"))
    if topics is None:
        topics = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))
    intel_bundle, audit_bundle = _bundles()

    trend_rows = a_trend.forecast(posts, topics, d_as_of)
    trend_obj = {"as_of": str(d_as_of.date()), "topics": trend_rows}

    intel_rows = b_intel.forecast_rows(posts, creators, d_as_of, intel_bundle, variant="planning")
    intel_obj = {"as_of": str(d_as_of.date()), "creators": intel_rows}

    allowed = history(posts, d_as_of)
    cutoff_d = (d_as_of - pd.Timedelta(days=7)).date()
    vectorizer = audit_bundle.vectorizer
    audit_rows = []
    n_scored = 0
    for cid_raw, g in allowed.groupby("creator_id"):
        g = g.sort_values("published_at").reset_index(drop=True)
        if len(g) < 10:
            continue
        fit_val = c_audit.fit_to(g, brief["topics"], d_as_of, vectorizer=vectorizer,
                                 avoid=brief.get("avoid", []))
        if fit_val >= c_audit.FIT_THRESHOLD:
            risk, reasons, _ = audit_bundle.score_creator(g, cutoff_date=cutoff_d)
            n_scored += 1
        else:
            risk, reasons = 0.0, []
        audit_rows.append({"creator_id": str(cid_raw), "risk": risk, "fit": fit_val, "reasons": reasons})
    audit_obj = {"as_of": str(d_as_of.date()), "creators": audit_rows}

    niche_map = c_audit.infer_niche_by_creator(allowed, topics)
    decisions_obj = c_audit.build_decisions(audit_rows, intel_obj, trend_obj, creators, niche_map)
    if verbose:
        print(f"[{d_as_of.date()}] artefacts: trend={len(trend_rows)} intel={len(intel_rows)} "
              f"audit_fit_pool={n_scored}/{len(audit_rows)} decisions={len(decisions_obj.get('decisions', []))} "
              f"in {time.perf_counter() - t0:.0f}s", flush=True)
    return {"intel_obj": intel_obj, "audit_obj": audit_obj,
            "trend_obj": trend_obj, "decisions_obj": decisions_obj}


def make_artifact_fn(verbose=True):
    """Return artifact_fn(d_as_of) that loads the data once and reuses the bundles."""
    creators, posts = load()
    brief = json.loads((ROOT / "AUDIT" / "brief.json").read_text(encoding="utf-8"))
    topics = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))
    _bundles()
    return lambda d_as_of: artifacts_for(d_as_of, posts=posts, creators=creators,
                                         brief=brief, topics=topics, verbose=verbose)
