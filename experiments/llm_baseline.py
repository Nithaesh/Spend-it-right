"""LLM baseline vs Influencer Intel on 200 final-test posts.

Frozen prompt, deterministic sample (seed 42). The model sees only pre-post
information (7-day guard): the creator's topic, last 10 results, recent
captions and activity. It returns a predicted ratio (next result / usual) and
an 80% range. The same rows are scored with the stored Intel planning model.

Two frozen prompts are scored on the same 200 rows (A_base is the original
prompt; B_analyst is a fuller analyst instruction).

Run: python experiments/llm_baseline.py
Output: outputs/llm_baseline.json (cache: outputs/llm_baseline_cache.json)
"""
from __future__ import annotations

import json
import math
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import llm_service  # noqa: E402
from common import COLLECTED, TEST_START, load  # noqa: E402

SEED = 42
N_SAMPLE = 200
TEST_END = COLLECTED - pd.Timedelta(days=30)
GUARD_DAYS = 7
MIN_HISTORY = 10
CACHE_PATH = ROOT / "outputs" / "llm_baseline_cache.json"
OUT_PATH = ROOT / "outputs" / "llm_baseline.json"
SYSTEM_PROMPT = (
    "You forecast social media engagement. Given a creator's recent public like counts and captions, "
    "predict the likes of their next post as a multiple of their usual result (the median of their last "
    "10 posts). Return JSON only: {\"ratio\": number, \"low\": number, \"high\": number}. "
    "The 80% range is low..high of the ratio. Use only the evidence given."
)
# Second frozen prompt: a fuller analyst instruction with explicit weighting and spread.
SYSTEM_PROMPT_B = (
    "You are a careful short-term forecasting analyst. Use the creator's last 10 likes, "
    "their recent captions and posting rhythm to predict the next post's likes as a multiple "
    "of their usual result (the median of their last 10 posts). Weigh recent posts more than "
    "old ones. Note whether the last few results sit above or below the usual result, and do "
    "not assume a viral spike. The 80% range must reflect the spread of the last 10 likes. "
    "Use only the evidence given. Return JSON only: {\"ratio\": number, \"low\": number, \"high\": number}."
)
PROMPTS = [
    ("A_base", SYSTEM_PROMPT, "llm", ""),
    ("B_analyst", SYSTEM_PROMPT_B, "llm_b", "|prompt_b"),
]


def _sample_rows():
    """200 final-test rows with a 7-day guard, deterministic seed 42."""
    creators, posts = load()
    topic_list = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))
    records = []
    for cid, g in posts.groupby("creator_id", sort=False):
        g = g.sort_values("published_at")
        res = pd.to_numeric(g["result"], errors="coerce").fillna(0.0).clip(lower=0).to_numpy(dtype=float)
        ts = pd.to_datetime(g["published_at"])
        days = ts.to_numpy(dtype="datetime64[D]").astype("int64")
        caps = g["caption"].fillna("").astype(str).tolist()
        topics = g["topic"].fillna("unknown").astype(str).tolist()
        for i in range(len(g)):
            date = ts.iloc[i]
            if date >= TEST_END or date >= COLLECTED:
                break
            if date < TEST_START:
                continue
            d_day = int(days[i])
            j = int(np.searchsorted(days, d_day - GUARD_DAYS, side="right"))
            if j < MIN_HISTORY:
                continue
            usual = float(np.median(res[:j][-10:]))
            y = float(np.log((res[i] + 1.0) / (usual + 1.0)))
            records.append({
                "creator_id": str(cid), "post_id": str(g["post_id"].iloc[i]),
                "date": str(pd.Timestamp(date).date()), "topic": topics[i],
                "usual": usual, "result": float(res[i]), "y": y,
                "hist_res": [int(v) for v in res[:j][-10:]],
                "hist_caps": [c[:120] for c in caps[:i][-3:]],
                "days_since": int(d_day - int(days[j - 1])),
                "posts_28d": int(np.sum((d_day - days[:j]) < 28)),
                "weekday": pd.Timestamp(date).weekday(),
            })
    rng = np.random.default_rng(SEED)
    idx = sorted(rng.choice(len(records), size=min(N_SAMPLE, len(records)), replace=False).tolist())
    rows = [records[k] for k in idx]
    # Intel planning-model prediction with the same 7-day guard.
    sys.path.insert(0, str(ROOT / "ML"))
    import train_intel  # noqa: WPS433
    with (ROOT / "ML" / "models.pkl").open("rb") as f:
        bundle = pickle.load(f)
    lines = _intel_matrix(rows, bundle, train_intel)
    mid = bundle["plan_mid"].predict(lines)
    lo = bundle["plan_lo"].predict(lines) - float(bundle["delta_plan"])
    hi = bundle["plan_hi"].predict(lines) + float(bundle["delta_plan"])
    for r, m, l, h in zip(rows, mid, lo, hi):
        r["intel_log_mid"] = float(m)
        r["intel_log_low"] = float(l)
        r["intel_log_high"] = float(h)
    return rows, bundle


