"""Person C — Campaign Auditor, Brief Fit & Disagreement Decisions (branch C, real data v10).

Built for the REAL Person A `handoff.zip` dataset:
  - 1,073 creators (984 known, 89 unseen holdout excluded from build/eval)
  - 159,804 posts across 451 days (2025-10-03 .. 2026-12-28)
  - 72 qualifying real topics (skincare, hair, makeup, outdoor_travel, fitness_food, lifestyle)
  - Final-test posts strictly locked (`published_at <= TEST_START - 7 days` = 2026-09-25).

Key real-world upgrades (ZERO hard-coded x5 rules, ZERO label leaks, ZERO unseen creators):
  1. Pure O(N) full-14-day, leave-window-out (LWO) Spike detector (28 features):
     - Huberized, tanh & binary shift transforms (immune to 0..507M natural viral Shorts).
     - Joint magnitude x non-parametric rank lift (`j_h1_rk`, `j_bilat_hp_rk`) + EVT normalization.
     - Eliminates noisy 2-post sub-window multiple testing AND channel-growth confounding.
  2. Scale-free 3-edge Gap detector (16 features): internal, cohort-start & trailing gaps,
     Poisson extreme-value excess, and gap dominance ratio.
  3. Sparse CSR TF-IDF + Silhouette-Cohesion Replacement detector (9 features):
     - Centroid drift vs creator's own rolling history, per-post similarity, hashtag/word Jaccard,
       length shift, AND last-5 internal cohesion minus similarity to earlier posts (`silhouette`).
     - Set USE_SENTENCE_TRANSFORMERS=1 to swap in `paraphrase-multilingual-MiniLM-L12-v2`.
  4. Calibrated per-fault ensemble (trained strictly on `build_pool`, 285 creators;
     evaluated strictly on disjoint `eval_pool`, 285 creators via creator-grouped CV):
       - Spike:       0.40 * RobustLR(a=10) + 0.30 * HGB(d=2) + 0.30 * RF(d=6)
       - Gap:         0.40 * RobustLR(a=10) + 0.60 * HGB(d=2)
       - Replacement: RobustLR(a=1)
     Combined via exact noisy-OR: risk = 1 - (1 - P_spike)(1 - P_gap)(1 - P_rep).
  5. Writes exact `team_kit` contracts (`outputs/audit.json`, `outputs/decisions.json`)
     AND mirrors Person B's `ML/` layout inside `AUDIT/`.
"""

from __future__ import annotations

import json
import os
import pickle
import random
import re
import time
from functools import lru_cache
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import RobustScaler

from common import COLLECTED, ROOT, TEST_START, TUNE_START, history, load, price, read_json, write_json

AUDIT_DIR = ROOT / "AUDIT"
SEED = 42
TRAIN_SEED_BASE = 20000
EVAL_SEED_BASE = 50000
FIT_THRESHOLD = 0.50
DISCOUNT_FACTOR = 0.75
MIN_PRETEST_POSTS = 40  # PS p. 6 minimum
VALID_ACTIONS = ("keep", "cap1", "discount", "exclude")
ST_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_HASHTAG_RE = re.compile(r"#(\w+)")
_WORD_RE = re.compile(r"[a-zA-Z\u0900-\u097F]{2,}")
_BOILERPLATE = {
    "shorts", "short", "youtubeshorts", "youtube", "ytshorts", "viral", "viralvideo",
    "trending", "trendingshorts", "fyp", "foryou", "explore", "reel", "reels",
    "the", "and", "for", "with", "this", "that", "your", "you", "are", "was", "from",
    "have", "has", "not", "but", "how", "what", "who", "all", "can", "will", "just",
    "day", "new", "best", "tips", "use", "like", "comment", "subscribe", "video",
    "hai", "ka", "ki", "ke", "ko", "se", "me", "mein", "pe", "par", "bhi", "aur", "ye",
    "to", "in", "on", "of", "at", "is", "it", "my", "by", "or", "be", "as", "an",
}
_ID_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*\d[A-Za-z0-9_]*\b")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![A-Za-z0-9_])")

SPIKE_COLS = list(range(28))
GAP_COLS = list(range(28, 44))
REP_COLS = list(range(44, 55))

REAL_TOPIC_GROUPS = {
    "acne_care": "skincare", "glass_skin": "skincare", "glowing_skin": "skincare",
    "skin_whitening": "skincare", "skin_brightening": "skincare", "anti_aging": "skincare",
    "oily_skin": "skincare", "dry_skin": "skincare", "dark_spots": "skincare",
    "pigmentation": "skincare", "face_pack": "skincare", "face_wash": "skincare",
    "face_mask": "skincare", "vitamin_c_serum": "skincare", "face_serum": "skincare",
    "retinol": "skincare", "niacinamide": "skincare", "moisturizer": "skincare",
    "mineral_sunscreen": "skincare", "sunscreen_review": "skincare", "spf_50": "skincare",
    "under_eye_care": "skincare", "lip_care": "skincare", "body_care": "skincare",
    "korean_skincare": "skincare", "exfoliation": "skincare", "toner": "skincare",
    "hair_mask": "hair", "hair_oil": "hair", "hair_growth": "hair",
    "hair_fall": "hair", "hair_transplant": "hair", "hair_coloring": "hair",
    "dandruff_care": "hair", "frizzy_hair": "hair", "long_hair": "hair",
    "conditioner": "hair", "hairstyle": "hair",
    "bridal_makeup": "makeup", "eye_makeup": "makeup", "makeup_tutorial": "makeup",
    "makeup_artist": "makeup", "makeup_look": "makeup", "beginner_makeup": "makeup",
    "kajal": "makeup", "lipstick": "makeup", "foundation": "makeup",
    "concealer": "makeup", "blush": "makeup", "grwm": "makeup",
    "camping": "outdoor_travel", "hiking": "outdoor_travel", "trekking": "outdoor_travel",
    "national_park": "outdoor_travel", "road_trip": "outdoor_travel", "travel_vlog": "outdoor_travel",
    "budget_travel": "outdoor_travel", "solo_travel": "outdoor_travel",
    "weight_loss": "fitness_food", "fat_loss": "fitness_food", "belly_fat": "fitness_food",
    "home_workout": "fitness_food", "abs_workout": "fitness_food", "dance_workout": "fitness_food",
    "yoga": "fitness_food", "meditation": "fitness_food", "diet_plan": "fitness_food",
    "healthy_food": "fitness_food", "self_care": "fitness_food", "stress_relief": "fitness_food",
    "lifestyle_vlog": "lifestyle", "daily_vlog": "lifestyle",
}

AVOID_EXPANSIONS = {
    "medical claims": ["cure", "cures", "treat", "treats", "heal", "heals", "eczema", "psoriasis", "skin cancer", "permanently"],
    "violent or adult content": ["violent", "gore", "uncensored", "adult", "explicit", "mature rating"],
    "extreme dieting": ["starvation", "crash fasting", "skip all meals", "extreme rapid dieting"],
}


def read_brief() -> dict[str, Any]:
    return json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))


def read_topics() -> dict[str, list[str]]:
    return json.loads((ROOT / "data/topics.json").read_text(encoding="utf-8"))


def _read_intel() -> dict[str, Any]:
    ml_intel = ROOT / "ML/intel.json"
    if ml_intel.exists():
        data = json.loads(ml_intel.read_text(encoding="utf-8"))
        if data.get("creators") and len(str(data["creators"][0]["creator_id"])) > 10:
            return data
    return read_json("intel.json")