def _intel_matrix(rows, bundle, train_intel):
    """Build the 28 historical features for each sampled row (same as training)."""
    _, posts = load()
    by = {str(cid): g.sort_values("published_at") for cid, g in posts.groupby("creator_id")}
    feats = []
    for r in rows:
        g = by[r["creator_id"]]
        res = pd.to_numeric(g["result"], errors="coerce").fillna(0.0).clip(lower=0).to_numpy(dtype=float)
        ts = pd.to_datetime(g["published_at"])
        days = ts.to_numpy(dtype="datetime64[D]").astype("int64")
        target = pd.Timestamp(r["date"])
        d_day = int(target.to_datetime64().astype("datetime64[D]").astype("int64"))
        j = int(np.searchsorted(days, d_day - GUARD_DAYS, side="right"))
        feats.append(train_intel.hist_features_np(res[:j], days[:j], d_day, target.weekday(), target.month))
    return np.vstack(feats)


def _prompt_for(r):
    user = {
        "topic": r["topic"],
        "usual_likes_last10_median": round(r["usual"], 2),
        "last_10_likes_oldest_to_newest": r["hist_res"],
        "recent_captions_oldest_to_newest": r["hist_caps"],
        "days_since_last_post": r["days_since"],
        "posts_last_28_days": r["posts_28d"],
        "day_of_week": r["weekday"],
    }
    return "Creator evidence:\n" + json.dumps(user, ensure_ascii=False)


def _ask_llm(r, system_prompt=SYSTEM_PROMPT):
    parsed, tel = llm_service._call_chat_json(system_prompt, _prompt_for(r))
    out = {"ok": False, "tokens_in": tel.get("tokens_in", 0), "tokens_out": tel.get("tokens_out", 0),
           "cost_usd": tel.get("cost_usd", 0.0), "fallback": tel.get("fallback", True),
           "error": str(tel.get("error", tel.get("fallback_reason", "")))[:200]}
    if isinstance(parsed, dict):
        try:
            ratio = float(parsed.get("ratio"))
            low = float(parsed.get("low", ratio))
            high = float(parsed.get("high", ratio))
        except (TypeError, ValueError):
            return out
        if math.isfinite(ratio) and ratio > 0:
            ratio = max(ratio, 0.01)
            low, high = sorted((max(low, 0.01), max(high, 0.01)))
            out.update({"ok": True, "ratio": ratio, "low": low, "high": high,
                        "log_pred": float(np.log(ratio)),
                        "log_low": float(np.log(low)), "log_high": float(np.log(high))})
    return out


def _prompt_metrics(rows, row_key, system_prompt):
    """Score one prompt on the same rows and return its summary block."""
    ok = [r for r in rows if r.get(row_key, {}).get("ok")]
    y = np.asarray([r["y"] for r in ok], dtype=float)
    intel = np.asarray([r["intel_log_mid"] for r in ok], dtype=float)
    llm = np.asarray([r[row_key]["log_pred"] for r in ok], dtype=float)
    llm_lo = np.asarray([r[row_key]["log_low"] for r in ok], dtype=float)
    llm_hi = np.asarray([r[row_key]["log_high"] for r in ok], dtype=float)
    intel_lo = np.asarray([r["intel_log_low"] for r in ok], dtype=float)
    intel_hi = np.asarray([r["intel_log_high"] for r in ok], dtype=float)
    mae = lambda pred: float(np.mean(np.abs(y - pred)))
    cover = lambda lo, hi: float(np.mean((y >= lo) & (y <= hi)))
    return {
        "n_scored": len(ok),
        "prompt_sha256": __import__("hashlib").sha256(system_prompt.encode("utf-8")).hexdigest(),
        "system_prompt": system_prompt,
        "baseline_usual_mae": mae(np.zeros_like(y)),
        "intel_planning_mae": mae(intel),
        "intel_planning_coverage": cover(intel_lo, intel_hi),
        "llm_mae": mae(llm),
        "llm_coverage": cover(llm_lo, llm_hi),
        "llm_median_ratio": float(np.median([r[row_key]["ratio"] for r in ok])) if ok else None,
        "intel_beats_llm": bool(mae(intel) < mae(llm)),
        "llm_beats_usual_baseline": bool(mae(llm) < mae(np.zeros_like(y))),
        "tokens_in": int(sum(r[row_key]["tokens_in"] for r in ok)),
        "tokens_out": int(sum(r[row_key]["tokens_out"] for r in ok)),
        "cost_usd": round(float(sum(r[row_key]["cost_usd"] for r in ok)), 6),
        "fallbacks": int(sum(1 for r in rows if not r.get(row_key, {}).get("ok"))),
    }