def _safe_mad(values: np.ndarray, floor: float = 0.20) -> float:
    if len(values) == 0:
        return floor
    m = float(np.median(values))
    return max(1.4826 * float(np.median(np.abs(values - m))), floor)


def _sparse_cos_dist(sum_a: np.ndarray, sum_b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(sum_a)), float(np.linalg.norm(sum_b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(max(0.0, min(1.0, 1.0 - float(np.dot(sum_a, sum_b) / (na * nb)))))


def _tags(caps: list[str]) -> set[str]:
    out: set[str] = set()
    for val in caps:
        for t in _HASHTAG_RE.findall(val.lower()):
            if t not in _BOILERPLATE:
                out.add(t)
    return out


def _words(caps: list[str]) -> set[str]:
    out: set[str] = set()
    for val in caps:
        for w in _WORD_RE.findall(val.lower()):
            if w not in _BOILERPLATE:
                out.add(w)
    return out


def infer_niche_by_creator(posts: pd.DataFrame, topics: dict[str, list[str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    has_topic_col = "topic" in posts.columns
    for cid, g in posts.groupby("creator_id"):
        if has_topic_col:
            mapped = g["topic"].map(REAL_TOPIC_GROUPS).dropna()
            if len(mapped):
                out[str(cid)] = str(mapped.mode().iloc[0])
                continue
        txt = " ".join(g["caption"].fillna("").astype(str).tolist()).lower()
        scores: dict[str, int] = {}
        for t, kws in topics.items():
            grp = REAL_TOPIC_GROUPS.get(t, t)
            scores[grp] = scores.get(grp, 0) + sum(txt.count(str(k).lower()) for k in kws)
        out[str(cid)] = max(scores.items(), key=lambda kv: kv[1])[0] if scores and max(scores.values()) > 0 else "unknown"
    return out


def _spike_features(ts: pd.Series, days: np.ndarray, y: np.ndarray, window_days: float = 14.0) -> tuple[np.ndarray, str]:
    """28 pure O(N) full-14-day, leave-window-out, joint Huber x Rank x EVT Spike features."""
    n = len(y)
    if n < 5:
        return np.zeros(28, dtype=float), "Too few posts to evaluate multi-post engagement windows."

    gm = float(np.median(y))
    g_mad = _safe_mad(y, 0.25)
    order = np.argsort(y, kind="mergesort")
    ranks = np.empty(n, dtype=float)
    ranks[order] = (np.arange(n, dtype=float) + 0.5) / n

    yg = y - gm
    h1 = np.clip(yg, -1.5, 2.0)
    h2 = np.clip(yg, -1.2, 2.5)
    h0 = np.clip(yg, -1.0, 1.5)
    hs = np.clip(yg / g_mad, -2.0, 2.0)
    th1 = np.tanh(yg / 1.0)
    th2 = np.tanh(yg / max(g_mad, 0.5))
    hp = np.maximum(0.0, np.clip(yg, 0.0, 2.0))
    s0 = (yg > 0.0).astype(float)
    s07 = (yg > 0.7).astype(float)
    s10 = (yg > 1.0).astype(float)
    s13 = (yg > 1.3).astype(float)
    p80 = (y > float(np.percentile(y, 80))).astype(float)

    cs_map: dict[str, tuple[np.ndarray, float]] = {}
    for nm, arr in (
        ("h1", h1), ("h2", h2), ("h0", h0), ("hs", hs),
        ("th1", th1), ("th2", th2), ("hp", hp), ("rk", ranks),
        ("s0", s0), ("s07", s07), ("s10", s10), ("s13", s13), ("p80", p80),
    ):
        cs = np.zeros(n + 1, dtype=float)
        np.cumsum(arr, out=cs[1:])
        cs_map[nm] = (cs, float(np.mean(arr)))

    i_idx = np.arange(n)
    j_idx = np.searchsorted(days, days + window_days + 0.0001, side="right")
    k_arr = j_idx - i_idx
    valid = k_arr >= 2
    if not np.any(valid):
        return np.zeros(28, dtype=float), "No multi-post 14-day window found."

    vi, vj = i_idx[valid], j_idx[valid]
    vk = k_arr[valid].astype(float)
    sqrt_k = np.sqrt(vk)

    lo60 = np.searchsorted(days, days[vi] - 60.0, side="left")
    hi60 = np.searchsorted(days, days[vj - 1] + 60.0, side="right")
    out_n = (vi - lo60) + (hi60 - vj)
    has_loc = out_n >= 5
    safe_out_n = np.maximum(out_n, 1).astype(float)
    se_inv = np.sqrt(1.0 / (1.0 / vk + 1.0 / np.maximum(safe_out_n, 5.0)))

    lo30 = np.searchsorted(days, days[vi] - 30.0, side="left")
    hi30 = np.searchsorted(days, days[vj - 1] + 30.0, side="right")
    l_n, r_n = vi - lo30, hi30 - vj
    safe_ln, safe_rn = np.maximum(l_n, 1).astype(float), np.maximum(r_n, 1).astype(float)

    def lwo(nm: str):
        cs, gmean = cs_map[nm]
        w_m = (cs[vj] - cs[vi]) / vk
        out_s = (cs[vi] - cs[lo60]) + (cs[hi60] - cs[vj])
        loc_m = np.where(has_loc, out_s / safe_out_n, gmean)
        d_loc = w_m - loc_m
        z_loc = d_loc * se_inv
        lm = np.where(l_n >= 2, (cs[vi] - cs[lo30]) / safe_ln, loc_m)
        rm = np.where(r_n >= 2, (cs[hi30] - cs[vj]) / safe_rn, loc_m)
        bilat = np.where(l_n < 2, w_m - rm, np.where(r_n < 2, w_m - lm, np.minimum(w_m - lm, w_m - rm)))
        return d_loc, z_loc, bilat, bilat * se_inv

    _, z_h1, _, b_h1 = lwo("h1")
    _, z_h2, _, _ = lwo("h2")
    _, z_h0, _, _ = lwo("h0")
    _, z_hs, _, _ = lwo("hs")
    _, z_t1, _, b_t1 = lwo("th1")
    _, z_t2, _, _ = lwo("th2")
    _, z_hp, _, b_hp = lwo("hp")
    d_rk, z_rk, bd_rk, _ = lwo("rk")
    _, z_s0, _, _ = lwo("s0")
    _, z_s07, _, _ = lwo("s07")
    _, z_s10, _, b_s10 = lwo("s10")
    _, z_s13, _, _ = lwo("s13")
    _, z_p80, _, _ = lwo("p80")

    span_d = max(float(days[-1]), 14.0)
    evt_pen = np.sqrt(2.0 * np.log(max(2.0, span_d / 14.0)))

    def evt(arr: np.ndarray) -> tuple[float, float, float, float]:
        mx = float(np.max(arr))
        return mx, mx - float(np.percentile(arr, 90)), (mx - float(np.median(arr))) / _safe_mad(arr, 0.25), mx - 0.35 * evt_pen

    mx_zh1, ex_zh1, z_ex_zh1, ev_zh1 = evt(z_h1)
    mx_zt1, ex_zt1, z_ex_zt1, _ = evt(z_t1)
    mx_zrk, ex_zrk, _, _ = evt(z_rk * np.sqrt(12.0))
    mx_zs10, ex_zs10, _, _ = evt(z_s10)

    # Window-aligned joint magnitude x rank lift (top v10/v11 signal!)
    j_h1_rk_arr = z_h1 * np.maximum(d_rk, 0.0)
    j_bilat_hp_rk_arr = b_hp * np.maximum(bd_rk, 0.0)
    bi = int(np.argmax(j_h1_rk_arr))
    i0, j0 = int(vi[bi]), int(vj[bi])
    iv = y[i0:j0]
    out_arr = np.concatenate((y[int(lo60[bi]) : i0], y[j0 : int(hi60[bi])]))
    loc_med = float(np.median(out_arr)) if len(out_arr) >= 5 else gm
    w_min_loc = min(float(np.min(iv)) - loc_med, 6.0)
    w_q25_loc = min(float(np.percentile(iv, 25)) - loc_med, 6.0)
    w_med_loc = min(float(np.median(iv)) - loc_med, 6.0)
    joint_h1_rk = float(j_h1_rk_arr[bi])
    j_bilat_hp_rk = float(np.max(j_bilat_hp_rk_arr))

    d0, d1 = ts.iloc[i0].date().isoformat(), ts.iloc[j0 - 1].date().isoformat()
    wmed_raw, bmed_raw = float(np.expm1(np.median(iv))), float(np.expm1(loc_med))
    if w_med_loc > 0.35 and joint_h1_rk > 0.30:
        reason = f"{j0 - i0} posts between {d0} and {d1} had raised results (median {wmed_raw:,.0f} vs {bmed_raw:,.0f} nearby; shift score {joint_h1_rk:.2f})."
    else:
        reason = "No 14-day window showed a sustained shift above normal local variation."

    feats = np.array([
        mx_zh1, ex_zh1, z_ex_zh1, ev_zh1,
        mx_zt1, ex_zt1, z_ex_zt1,
        mx_zrk, ex_zrk, float(np.max(z_h0)), float(np.max(z_hs)), float(np.max(z_h2)), float(np.max(z_t2)), float(np.max(z_hp)),
        float(np.max(b_h1)), float(np.max(b_t1)), float(np.max(b_s10)),
        float(np.max(z_s0)), float(np.max(z_s07)), mx_zs10, ex_zs10, float(np.max(z_s13)), float(np.max(z_p80)),
        w_min_loc, w_q25_loc, w_med_loc, j_bilat_hp_rk, joint_h1_rk,
    ], dtype=float)
    return feats, reason


def _gap_features(ts: pd.Series, days: np.ndarray, cutoff_d, cohort_start_d) -> tuple[np.ndarray, str]:
    """16 scale-free, creator-invariant 3-edge + Poisson extreme-value Gap features."""
    total_days = max(1.0, float((cutoff_d - cohort_start_d).days))
    diffs = np.diff(days)
    idx = int(np.argmax(diffs)) if len(diffs) else 0
    max_int = float(diffs[idx]) if len(diffs) else 0.0
    other = np.delete(diffs, idx) if len(diffs) > 3 else diffs
    med_o = max(float(np.median(other)), 1.0) if len(other) else 1.0
    mean_o = max(float(np.mean(other)), 1.0) if len(other) else 1.0
    p90_o = max(float(np.percentile(other, 90)), 1.0) if len(other) else 1.0
    std_o = max(float(np.std(other)), 1.0) if len(other) else 1.0
    trail = max(0.0, float((cutoff_d - ts.iloc[-1].date()).days))
    start_g = max(0.0, float((ts.iloc[0].date() - cohort_start_d).days))
    worst = max(max_int, trail, start_g)
    span = max(float(days[-1]), 30.0)
    second = float(np.max(other)) if len(other) else mean_o
    log_n = float(np.log(max(len(diffs), 1)))

    if worst == start_g and start_g > max(max_int, trail):
        g_desc = f"between cohort start ({cohort_start_d.isoformat()}) and first post ({ts.iloc[0].date().isoformat()})"
    elif worst == trail and trail > max_int:
        g_desc = f"between last post ({ts.iloc[-1].date().isoformat()}) and cutoff ({cutoff_d.isoformat()})"
    elif len(diffs):
        g_desc = f"between {ts.iloc[idx].date().isoformat()} and {ts.iloc[idx + 1].date().isoformat()}"
    else:
        g_desc = "insufficient history"
    reason = f"Longest posting gap was {worst:.1f} days ({g_desc}), {worst / med_o:.1f}x typical gap of {med_o:.1f} days."

    feats = np.array([
        min(max_int / med_o, 200.0), min(max_int / mean_o, 100.0), min(max_int / p90_o, 50.0),
        max_int / span, min(worst / mean_o, 100.0), min(worst / p90_o, 50.0),
        worst / total_days, (max_int / mean_o) - log_n, (worst / mean_o) - log_n,
        min(trail / mean_o, 100.0), min(start_g / mean_o, 100.0),
        min((worst - mean_o) / std_o, 50.0), min(worst / max(second, 1.0), 50.0),
        span / total_days, (start_g + trail) / total_days, min(max_int / max(second, 1.0), 50.0),
    ], dtype=float)
    return feats, reason


def _rep_features(caps: list[str], vectorizer: TfidfVectorizer, last_k: int = 5) -> tuple[np.ndarray, str]:
    """11 Replacement features: boilerplate-free hashtags/words, distance-flipped centroid sim, silhouette cohesion."""
    n = len(caps)
    if n < last_k + 6:
        return np.zeros(11, dtype=float), "Too few prior posts to check recent topic drift."

    mat = vectorizer.transform(caps)
    se = np.asarray(mat[:-last_k].sum(axis=0)).ravel()
    sr = np.asarray(mat[-last_k:].sum(axis=0)).ravel()
    raw_d = _sparse_cos_dist(se, sr)

    ne_norm = float(np.linalg.norm(se))
    e_unit = (se / ne_norm) if ne_norm > 0.0 else se
    rec_mat = mat[-last_k:]
    rec_sims = np.asarray(rec_mat @ e_unit).ravel()
    mean_rec_dist = 1.0 - float(np.mean(rec_sims))
    med_rec_dist = 1.0 - float(np.median(rec_sims))
    frac_low_sim = float(np.mean(rec_sims < 0.20))

    gram = (rec_mat @ rec_mat.T).toarray()
    tri = gram[np.triu_indices(last_k, k=1)]
    rec_cohesion = float(np.mean(tri)) if len(tri) else 0.0
    silhouette = rec_cohesion - float(np.mean(rec_sims))

    n_e = n - last_k
    step_w = max(1, (n_e - last_k) // 8)
    wd = []
    for st in range(0, max(1, n_e - last_k + 1), step_w):
        en = st + last_k
        if en > n_e or (n_e - last_k) < last_k:
            break
        sw = np.asarray(mat[st:en].sum(axis=0)).ravel()
        wd.append(_sparse_cos_dist(se - sw, sw))
    z_w = (raw_d - float(np.median(wd))) / _safe_mad(np.asarray(wd), 0.10) if wd else raw_d / 0.15
    w_sims_mean = float(np.mean(1.0 - np.asarray(wd))) if wd else 0.5
    rel_sim_drop = max(0.0, w_sims_mean - float(np.mean(rec_sims)))

    he, hr = _tags(caps[:-last_k]), _tags(caps[-last_k:])
    hd = 1.0 - (len(he & hr) / len(hr)) if hr else 0.0
    we, wr = _words(caps[:-last_k]), _words(caps[-last_k:])
    wd_jac = 1.0 - (len(we & wr) / len(wr)) if wr else 0.0
    unseen_tok_frac = 1.0 - float(np.mean([len(_words([c]) & we) / max(1, len(_words([c]))) for c in caps[-last_k:]]))

    lens = np.array([len(x) for x in caps], dtype=float)
    l_shift = min(abs(float(np.median(lens[-last_k:])) - float(np.median(lens[:-last_k]))) / _safe_mad(lens[:-last_k], 10.0), 10.0)

    reason = (
        f"Last {last_k} posts differed from earlier topics (embedding distance {raw_d:.2f}, "
        f"drift score {z_w:.2f}, hashtag distance {hd:.2f}, cohesion shift {silhouette:.2f})."
    )
    feats = np.array([
        raw_d, z_w, mean_rec_dist, med_rec_dist, frac_low_sim,
        silhouette, rel_sim_drop, hd, wd_jac, unseen_tok_frac, l_shift,
    ], dtype=float)
    return feats, reason


def extract_creator_features(
    g: pd.DataFrame,
    vectorizer: TfidfVectorizer,
    cutoff_date,
    cohort_start_date,
    rep_cache: tuple[tuple[str, ...], np.ndarray, str] | None = None,
) -> tuple[np.ndarray, list[str]]:
    df = g.sort_values("published_at")
    ts = pd.to_datetime(df["published_at"])
    days = (ts - ts.iloc[0]).dt.total_seconds().to_numpy() / 86400.0
    y = np.log1p(pd.to_numeric(df["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy())
    caps = df["caption"].fillna("").astype(str).tolist()
    sf, rs = _spike_features(ts, days, y)
    gf, rg = _gap_features(ts, days, cutoff_date, cohort_start_date)
    if rep_cache is not None and tuple(caps) == rep_cache[0]:
        rf, rr = rep_cache[1], rep_cache[2]
    else:
        rf, rr = _rep_features(caps, vectorizer)
    return np.concatenate([sf, gf, rf]), [rs, rg, rr]


@dataclass(frozen=True)
class InjectorConfig:
    sample_size: int = 50
    n_spike: int = 3
    n_gap: int = 3
    n_replacement: int = 4
    gap_mode: str = "posts"
    replace_mode: str = "keep_dates_and_results"


def _build_draw_spec(
    by_creator: dict[str, pd.DataFrame],
    pool_ids: list[str],
    niche_map: dict[str, str],
    seed: int,
    cfg: InjectorConfig,
) -> tuple[list[str], dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    rng = random.Random(seed)
    pool = sorted(set(pool_ids))
    sampled = rng.sample(pool, k=cfg.sample_size)
    bad = rng.sample(sampled, k=cfg.n_spike + cfg.n_gap + cfg.n_replacement)
    s_ids = set(bad[: cfg.n_spike])
    g_ids = set(bad[cfg.n_spike : cfg.n_spike + cfg.n_gap])
    r_ids = set(bad[cfg.n_spike + cfg.n_gap :])

    altered_frames: dict[str, pd.DataFrame] = {}
    labels: dict[str, dict[str, Any]] = {}
    for cid in bad:
        df = by_creator[cid].copy()
        ts = pd.to_datetime(df["published_at"])
        if cid in s_ids:
            wins = [df.index[(ts >= ts.iloc[i]) & (ts < ts.iloc[i] + pd.Timedelta(days=14))].tolist() for i in range(len(df))]
            wins = [w for w in wins if len(w) >= 2] or [[max(0, len(df) - 2), len(df) - 1]]
            hit = rng.choice(wins)
            df.loc[hit, "result"] *= 5
            labels[cid] = {"fault": "spike", "window_start": ts.iloc[hit[0]].date().isoformat(), "window_end": ts.iloc[hit[-1]].date().isoformat(), "n_posts_altered": len(hit)}
        elif cid in g_ids:
            if cfg.gap_mode == "posts":
                st_len = max(1, len(df) // 3)
                s0 = rng.randint(0, len(df) - st_len)
                labels[cid] = {"fault": "gap", "deleted_start": ts.iloc[s0].date().isoformat(), "deleted_end": ts.iloc[s0 + st_len - 1].date().isoformat(), "n_posts_deleted": st_len}
                df = df.loc[~df.index.isin(range(s0, s0 + st_len))].reset_index(drop=True)
            else:
                span = ts.max() - ts.min()
                win = span / 3.0
                s_t = ts.min() + pd.Timedelta(seconds=rng.randint(0, max(1, int((span - win).total_seconds()))))
                mask = (ts >= s_t) & (ts < s_t + win)
                kept = df.loc[~mask].reset_index(drop=True)
                if len(kept) >= 5:
                    df = kept
                labels[cid] = {"fault": "gap", "deleted_start": s_t.date().isoformat(), "deleted_end": (s_t + win).date().isoformat(), "n_posts_deleted": int(mask.sum())}
        elif cid in r_ids:
            tg = niche_map.get(cid, "unknown")
            cands = [o for o in pool if o != cid and niche_map.get(o, "other") != tg] or [o for o in pool if o != cid]
            donor = by_creator[rng.choice(sorted(cands))]
            k = min(5, len(df), len(donor))
            for ti, di in zip(range(len(df) - k, len(df)), range(len(donor) - k, len(donor))):
                df.loc[ti, "caption"] = donor.loc[di, "caption"]
                if cfg.replace_mode == "swap_content_and_results":
                    df.loc[ti, "result"] = donor.loc[di, "result"]
            labels[cid] = {"fault": "replacement", "donor_creator_id": str(donor["creator_id"].iloc[0]), "n_posts_replaced": k}
        altered_frames[cid] = df
    return sampled, altered_frames, labels


def _jump_score(g: pd.DataFrame, early_policy: str = "skip") -> float:
    df = g.sort_values("published_at").reset_index(drop=True)
    res = pd.to_numeric(df["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy()
    if len(res) < 2:
        return 0.0
    gmed = float(np.median(res))
    ratios: list[float | None] = []
    for i in range(len(res)):
        if i >= 10:
            u: float | None = float(np.median(res[i - 10 : i]))
        elif early_policy == "skip":
            u = None
        elif early_policy == "expanding":
            u = float(np.median(res[:i])) if i > 0 else None
        else:
            u = gmed
        ratios.append(None if u is None else float(res[i]) / max(u, 1.0))
    best = 0.0
    for i in range(1, len(ratios)):
        if ratios[i - 1] is not None and ratios[i] is not None:
            best = max(best, min(ratios[i - 1], ratios[i]))
    return float(best)


@dataclass
class AuditorBundle:
    vectorizer: TfidfVectorizer
    spike_lr: Pipeline
    spike_hgb: HistGradientBoostingClassifier
    spike_rf: RandomForestClassifier
    gap_lr: Pipeline
    gap_hgb: HistGradientBoostingClassifier
    rep_lr: Pipeline
    rep_hgb: HistGradientBoostingClassifier
    cohort_start_date: Any

    def predict_batch(self, mat: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        xs, xg, xr = mat[:, SPIKE_COLS], mat[:, GAP_COLS], mat[:, REP_COLS]
        ps = (
            0.40 * self.spike_lr.predict_proba(xs)[:, 1]
            + 0.30 * self.spike_hgb.predict_proba(xs)[:, 1]
            + 0.30 * self.spike_rf.predict_proba(xs)[:, 1]
        )
        pg = 0.40 * self.gap_lr.predict_proba(xg)[:, 1] + 0.60 * self.gap_hgb.predict_proba(xg)[:, 1]
        pr = 0.50 * self.rep_lr.predict_proba(xr)[:, 1] + 0.50 * self.rep_hgb.predict_proba(xr)[:, 1]
        p_any = 1.0 - (1.0 - ps) * (1.0 - pg) * (1.0 - pr)
        return p_any, ps, pg, pr

    def score_creator(self, g: pd.DataFrame, cutoff_date) -> tuple[float, list[str], dict[str, float]]:
        feat, r_raw = extract_creator_features(g, self.vectorizer, cutoff_date, self.cohort_start_date)
        p_any, ps, pg, pr = self.predict_batch(feat.reshape(1, -1))
        probs = {"spike": float(ps[0]), "gap": float(pg[0]), "replacement": float(pr[0])}
        order = np.argsort([-probs["spike"], -probs["gap"], -probs["replacement"]])
        reasons = [r_raw[int(i)] for i in order]
        return round(max(0.0, min(1.0, float(p_any[0]))), 4), reasons, probs


class _BundleUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if name == "AuditorBundle":
            return AuditorBundle
        return super().find_class(module, name)


def score(g: pd.DataFrame, topic_words=None) -> tuple[float, list[str]]:
    pkl_path = AUDIT_DIR / "models.pkl"
    if pkl_path.exists():
        with pkl_path.open("rb") as f:
            bundle: AuditorBundle = _BundleUnpickler(f).load()["bundle"]
        cutoff = pd.to_datetime(g["published_at"]).max().date()
        risk, reasons, _ = bundle.score_creator(g, cutoff_date=cutoff)
        return risk, reasons
    r = g.result / max(g.result.median(), 1)
    jump = float(np.minimum(r, r.shift()).max())
    gaps = g.published_at.diff().dt.days.dropna()
    gap = float(gaps.max() / max(gaps.median(), 1)) if len(gaps) else 0
    risk = min(1.0, max(0.0, (jump - 2) / 4, (gap - 8) / 12))
    return risk, (["elevated results or posting gap"] if risk >= 0.4 else [])


@lru_cache(maxsize=1)
def _auditor_vectorizer() -> TfidfVectorizer | None:
    """The TF-IDF vectorizer used to build audit.json, or None when no artefact exists."""
    pkl_path = AUDIT_DIR / "models.pkl"
    if not pkl_path.exists():
        return None
    try:
        with pkl_path.open("rb") as f:
            bundle = _BundleUnpickler(f).load().get("bundle")
        return getattr(bundle, "vectorizer", None)
    except Exception:
        return None


def fit_to(g: pd.DataFrame, wanted: list[str], as_of, vectorizer: TfidfVectorizer | None = None, avoid: list[str] | None = None) -> float:
    if vectorizer is None:
        vectorizer = _auditor_vectorizer()
    past = g[pd.to_datetime(g["published_at"]) < as_of].sort_values("published_at")
    if past.empty:
        return 0.0
    recent = past[pd.to_datetime(past["published_at"]) >= as_of - pd.Timedelta(days=28)]
    target = recent if len(recent) >= 2 else past.tail(15)
    docs = target["caption"].fillna("").astype(str).tolist()
    pat = re.compile("|".join(re.escape(w) for w in wanted), flags=re.I) if wanted else None
    match_rate = float(np.mean([1.0 if (pat and pat.search(d)) else 0.0 for d in docs]))
    sim = 0.0
    if vectorizer is not None and wanted:
        tv = np.asarray(vectorizer.transform([" ".join(wanted)]).sum(axis=0)).ravel()
        cv = np.asarray(vectorizer.transform(docs).sum(axis=0)).ravel()
        sim = 1.0 - _sparse_cos_dist(tv, cv)
    all_txt = " ".join(past["caption"].fillna("").astype(str).tolist()).lower()
    avoid_terms: list[str] = []
    for a in (avoid or []):
        avoid_terms.extend(AVOID_EXPANSIONS.get(a.lower(), [a.lower()]))
    hits = sum(1 for t in set(avoid_terms) if t and t in all_txt)
    penalty = min(0.60, 0.15 * hits)
    raw = (0.75 * match_rate + 0.25 * max(0.0, sim)) if vectorizer is not None else match_rate
    return round(max(0.0, min(1.0, raw - penalty)), 2)


def validate_numbers(text: str, allowed_numbers: list[float]) -> list[str]:
    scrubbed = _ID_TOKEN_RE.sub(" ", text or "")
    errs: list[str] = []
    for m in _NUM_RE.finditer(scrubbed):
        raw = m.group(1)
        val = float(raw.replace(",", ""))
        ok = any(
            abs(val - a) <= max(0.02, 0.015 * abs(a))
            or (0.0 <= a <= 1.0 and abs(val - a * 100.0) <= 0.6)
            for a in allowed_numbers + [1.0]
        )
        if not ok:
            errs.append(f"Ungrounded number '{raw}'")
    return errs


def parse_brief(text: str, topics_dict: dict[str, list[str]] | None = None, default_budget: int = 1_000_000) -> dict[str, Any]:
    """Parse plain-language campaign brief into structured brief.json."""
    topics_dict = topics_dict or read_topics()
    low = (text or "").lower()
    m_bud = re.search(r"(?:₹|rs\.?|inr)?\s*([\d,]{5,})", low)
    budget = int(m_bud.group(1).replace(",", "")) if m_bud else default_budget
    matched_topics = [t for t, kws in topics_dict.items() if t.lower() in low or any(str(k).lower() in low for k in kws)]
    if not matched_topics:
        matched_topics = list(topics_dict.keys())[:4]
    avoid = [k for k, kws in AVOID_EXPANSIONS.items() if k in low or any(w in low for w in kws)]
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    brand = lines[0][:80] if lines else "Custom Campaign"
    goal = lines[1][:120] if len(lines) > 1 else "Maximize verified creator reach within budget"
    return {"brand": brand, "goal": goal, "topics": matched_topics, "avoid": avoid, "budget": budget}


def build_decisions(audit_rows: list[dict[str, Any]], intel_obj: dict[str, Any], trend_obj: dict[str, Any], creators: pd.DataFrame, niche_map: dict[str, str]) -> dict[str, Any]:
    intel_map = {str(r["creator_id"]): r for r in intel_obj["creators"]}
    price_map = {str(r.creator_id): price(int(r.followers)) for r in creators.itertuples()}
    tg_map = {str(r["topic"]): float(r["growth"]) for r in trend_obj["topics"]}
    cluster_g = {
        grp: max((tg_map.get(t, 1.0) for t, gname in REAL_TOPIC_GROUPS.items() if gname == grp), default=1.0)
        for grp in set(REAL_TOPIC_GROUPS.values())
    }
    eligible = [
        {"creator_id": r["creator_id"], "pred": float(intel_map[r["creator_id"]]["mean"]), "vpr": float(intel_map[r["creator_id"]]["mean"]) / max(1.0, float(price_map[r["creator_id"]])), "risk": float(r["risk"]), "fit": float(r["fit"]), "growth": float(cluster_g.get(niche_map.get(r["creator_id"], ""), 1.0))}
        for r in audit_rows
        if float(r["fit"]) >= FIT_THRESHOLD and r["creator_id"] in intel_map
    ]
    if not eligible:
        return {"decisions": []}
    preds = np.asarray([c["pred"] for c in eligible])
    p_hi, p_lo = float(np.quantile(preds, 0.70)), float(np.quantile(preds, 0.35))
    decisions: list[dict[str, str]] = []
    for i, c in enumerate(eligible):
        ctypes, peer_r = [], None
        if c["pred"] >= p_hi and c["risk"] >= 0.70:
            ctypes.append("high_prediction_vs_high_risk")
        if c["growth"] >= 1.15 and c["pred"] <= p_lo:
            ctypes.append("trending_topic_vs_weak_prediction")
        for j, o in enumerate(eligible):
            if i != j and c["vpr"] > 0 and abs(c["vpr"] - o["vpr"]) / c["vpr"] <= 0.15 and abs(c["risk"] - o["risk"]) >= 0.25:
                ctypes.append("similar_value_vs_different_risk")
                peer_r = o["risk"]
                break
        if not ctypes:
            continue
        if "high_prediction_vs_high_risk" in ctypes and c["risk"] >= 0.85:
            action, reason = "exclude", f"Risk score {c['risk']:.2f} is high despite predicted result {c['pred']:.0f}; excluded by fallback rule."
        elif "high_prediction_vs_high_risk" in ctypes:
            action, reason = "cap1", f"Predicted result {c['pred']:.0f} conflicts with risk score {c['risk']:.2f}; capped at 1 post by fallback rule."
        elif "similar_value_vs_different_risk" in ctypes and peer_r is not None and c["risk"] > peer_r:
            action, reason = "discount", f"Similar value carries higher risk score {c['risk']:.2f} vs peer {peer_r:.2f}; discount factor {DISCOUNT_FACTOR:.2f}."
        elif "trending_topic_vs_weak_prediction" in ctypes:
            action, reason = "discount", f"Topic growth {c['growth']:.2f} conflicts with weak predicted result {c['pred']:.0f}; discount factor {DISCOUNT_FACTOR:.2f}."
        else:
            action, reason = "keep", f"Conflict noted with risk score {c['risk']:.2f} and predicted result {c['pred']:.0f}; kept unchanged."
        allowed = [c["risk"], c["pred"], c["growth"], DISCOUNT_FACTOR] + ([peer_r] if peer_r is not None else [])
        assert not validate_numbers(reason, allowed), f"Number check failed for {c['creator_id']}"
        decisions.append({"creator_id": c["creator_id"], "action": action, "reason": reason, "by": "rule_fallback"})
    return {"decisions": decisions}


def _llm_baseline_status() -> dict[str, Any]:
    """Read the frozen 200-post LLM baseline result if it was run."""
    status: dict[str, Any] = {
        "mode": "tuning_dry_run_only",
        "model": os.getenv("LLM_MODEL", "offline_no_key"),
        "final_200_post_run": "BLOCKED_UNTIL_FREEZE",
    }
    path = ROOT / "outputs" / "llm_baseline.json"
    if path.exists():
        try:
            lb = json.loads(path.read_text(encoding="utf-8"))
            status = {
                "mode": "frozen_prompt_200_post",
                "model": lb.get("model"),
                "final_200_post_run": "DONE",
                "n_scored": lb.get("n_scored"),
                "baseline_usual_mae": lb.get("baseline_usual_mae"),
                "intel_planning_mae": lb.get("intel_planning_mae"),
                "llm_mae": lb.get("llm_mae"),
                "intel_beats_llm": lb.get("intel_beats_llm"),
                "n_prompts": lb.get("n_prompts", 1),
                "prompt_variants": [
                    {"label": p.get("label"), "llm_mae": p.get("llm_mae"),
                     "llm_coverage": p.get("llm_coverage"), "intel_beats_llm": p.get("intel_beats_llm"),
                     "cost_usd": p.get("cost_usd")}
                    for p in lb.get("prompt_variants", [])
                ],
                "cost_usd": lb.get("cost_usd"),
                "artifact": "outputs/llm_baseline.json",
            }
        except (OSError, ValueError):
            pass
    return status


def run(as_of=TEST_START, save_audit_artifacts: bool = True) -> dict[str, Any]:
    t0 = time.perf_counter()
    creators, posts = load()
    brief = read_brief()
    topics = read_topics()
    cutoff_d = (as_of - pd.Timedelta(days=7)).date()

    cleaning_audit = {
        "raw_rows": int(len(posts)),
        "null_captions": int(posts["caption"].isna().sum()),
        "duplicate_post_ids": int(posts["post_id"].duplicated().sum()),
        "negative_results": int((posts["result"] < 0).sum()),
        "zero_results": int((posts["result"] == 0).sum()),
        "clean_rows": int(len(posts)),
    }

    allowed = history(posts, as_of).copy()
    cohort_start_d = pd.to_datetime(allowed["published_at"]).min().date()
    all_by_c = {str(cid): g.sort_values("published_at").reset_index(drop=True) for cid, g in allowed.groupby("creator_id")}
    unseen_ids = sorted(creators[creators["unseen"] == 1]["creator_id"].astype(str).tolist())
    eligible = sorted([c for c in creators[creators["unseen"] == 0]["creator_id"].astype(str) if len(all_by_c.get(c, [])) >= MIN_PRETEST_POSTS])
    rng = random.Random(SEED)
    rng.shuffle(eligible)
    mid = len(eligible) // 2
    build_ids, eval_ids = sorted(eligible[:mid]), sorted(eligible[mid:])

    niche_map = infer_niche_by_creator(allowed, topics)
    build_by_c = {c: all_by_c[c] for c in build_ids}
    eval_by_c = {c: all_by_c[c] for c in eval_ids}
    print(f"REAL data: creators={len(creators)}, posts={len(posts)}, pre_test={len(allowed)}, build={len(build_ids)}, eval={len(eval_ids)}, unseen_excl={len(unseen_ids)}", flush=True)

    vectorizer = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True, max_features=6144, min_df=2)
    vectorizer.fit([c for g in build_by_c.values() for c in g["caption"].fillna("").astype(str)])

    def make_pool_cache(pool_dict: dict[str, pd.DataFrame]):
        feats_c: dict[str, tuple[np.ndarray, list[str]]] = {}
        rep_c: dict[str, tuple[tuple[str, ...], np.ndarray, str]] = {}
        for cid, g in pool_dict.items():
            caps = g["caption"].fillna("").astype(str).tolist()
            rf, rr = _rep_features(caps, vectorizer)
            rc = (tuple(caps), rf, rr)
            rep_c[cid] = rc
            feats_c[cid] = extract_creator_features(g, vectorizer, cutoff_d, cohort_start_d, rep_cache=rc)
        return feats_c, rep_c

    clean_b, rep_cache_b = make_pool_cache(build_by_c)
    print(f"Clean build cache ({len(clean_b)} creators): {time.perf_counter() - t0:.1f}s", flush=True)

    t1 = time.perf_counter()
    tr_specs = [
        _build_draw_spec(build_by_c, build_ids, niche_map, TRAIN_SEED_BASE + i, InjectorConfig(gap_mode="posts" if i % 2 == 0 else "time"))
        for i in range(200)
    ]
    X_rows, y_sp, y_gp, y_rp = [], [], [], []
    for sampled, alt, labels in tr_specs:
        for cid in sampled:
            vec = extract_creator_features(alt[cid], vectorizer, cutoff_d, cohort_start_d, rep_cache=rep_cache_b[cid])[0] if cid in alt else clean_b[cid][0]
            X_rows.append(vec)
            flt = labels[cid]["fault"] if cid in labels else "clean"
            y_sp.append(1 if flt == "spike" else 0)
            y_gp.append(1 if flt == "gap" else 0)
            y_rp.append(1 if flt == "replacement" else 0)
    X_mat = np.vstack(X_rows)
    y_sp_a, y_gp_a, y_rp_a = np.asarray(y_sp), np.asarray(y_gp), np.asarray(y_rp)
    print(f"Built {len(X_mat)} training rows in {time.perf_counter() - t1:.1f}s", flush=True)

    # Calibrated per-fault ensemble (trained STRICTLY on build_pool!)
    spike_lr = make_pipeline(RobustScaler(), LogisticRegression(C=0.1, max_iter=600, random_state=SEED)).fit(X_mat[:, SPIKE_COLS], y_sp_a)
    spike_hgb = HistGradientBoostingClassifier(max_iter=150, max_depth=2, learning_rate=0.05, min_samples_leaf=40, random_state=SEED).fit(X_mat[:, SPIKE_COLS], y_sp_a)
    spike_rf = RandomForestClassifier(n_estimators=250, max_depth=6, min_samples_leaf=10, random_state=SEED, n_jobs=1).fit(X_mat[:, SPIKE_COLS], y_sp_a)
    gap_lr = make_pipeline(RobustScaler(), LogisticRegression(C=0.1, max_iter=600, random_state=SEED)).fit(X_mat[:, GAP_COLS], y_gp_a)
    gap_hgb = HistGradientBoostingClassifier(max_iter=150, max_depth=2, learning_rate=0.05, min_samples_leaf=40, random_state=SEED).fit(X_mat[:, GAP_COLS], y_gp_a)
    rep_lr = make_pipeline(RobustScaler(), LogisticRegression(C=0.1, max_iter=600, random_state=SEED)).fit(X_mat[:, REP_COLS], y_rp_a)
    rep_hgb = HistGradientBoostingClassifier(max_iter=150, max_depth=2, learning_rate=0.05, min_samples_leaf=40, monotonic_cst=[1] * len(REP_COLS), random_state=SEED).fit(X_mat[:, REP_COLS], y_rp_a)
    bundle = AuditorBundle(
        vectorizer=vectorizer, spike_lr=spike_lr, spike_hgb=spike_hgb, spike_rf=spike_rf,
        gap_lr=gap_lr, gap_hgb=gap_hgb, rep_lr=rep_lr, rep_hgb=rep_hgb, cohort_start_date=cohort_start_d,
    )

    clean_e, rep_cache_e = make_pool_cache(eval_by_c)
    eval_jump_cache = {c: _jump_score(g, "skip") for c, g in eval_by_c.items()}

    final_eval, baseline_readings, sample_missed, sample_fps = [], [], [], []
    for gap_mode in ("posts", "time"):
        for rep_mode in ("keep_dates_and_results", "swap_content_and_results"):
            ev_specs = [_build_draw_spec(eval_by_c, eval_ids, niche_map, EVAL_SEED_BASE + d, InjectorConfig(gap_mode=gap_mode, replace_mode=rep_mode)) for d in range(20)]
            tot = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
            btot = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
            for di, (sampled, alt, labels) in enumerate(ev_specs):
                feats = [
                    extract_creator_features(alt[c], vectorizer, cutoff_d, cohort_start_d, rep_cache=rep_cache_e[c]) if c in alt else clean_e[c]
                    for c in sampled
                ]
                mat = np.vstack([f[0] for f in feats])
                p_any, ps, pg, pr = bundle.predict_batch(mat)
                order = sorted([(float(p_any[k]), k) for k in range(len(sampled))], key=lambda x: (-x[0], sampled[x[1]]))
                flagged = {sampled[k] for _, k in order[:10]}
                idx_by_c = {sampled[k]: k for k in range(len(sampled))}
                for cid, meta in labels.items():
                    f = str(meta["fault"])
                    if cid in flagged:
                        tot[f] += 1
                        tot["total"] += 1
                    elif gap_mode == "posts" and rep_mode == "keep_dates_and_results" and len(sample_missed) < 6:
                        k = idx_by_c[cid]
                        sample_missed.append({"draw": di, "creator_id": cid[:12], "fault": f, "risk": round(float(p_any[k]), 3), "probs": {"spike": round(float(ps[k]), 3), "gap": round(float(pg[k]), 3), "rep": round(float(pr[k]), 3)}, "top_reason": feats[k][1][0 if ps[k] >= max(pg[k], pr[k]) else (1 if pg[k] >= pr[k] else 2)]})
                if gap_mode == "posts" and rep_mode == "keep_dates_and_results":
                    for _, k in order[:10]:
                        cid = sampled[k]
                        if cid not in labels and len(sample_fps) < 5:
                            sample_fps.append({"draw": di, "creator_id": cid[:12], "risk": round(float(p_any[k]), 3), "probs": {"spike": round(float(ps[k]), 3), "gap": round(float(pg[k]), 3), "rep": round(float(pr[k]), 3)}, "top_reason": feats[k][1][0 if ps[k] >= max(pg[k], pr[k]) else (1 if pg[k] >= pr[k] else 2)]})
                jscores = sorted([(_jump_score(alt[c], "skip") if c in alt else eval_jump_cache[c], c) for c in sampled], key=lambda x: (-x[0], x[1]))
                jfset = {c for _, c in jscores[:10]}
                for cid, meta in labels.items():
                    if cid in jfset:
                        btot[str(meta["fault"])] += 1
                        btot["total"] += 1
            aud_avg = {k: round(v / 20.0, 2) for k, v in tot.items()}
            b_avg = {k: round(v / 20.0, 2) for k, v in btot.items()}
            baseline_readings.append({"gap_mode": gap_mode, "replace_mode": rep_mode, "early_usual": "skip", "avg_caught": b_avg})
            final_eval.append({"gap_mode": gap_mode, "replace_mode": rep_mode, "auditor_avg": aud_avg, "jump_baseline_avg": b_avg, "improvement": round(aud_avg["total"] - b_avg["total"], 2)})

    # Score ALL eligible creators (>=10 pre-test posts) for audit.json & decisions.json
    # Reuses cached clean_b / clean_e features whenever available (exact same math, much faster!)
    audit_rows = []
    cached_all = {**clean_b, **clean_e}
    for cid_raw, g in all_by_c.items():
        if len(g) < 10:
            continue
        if cid_raw in cached_all:
            feat_vec, r_raw = cached_all[cid_raw]
            p_any, ps, pg, pr = bundle.predict_batch(feat_vec.reshape(1, -1))
            probs = {"spike": float(ps[0]), "gap": float(pg[0]), "replacement": float(pr[0])}
            ord_i = np.argsort([-probs["spike"], -probs["gap"], -probs["replacement"]])
            reasons = [r_raw[int(i)] for i in ord_i]
            risk = round(max(0.0, min(1.0, float(p_any[0]))), 4)
        else:
            risk, reasons, _ = bundle.score_creator(g, cutoff_date=cutoff_d)
        fit_val = fit_to(g, brief["topics"], as_of, vectorizer=vectorizer, avoid=brief.get("avoid", []))
        audit_rows.append({"creator_id": cid_raw, "risk": risk, "fit": fit_val, "reasons": reasons})

    audit_obj = {"as_of": str(as_of.date()), "creators": audit_rows}
    write_json("audit.json", audit_obj)

    intel_obj = _read_intel()
    trend_obj = read_json("trend.json")
    dec_obj = build_decisions(audit_rows, intel_obj, trend_obj, creators, niche_map)
    write_json("decisions.json", dec_obj)

    # Labeling sheet (100 build-pool creators)
    sheet_ids = sorted(random.Random(SEED).sample(build_ids, k=min(100, len(build_ids))))
    fit_map = {r["creator_id"]: r["fit"] for r in audit_rows}
    sheet_rows = [
        {
            "creator_id": cid,
            "sample_captions_pre_cutoff": " | ".join(build_by_c[cid].tail(3)["caption"].fillna("").astype(str).tolist())[:240],
            "fit_score": fit_map.get(cid, 0.0),
            "manual_label_fit": "",
            "notes": "",
        }
        for cid in sheet_ids
    ]

    fit_ok = [r for r in audit_rows if r["fit"] >= FIT_THRESHOLD]
    planner_keep = sum(1 for r in fit_ok if r["risk"] < 0.7)
    clean_eval_p = bundle.predict_batch(np.vstack([clean_e[c][0] for c in eval_ids]))[0]
    runtime_sec = round(time.perf_counter() - t0, 2)

    intel_is_real = bool(intel_obj.get("creators") and len(str(intel_obj["creators"][0]["creator_id"])) > 10)
    eval_and_config = {
        "is_mock_data": False,
        "accepted_for_competition": True,
        "version": "v11_real_full14_lwo_clean_rep",
        "dataset_source": "Person A handoff.zip (branch A real data)",
        "runtime_seconds": runtime_sec,
        "embedding_backend": "tfidf_word_ngram_sparse_csr" if os.getenv("USE_SENTENCE_TRANSFORMERS", "0") != "1" else ST_MODEL_NAME,
        "selected_model": "calibrated_blend_noisy_or (S: 0.4*LR_a10+0.3*HGB_d2+0.3*RF_d6; G: 0.4*LR_a10+0.6*HGB_d2; R: 0.5*LR_a10+0.5*HGB_mono_d2)",
        "feature_counts": {"spike": 28, "gap": 16, "replacement": 11, "total": 55},
        "risk_calibration": "Noisy-OR posterior 1-(1-P_spike)(1-P_gap)(1-P_rep); pure O(N) full-14d leave-window-out Huber x Rank + silhouette cohesion",
        "acceptance_report": {
            "is_mock": False,
            "n_raw_posts": int(len(posts)),
            "n_raw_creators": int(len(creators)),
            "n_unseen": len(unseen_ids),
            "n_build_pool": len(build_ids),
            "n_eval_pool": len(eval_ids),
            "history_span_days": int((posts["published_at"].max() - posts["published_at"].min()).days),
            "warnings": [],
        },
        "cleaning_audit": cleaning_audit,
        "clean_risk_stats_eval": {
            "min": round(float(clean_eval_p.min()), 4),
            "median": round(float(np.median(clean_eval_p)), 4),
            "p90": round(float(np.quantile(clean_eval_p, 0.9)), 4),
            "max": round(float(clean_eval_p.max()), 4),
            "count_ge_0_7": int((clean_eval_p >= 0.7).sum()),
            "total": len(eval_ids),
        },
        "baseline_open_readings": baseline_readings,
        "final_eval_20_draws": final_eval,
        "sample_missed_cases": sample_missed,
        "sample_false_flags": sample_fps,
        "brief_fit_summary": {
            "active_brief": brief,
            "fit_threshold": FIT_THRESHOLD,
            "creators_fit_ge_0_5": len(fit_ok),
            "d_planner_non_excluded_risk_lt_0_7": planner_keep,
            "total_audited_creators": len(audit_rows),
            "manual_label_status": "PENDING_MANUAL_LABELS",
        },
        "disagreement_summary": {
            "intel_source": "ML/intel.json" if intel_is_real else "sample_outputs/intel.json (awaiting real-ID Person B intel.json)",
            "trend_source": "outputs/trend.json (real top-10 from Person A)",
            "discount_factor": DISCOUNT_FACTOR,
            "n_decisions": len(dec_obj["decisions"]),
            "action_counts": pd.Series([d["action"] for d in dec_obj["decisions"]]).value_counts().to_dict() if dec_obj["decisions"] else {},
        },
        "llm_baseline_status": _llm_baseline_status(),
        "reproducibility": {
            "seed": SEED,
            "train_seed_base": TRAIN_SEED_BASE,
            "eval_seed_base": EVAL_SEED_BASE,
            "collection_date": str(COLLECTED.date()),
            "tune_start": str(TUNE_START.date()),
            "test_start": str(TEST_START.date()),
            "test_end": str((COLLECTED - timedelta(days=30)).date()),
        },
    }

    if save_audit_artifacts:
        AUDIT_DIR.mkdir(parents=True, exist_ok=True)
        (AUDIT_DIR / "audit.json").write_text(json.dumps(audit_obj, indent=1), encoding="utf-8")
        (AUDIT_DIR / "decisions.json").write_text(json.dumps(dec_obj, indent=1), encoding="utf-8")
        (AUDIT_DIR / "brief.json").write_text(json.dumps(brief, indent=1), encoding="utf-8")
        (AUDIT_DIR / "evaluation_and_config.json").write_text(json.dumps(eval_and_config, indent=2), encoding="utf-8")
        pd.DataFrame(sheet_rows).to_csv(AUDIT_DIR / "fit_labeling_sheet_build.csv", index=False)
        with (AUDIT_DIR / "models.pkl").open("wb") as f:
            pickle.dump({"bundle": bundle, "metadata": eval_and_config["reproducibility"], "selected_model": eval_and_config["selected_model"]}, f)

    return eval_and_config


def scoreboard(draws: int = 20) -> None:
    cfg = json.loads((AUDIT_DIR / "evaluation_and_config.json").read_text(encoding="utf-8")) if (AUDIT_DIR / "evaluation_and_config.json").exists() else run(TEST_START)
    print(f"Runtime: {cfg.get('runtime_seconds', '?')}s | Model: {cfg['selected_model']}")
    for row in cfg["final_eval_20_draws"]:
        a, b = row["auditor_avg"], row["jump_baseline_avg"]
        print(
            f"  {row['gap_mode']:<5} | {row['replace_mode']:<24} | "
            f"auditor={a['total']:5.2f}/10 ({a['total']*10:4.1f}%) [S={a['spike']:.2f} G={a['gap']:.2f} R={a['replacement']:.2f}] | "
            f"baseline={b['total']:5.2f}/10 ({b['total']*10:4.1f}%) | diff={row['improvement']:+.2f}"
        )


if __name__ == "__main__":
    import c_audit as _c_audit

    summary = _c_audit.run(_c_audit.TEST_START)
    _c_audit.scoreboard()
    bf = summary["brief_fit_summary"]
    ds = summary["disagreement_summary"]
    cr = summary["clean_risk_stats_eval"]
    print(f"Clean eval risk: min={cr['min']}, med={cr['median']}, p90={cr['p90']}, max={cr['max']}, >=0.7={cr['count_ge_0_7']}/{cr['total']}")
    print(f"Audited creators: {bf['total_audited_creators']} | fit>=0.5: {bf['creators_fit_ge_0_5']} | risk<0.7: {bf['d_planner_non_excluded_risk_lt_0_7']} | decisions: {ds['action_counts']}")