def main():
    rows, bundle = _sample_rows()
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    model = llm_service.llm_status()["model"]
    t0 = time.time()
    for label, system_prompt, row_key, suffix in PROMPTS:
        print(f"[prompt {label}] start", flush=True)
        for i, r in enumerate(rows):
            key = f"{r['post_id']}|{model}{suffix}"
            if key not in cache or not cache[key].get("ok"):
                for attempt in range(6):
                    cache[key] = _ask_llm(r, system_prompt)
                    if cache[key].get("ok"):
                        break
                    # Rate limit or temporary error: wait, then try the same row again.
                    print(f"[retry {attempt + 1}] {label} {r['post_id']}: {cache[key].get('error', '')[:120]}", flush=True)
                    time.sleep(8)
                CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
                if i % 10 == 0:
                    print(f"[{label}] {i + 1}/{len(rows)} elapsed {time.time() - t0:.0f}s", flush=True)
                time.sleep(1.5)
            r[row_key] = cache[key]
        CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
        done = sum(1 for r in rows if r.get(row_key, {}).get("ok"))
        print(f"[prompt {label}] done {done}/{len(rows)} in {time.time() - t0:.0f}s", flush=True)

    base = _prompt_metrics(rows, "llm", SYSTEM_PROMPT)
    variants = []
    for label, system_prompt, row_key, _suffix in PROMPTS:
        m = {"label": label, **_prompt_metrics(rows, row_key, system_prompt)}
        variants.append(m)
        print(f"{label}: n={m['n_scored']} mae={m['llm_mae']:.4f} coverage={m['llm_coverage']:.1%} "
              f"intel_beats_llm={m['intel_beats_llm']} fallbacks={m['fallbacks']} cost=${m['cost_usd']}", flush=True)
    ok = [r for r in rows if r.get("llm", {}).get("ok")]
    summary = {
        "n_sample": len(rows), "n_scored": base["n_scored"], "seed": SEED, "model": model,
        "prompt_sha256": base["prompt_sha256"],
        "system_prompt": base["system_prompt"],
        "sample_start": min(r["date"] for r in rows), "sample_end": max(r["date"] for r in rows),
        "metric": "mean absolute error of log((result+1)/(usual+1))",
        "baseline_usual_mae": base["baseline_usual_mae"],
        "intel_planning_mae": base["intel_planning_mae"],
        "intel_planning_coverage": base["intel_planning_coverage"],
        "llm_mae": base["llm_mae"],
        "llm_coverage": base["llm_coverage"],
        "llm_median_ratio": base["llm_median_ratio"],
        "intel_beats_llm": base["intel_beats_llm"],
        "llm_beats_usual_baseline": base["llm_beats_usual_baseline"],
        "tokens_in": base["tokens_in"],
        "tokens_out": base["tokens_out"],
        "cost_usd": base["cost_usd"],
        "fallbacks": base["fallbacks"],
        "n_prompts": len(variants),
        "prompt_variants": variants,
        "rows": [{
            "creator_id": r["creator_id"], "post_id": r["post_id"], "date": r["date"], "topic": r["topic"],
            "y": round(r["y"], 4), "baseline_mae": round(abs(r["y"]), 4),
            "intel_mae": round(abs(r["y"] - r["intel_log_mid"]), 4),
            "llm_mae": round(abs(r["y"] - r["llm"]["log_pred"]), 4) if r.get("llm", {}).get("ok") else None,
            "llm_ratio": r.get("llm", {}).get("ratio"),
        } for r in rows],
    }
    OUT_PATH.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"n_scored={len(ok)} baseline={summary['baseline_usual_mae']:.4f} "
          f"intel={summary['intel_planning_mae']:.4f} (cov {summary['intel_planning_coverage']:.1%}) "
          f"llm={summary['llm_mae']:.4f} (cov {summary['llm_coverage']:.1%}) "
          f"cost=${summary['cost_usd']} fallbacks={summary['fallbacks']} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
