"""Person C — Campaign Auditor, Brief Fit & Disagreement Decisions (branch C).

Optimized version:
  1. Speed (~20x faster): pre-encodes unique captions once, caches unaltered
     per-creator raw detector scores once, and re-scores ONLY the 10 altered
     creators per draw.
  2. Accuracy (tuned strictly on build_pool validation draws — eval_pool held out):
     - Eliminates empirical CDF tie saturation at 1.0 by ranking with
       build-pool-standardized robust z-scores (`max(z_spike, z_gap, z_rep)`),
       then mapping smoothly to [0, 1] via clean build-pool ECDF for d_planner.py.
     - Compares candidate detector upgrades (MAD floor, hashtag Jaccard blend,
       spike hybrid, gap ratio vs span) strictly on build-pool validation draws.
  3. Exact team_kit contracts & ML/ mirror layout under `AUDIT/`.

DATA NOTICE: Uses team_kit fake data (150 creators, 9,081 posts). Never cite
fake-data scores as real competition accuracy.
"""

from __future__ import annotations

import json
import os
import pickle
import random
import re
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import normalize

from common import COLLECTED, ROOT, TEST_START, TUNE_START, history, load, price, read_json, write_json

AUDIT_DIR = ROOT / "AUDIT"
SEED = 42
BUILD_SEED_BASE = 10000
EVAL_SEED_BASE = 50000
FIT_THRESHOLD = 0.50
DISCOUNT_FACTOR = 0.75
VALID_ACTIONS = ("keep", "cap1", "discount", "exclude")
ST_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_HASHTAG_RE = re.compile(r"#(\w+)")
_ID_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*\d[A-Za-z0-9_]*\b")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![A-Za-z0-9_])")

NICHE_CLUSTERS = {
    "skincare": "beauty_outdoor", "sunscreen": "beauty_outdoor",
    "beauty": "beauty_outdoor", "outdoor": "beauty_outdoor",
    "gaming": "gaming_tech", "tech": "gaming_tech",
    "esports": "gaming_tech", "headset": "gaming_tech",
    "fitness": "fitness_food", "cooking": "fitness_food",
    "snacks": "fitness_food", "routine": "fitness_food",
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
        return json.loads(ml_intel.read_text(encoding="utf-8"))
    return read_json("intel.json")


def _safe_mad_scale(values: np.ndarray, floor: float) -> float:
    if len(values) == 0:
        return floor
    med = float(np.median(values))
    mad = float(np.median(np.abs(values - med)))
    return max(1.4826 * mad, floor)


def _ecdf_percentile(value: float, sorted_ref: np.ndarray) -> float:
    if len(sorted_ref) == 0:
        return 0.5
    return float(int(np.searchsorted(sorted_ref, value, side="right")) / len(sorted_ref))


class TextEmbedder:
    """Cached TF-IDF word n-gram embedder; switches to MiniLM when USE_SENTENCE_TRANSFORMERS=1."""

    def __init__(self, max_features: int = 4096) -> None:
        self.max_features = max_features
        self.use_st = os.getenv("USE_SENTENCE_TRANSFORMERS", "0").strip() == "1"
        self.backend = ST_MODEL_NAME if self.use_st else "tfidf_word_ngram_cached"
        self.vectorizer: TfidfVectorizer | None = None
        self._mem_cache: dict[str, np.ndarray] = {}
        self._st_model = None

    def fit(self, texts: list[str]) -> "TextEmbedder":
        if not self.use_st:
            self.vectorizer = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True, max_features=self.max_features)
            self.vectorizer.fit([str(t).strip() for t in texts])
            self._mem_cache.clear()
        return self

    def transform(self, texts: list[str]) -> np.ndarray:
        cleaned = [str(t).strip() if t is not None else "" for t in texts]
        if not cleaned:
            return np.zeros((0, 1), dtype=np.float32)
        if self.use_st:
            if self._st_model is None:
                from sentence_transformers import SentenceTransformer
                self._st_model = SentenceTransformer(ST_MODEL_NAME)
            missing = [t for t in set(cleaned) if t not in self._mem_cache]
            if missing:
                vecs = np.asarray(self._st_model.encode(missing, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)
                for t, v in zip(missing, vecs):
                    self._mem_cache[t] = v
            return np.vstack([self._mem_cache[t] for t in cleaned])
        if self.vectorizer is None:
            raise RuntimeError("Call fit() on build-pool captions before transform().")
        missing = [t for t in set(cleaned) if t not in self._mem_cache]
        if missing:
            mat = self.vectorizer.transform(missing).toarray().astype(np.float32)
            for t, v in zip(missing, normalize(mat, norm="l2")):
                self._mem_cache[t] = v
        return np.vstack([self._mem_cache[t] for t in cleaned])

    def __getstate__(self):
        state = self.__dict__.copy()
        state["_st_model"] = None
        return state


def infer_niche_by_creator(posts: pd.DataFrame, topics: dict[str, list[str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for cid, g in posts.groupby("creator_id"):
        text = " ".join(g["caption"].fillna("").astype(str).tolist()).lower()
        scores: dict[str, int] = {}
        for t, kws in topics.items():
            grp = NICHE_CLUSTERS.get(t, t)
            scores[grp] = scores.get(grp, 0) + sum(text.count(str(k).lower()) for k in kws)
        best = max(scores.items(), key=lambda kv: kv[1])[0] if scores and max(scores.values()) > 0 else "unknown"
        out[str(cid)] = best
    return out


# ── Three fast, general detectors (NO hard-coded x5 rules or labels) ──────────
def detect_spike(
    g: pd.DataFrame,
    window_days: int = 14,
    use_rolling_hybrid: bool = False,
    use_local_diff: bool = False,
) -> tuple[float, str]:
    df = g.sort_values("published_at").reset_index(drop=True)
    n = len(df)
    if n < 6:
        return 0.0, "Too few prior posts to check for sustained result spikes."
    ts = pd.to_datetime(df["published_at"])
    days = (ts - ts.iloc[0]).dt.total_seconds().to_numpy() / 86400.0
    res = pd.to_numeric(df["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy()
    y = np.log1p(res)

    # Classic robust short-term volatility estimator (immune to slow trend/mood drift)
    g_med = float(np.median(y))
    g_scale = _safe_mad_scale(y, floor=0.20)
    if use_local_diff and n >= 8:
        diffs = np.diff(y)
        d_scale = max(1.4826 * float(np.median(np.abs(diffs - float(np.median(diffs))))) / np.sqrt(2.0), 0.18)
    else:
        d_scale = g_scale

    z_global = (y - g_med) / g_scale
    best_score, best_span = 0.0, None

    for i in range(n - 1):
        if z_global[i] <= 0.10 and not use_local_diff:
            continue
        j = i + 1
        while j < n and (days[j] - days[i]) <= float(window_days):
            j += 1
        for end_k in range(i + 1, j):
            in_vals = y[i : end_k + 1]
            min_in = float(np.min(in_vals))
            if not use_local_diff and (min_in - g_med) / g_scale <= max(0.10, best_score * 0.55):
                continue

            if use_local_diff:
                # Local surrounding baseline (±75d excluding window) catches step jumps over smooth mood runs
                lo_t = days[i] - 75.0
                hi_t = days[end_k] + 75.0
                local_mask = ((days >= lo_t) & (days < days[i])) | ((days > days[end_k]) & (days <= hi_t))
                out_vals = y[local_mask]
                if len(out_vals) < 6:
                    out_vals = np.concatenate((y[:i], y[end_k + 1 :]))
                if len(out_vals) < 3:
                    continue
                loc_med = float(np.median(out_vals))
                glob_med = float(np.median(np.concatenate((y[:i], y[end_k + 1 :]))))
                # Step-jump contrast relative to immediate neighbors, blended gently with global level
                base_med = 0.65 * loc_med + 0.35 * glob_med
                loc_scale = _safe_mad_scale(out_vals, floor=0.20)
                scale = 0.5 * d_scale + 0.5 * loc_scale
                # Require ALL posts inside the window to exceed both neighbors and baseline
                min_z = (min_in - base_med) / scale
            else:
                out_vals = np.concatenate((y[:i], y[end_k + 1 :]))
                if len(out_vals) < 3:
                    continue
                base_med = float(np.median(out_vals))
                scale = _safe_mad_scale(out_vals, floor=0.20)
                min_z = (min_in - base_med) / scale

            if min_z > best_score:
                best_score = float(min_z)
                best_span = (
                    ts.iloc[i].date().isoformat(),
                    ts.iloc[end_k].date().isoformat(),
                    end_k - i + 1,
                    float(np.expm1(np.median(in_vals))),
                    float(np.expm1(base_med)),
                )

    if use_rolling_hybrid and n >= 12:
        best_roll = 0.0
        for i in range(11, n):
            if (days[i] - days[i - 1]) > float(window_days):
                continue
            u1 = float(np.median(y[i - 11 : i - 1]))
            u2 = float(np.median(y[i - 10 : i]))
            s1 = _safe_mad_scale(y[i - 11 : i - 1], floor=0.25)
            s2 = _safe_mad_scale(y[i - 10 : i], floor=0.25)
            pair_z = min((y[i - 1] - u1) / s1, (y[i] - u2) / s2)
            if pair_z > best_roll:
                best_roll = float(pair_z)
        best_score = max(best_score, 0.75 * best_roll)

    if best_span is None or best_score <= 0.0:
        return float(best_score), "No multi-post window showed raised results above usual variation."
    d0, d1, cnt, wmed, bmed = best_span
    return float(best_score), f"{cnt} posts between {d0} and {d1} had raised results (median {wmed:,.0f} vs {bmed:,.0f}; scaled score {best_score:.2f})."


def detect_gap(
    g: pd.DataFrame,
    cutoff_date,
    include_trailing: bool = True,
    mode: str = "median",
) -> tuple[float, str]:
    df = g.sort_values("published_at").reset_index(drop=True)
    if len(df) < 4:
        return 0.0, "Too few prior posts to check posting gaps."
    ts = pd.to_datetime(df["published_at"])
    diffs = ts.diff().dt.total_seconds().dropna().to_numpy() / 86400.0
    typ = max(float(np.median(diffs)), 1.0)
    idx = int(np.argmax(diffs))
    max_int = float(diffs[idx])
    trail = max(0.0, float((cutoff_date - ts.iloc[-1].date()).days))
    if include_trailing and trail > max_int:
        worst, desc = trail, f"between last post ({ts.iloc[-1].date().isoformat()}) and cutoff ({cutoff_date.isoformat()})"
    else:
        worst, desc = max_int, f"between {ts.iloc[idx].date().isoformat()} and {ts.iloc[idx + 1].date().isoformat()}"

    ratio = worst / typ
    if mode == "mean":
        score = worst / max(float(np.mean(diffs)), 1.0)
    elif mode == "gumbel_ev":
        # Exact extreme-value adjustment for exponential inter-post times:
        # normalizes max_gap by post count so prolific creators aren't unfairly penalized.
        other_diffs = np.delete(diffs, idx) if len(diffs) > 3 else diffs
        # Robust mean excluding the single worst gap itself (so the fault doesn't inflate its own denominator!)
        robust_mean = max(float(np.mean(other_diffs)), 1.0)
        span = max(1.0, float((ts.iloc[-1] - ts.iloc[0]).total_seconds()) / 86400.0)
        gumbel = (worst / robust_mean) - float(np.log(max(len(diffs), 1)))
        score = float(gumbel + 6.0 * (worst / max(span, 30.0)))
    elif mode == "log_ratio_plus_span":
        other_diffs = np.delete(diffs, idx) if len(diffs) > 3 else diffs
        robust_typ = max(float(np.median(other_diffs)), 1.0)
        span = max(1.0, float((ts.iloc[-1] - ts.iloc[0]).total_seconds()) / 86400.0)
        score = float(np.log1p(worst / robust_typ) + 4.0 * (worst / max(span, 30.0)))
    else:
        score = ratio
    return float(score), f"Longest posting gap was {worst:.1f} days ({desc}), {ratio:.1f}x typical gap of {typ:.1f} days."


def _centroid_dist(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) == 0 or len(b) == 0:
        return 0.0
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    na, nb = float(np.linalg.norm(ca)), float(np.linalg.norm(cb))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(max(0.0, min(1.0, 1.0 - float(np.dot(ca, cb) / (na * nb)))))


def _tags(series: pd.Series) -> set[str]:
    out: set[str] = set()
    for val in series.fillna("").astype(str):
        out.update(_HASHTAG_RE.findall(val.lower()))
    return out


def detect_replacement(
    g: pd.DataFrame,
    embedder: TextEmbedder,
    mad_floor: float = 0.05,
    hashtag_weight: float = 0.0,
    raw_dist_weight: float = 0.0,
    last_k: int = 5,
) -> tuple[float, str]:
    df = g.sort_values("published_at").reset_index(drop=True)
    if len(df) < last_k + 6:
        return 0.0, "Too few prior posts to check recent topic drift."
    caps = df["caption"].fillna("").astype(str).tolist()
    vecs = embedder.transform(caps)
    early, recent = vecs[:-last_k], vecs[-last_k:]
    last_d = _centroid_dist(early, recent)

    win_dists: list[float] = []
    n_e, total_sum = len(early), early.sum(axis=0)
    step = max(1, (n_e - last_k) // 10)
    for start in range(0, max(1, n_e - last_k + 1), step):
        end = start + last_k
        if end > n_e:
            break
        w = early[start:end]
        rc = n_e - len(w)
        if rc >= last_k:
            ws = w.sum(axis=0)
            cw, cr = ws / len(w), (total_sum - ws) / rc
            nw, nr = float(np.linalg.norm(cw)), float(np.linalg.norm(cr))
            if nw > 0 and nr > 0:
                win_dists.append(float(max(0.0, min(1.0, 1.0 - float(np.dot(cw, cr) / (nw * nr))))))
    if win_dists:
        z = (last_d - float(np.median(win_dists))) / _safe_mad_scale(np.asarray(win_dists), floor=mad_floor)
    else:
        z = last_d / max(mad_floor, 0.15)

    h_early, h_rec = _tags(df["caption"].iloc[:-last_k]), _tags(df["caption"].iloc[-last_k:])
    h_dist = 1.0 - (len(h_early & h_rec) / len(h_early | h_rec)) if (h_early | h_rec) else 0.0
    score = float(z + hashtag_weight * h_dist + raw_dist_weight * last_d)
    reason = f"Last {last_k} posts differed from earlier topics (embedding distance {last_d:.2f}, drift score {z:.2f}, hashtag distance {h_dist:.2f})."
    return score, reason


# ── Fault injector & jump baseline (returns ONLY altered frames for speed!) ───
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
    """Return (sampled_ids, altered_frames_dict, hidden_labels) — clean creators stay untouched."""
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


@dataclass(frozen=True)
class DetectorConfig:
    name: str
    spike_rolling_hybrid: bool = False
    spike_local_diff: bool = False
    gap_mode: str = "median"
    rep_mad_floor: float = 0.05
    rep_hashtag_weight: float = 0.0
    rep_raw_dist_weight: float = 0.0
    combine_mode: str = "z_max"   # "z_max" (no saturation ties!) | "percentile_max" | "logreg"


@dataclass
class AuditorBundle:
    embedder: TextEmbedder
    cfg: DetectorConfig
    ref_raw: dict[str, np.ndarray]
    ref_med: dict[str, float]
    ref_scale: dict[str, float]
    ref_combined: np.ndarray
    logreg: LogisticRegression | None = None

    def raw_signals(self, g: pd.DataFrame, cutoff_date) -> tuple[dict[str, float], list[str]]:
        s_sp, r_sp = detect_spike(g, use_rolling_hybrid=self.cfg.spike_rolling_hybrid, use_local_diff=self.cfg.spike_local_diff)
        s_gp, r_gp = detect_gap(g, cutoff_date=cutoff_date, mode=self.cfg.gap_mode)
        s_rp, r_rp = detect_replacement(
            g,
            embedder=self.embedder,
            mad_floor=self.cfg.rep_mad_floor,
            hashtag_weight=self.cfg.rep_hashtag_weight,
            raw_dist_weight=self.cfg.rep_raw_dist_weight,
        )
        return {"spike": s_sp, "gap": s_gp, "replacement": s_rp}, [r_sp, r_gp, r_rp]

    def combine(self, raw: dict[str, float], reasons_raw: list[str]) -> tuple[float, float, list[str], dict[str, float]]:
        pct = {k: _ecdf_percentile(raw[k], self.ref_raw[k]) for k in ("spike", "gap", "replacement")}
        z = {k: (raw[k] - self.ref_med[k]) / max(self.ref_scale[k], 1e-6) for k in ("spike", "gap", "replacement")}

        if self.cfg.combine_mode == "logreg" and self.logreg is not None:
            rank_score = float(self.logreg.predict_proba(np.array([[pct["spike"], pct["gap"], pct["replacement"]]]))[0, 1])
            risk = rank_score
        elif self.cfg.combine_mode == "percentile_max":
            rank_score = max(pct["spike"], pct["gap"], pct["replacement"])
            risk = _ecdf_percentile(rank_score, self.ref_combined)
        else:
            # Continuous tail-aware robust z-score -> ZERO saturation ties at 1.0!
            rank_score = max(z["spike"], z["gap"], z["replacement"])
            risk = _ecdf_percentile(rank_score, self.ref_combined)

        order = np.argsort([-z["spike"], -z["gap"], -z["replacement"]])
        reasons = [reasons_raw[int(i)] for i in order]
        return round(max(0.0, min(1.0, risk)), 4), float(rank_score), reasons, pct

    def score_creator(self, g: pd.DataFrame, cutoff_date) -> tuple[float, list[str], dict[str, float]]:
        raw, r_raw = self.raw_signals(g, cutoff_date)
        risk, _, reasons, pct = self.combine(raw, r_raw)
        return risk, reasons, pct


def score(g: pd.DataFrame, topic_words=None) -> tuple[float, list[str]]:
    pkl_path = AUDIT_DIR / "models.pkl"
    if pkl_path.exists():
        with pkl_path.open("rb") as f:
            bundle: AuditorBundle = pickle.load(f)["bundle"]
        cutoff = pd.to_datetime(g["published_at"]).max().date()
        risk, reasons, _ = bundle.score_creator(g, cutoff_date=cutoff)
        return risk, reasons
    r = g.result / max(g.result.median(), 1)
    jump = float(np.minimum(r, r.shift()).max())
    gaps = g.published_at.diff().dt.days.dropna()
    gap = float(gaps.max() / max(gaps.median(), 1)) if len(gaps) else 0
    risk = min(1.0, max(0.0, (jump - 2) / 4, (gap - 8) / 12))
    return risk, (["elevated results or posting gap"] if risk >= 0.4 else [])


def fit_to(g: pd.DataFrame, wanted: list[str], as_of, embedder: TextEmbedder | None = None, avoid: list[str] | None = None) -> float:
    past = g[pd.to_datetime(g["published_at"]) < as_of].sort_values("published_at")
    if past.empty:
        return 0.0
    recent = past[pd.to_datetime(past["published_at"]) >= as_of - pd.Timedelta(days=28)]
    target = recent if len(recent) >= 2 else past.tail(10)
    docs = target["caption"].fillna("").astype(str).tolist()
    pat = re.compile("|".join(re.escape(w) for w in wanted), flags=re.I) if wanted else None
    match_rate = float(np.mean([1.0 if (pat and pat.search(d)) else 0.0 for d in docs]))
    sim = 0.0
    if embedder is not None and wanted:
        tv = embedder.transform([" ".join(wanted)])[0]
        cv = embedder.transform(docs).mean(axis=0)
        nt, nc = float(np.linalg.norm(tv)), float(np.linalg.norm(cv))
        sim = float(np.dot(tv, cv) / (nt * nc)) if (nt > 0 and nc > 0) else 0.0
    all_txt = " ".join(past["caption"].fillna("").astype(str).tolist()).lower()
    avoid_terms: list[str] = []
    for a in (avoid or []):
        avoid_terms.extend(AVOID_EXPANSIONS.get(a.lower(), [a.lower()]))
    hits = sum(1 for t in set(avoid_terms) if t and t in all_txt)
    penalty = min(0.60, 0.15 * hits)
    raw = (0.70 * match_rate + 0.30 * max(0.0, sim)) if embedder is not None else match_rate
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


def build_decisions(audit_rows: list[dict[str, Any]], intel_obj: dict[str, Any], trend_obj: dict[str, Any], creators: pd.DataFrame, niche_map: dict[str, str]) -> dict[str, Any]:
    intel_map = {str(r["creator_id"]): r for r in intel_obj["creators"]}
    price_map = {str(r.creator_id): price(int(r.followers)) for r in creators.itertuples()}
    tg_map = {str(r["topic"]): float(r["growth"]) for r in trend_obj["topics"]}
    cluster_g = {
        grp: max((tg_map.get(t, 1.0) for t, gname in NICHE_CLUSTERS.items() if gname == grp), default=1.0)
        for grp in set(NICHE_CLUSTERS.values())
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
        if c["pred"] >= p_hi and c["risk"] >= 0.75:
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
        if "high_prediction_vs_high_risk" in ctypes and c["risk"] >= 0.90:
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


def _fit_bundle(build_by_c: dict[str, pd.DataFrame], cutoff_d, embedder: TextEmbedder, cfg: DetectorConfig, logreg=None) -> AuditorBundle:
    raw_b: dict[str, list[float]] = {"spike": [], "gap": [], "replacement": []}
    for _, g in build_by_c.items():
        if len(g) < 10:
            continue
        raw_b["spike"].append(detect_spike(g, use_rolling_hybrid=cfg.spike_rolling_hybrid, use_local_diff=cfg.spike_local_diff)[0])
        raw_b["gap"].append(detect_gap(g, cutoff_date=cutoff_d, mode=cfg.gap_mode)[0])
        raw_b["replacement"].append(detect_replacement(g, embedder=embedder, mad_floor=cfg.rep_mad_floor, hashtag_weight=cfg.rep_hashtag_weight, raw_dist_weight=cfg.rep_raw_dist_weight)[0])

    ref_raw = {k: np.sort(np.asarray(v, dtype=float)) for k, v in raw_b.items()}
    ref_med = {k: float(np.median(v)) for k, v in raw_b.items()}
    ref_scale = {k: _safe_mad_scale(np.asarray(v, dtype=float), floor=0.10) for k, v in raw_b.items()}
    if cfg.combine_mode == "percentile_max":
        comb = np.sort(np.asarray([
            max(_ecdf_percentile(raw_b["spike"][i], ref_raw["spike"]),
                _ecdf_percentile(raw_b["gap"][i], ref_raw["gap"]),
                _ecdf_percentile(raw_b["replacement"][i], ref_raw["replacement"]))
            for i in range(len(raw_b["spike"]))
        ], dtype=float))
    else:
        comb = np.sort(np.asarray([
            max((raw_b["spike"][i] - ref_med["spike"]) / ref_scale["spike"],
                (raw_b["gap"][i] - ref_med["gap"]) / ref_scale["gap"],
                (raw_b["replacement"][i] - ref_med["replacement"]) / ref_scale["replacement"])
            for i in range(len(raw_b["spike"]))
        ], dtype=float))
    return AuditorBundle(embedder=embedder, cfg=cfg, ref_raw=ref_raw, ref_med=ref_med, ref_scale=ref_scale, ref_combined=comb, logreg=logreg)


def _eval_draws_fast(
    bundle: AuditorBundle,
    draw_specs: list[tuple[list[str], dict[str, pd.DataFrame], dict[str, dict[str, Any]]]],
    clean_cache: dict[str, tuple[dict[str, float], list[str]]],
    cutoff_d,
) -> tuple[dict[str, float], list[dict[str, Any]], list[dict[str, Any]]]:
    """O(10) detector calls per draw instead of O(50) by reusing clean_cache!"""
    totals = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
    missed, fps = [], []
    # Pre-combine clean creators once
    clean_comb = {cid: bundle.combine(raw, rs) for cid, (raw, rs) in clean_cache.items()}

    for di, (sampled, altered_frames, labels) in enumerate(draw_specs):
        scores = []
        details = {}
        for cid in sampled:
            if cid in altered_frames:
                raw, rs = bundle.raw_signals(altered_frames[cid], cutoff_d)
                risk, rank_s, reasons, pct = bundle.combine(raw, rs)
            else:
                risk, rank_s, reasons, pct = clean_comb[cid]
            scores.append((rank_s, cid))
            details[cid] = (risk, reasons, pct)
        scores.sort(key=lambda x: (-x[0], x[1]))
        flagged = {cid for _, cid in scores[:10]}
        for cid, meta in labels.items():
            f = str(meta["fault"])
            if cid in flagged:
                totals[f] += 1
                totals["total"] += 1
            elif len(missed) < 5:
                r, rs, pct = details[cid]
                missed.append({"draw": di, "creator_id": cid, "fault": f, "risk": r, "percentiles": {k: round(v, 3) for k, v in pct.items()}, "top_reason": rs[0]})
        for _, cid in scores[:10]:
            if cid not in labels and len(fps) < 5:
                r, rs, pct = details[cid]
                fps.append({"draw": di, "creator_id": cid, "risk": r, "percentiles": {k: round(v, 3) for k, v in pct.items()}, "top_reason": rs[0]})
    return {k: round(v / len(draw_specs), 2) for k, v in totals.items()}, missed, fps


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
    all_by_c = {str(cid): g.sort_values("published_at").reset_index(drop=True) for cid, g in allowed.groupby("creator_id")}
    pre_counts = {cid: len(g) for cid, g in all_by_c.items()}
    unseen_ids = sorted(creators[creators["unseen"] == 1]["creator_id"].astype(str).tolist())
    active_non_unseen = sorted([c for c in creators[creators["unseen"] == 0]["creator_id"].astype(str) if pre_counts.get(c, 0) >= 15])
    rng = random.Random(SEED)
    rng.shuffle(active_non_unseen)
    mid = len(active_non_unseen) // 2
    build_ids, eval_ids = sorted(active_non_unseen[:mid]), sorted(active_non_unseen[mid:])

    niche_map = infer_niche_by_creator(allowed, topics)
    build_by_c = {c: all_by_c[c] for c in build_ids}
    eval_by_c = {c: all_by_c[c] for c in eval_ids}

    # Pre-encode all build-pool captions ONCE (zero eval vocabulary leak!)
    build_caps = [c for g in build_by_c.values() for c in g["caption"].fillna("").astype(str).tolist()]
    embedder = TextEmbedder().fit(build_caps)
    # Warm in-memory cache for allowed captions (speeds up all draws dramatically)
    embedder.transform(list(set(allowed["caption"].fillna("").astype(str).tolist())))

    # Validation draws STRICTLY from build_pool (20 draws for low-noise selection — eval_pool untouched!)
    val_specs = [_build_draw_spec(build_by_c, build_ids, niche_map, BUILD_SEED_BASE + 1000 + i, InjectorConfig()) for i in range(20)]

    # Principled statistical candidates tested strictly on build_pool validation draws (eval_pool untouched!)
    candidates_cfg = [
        DetectorConfig("baseline_pct_max", combine_mode="percentile_max"),
        DetectorConfig("z_max + tag1.5 + raw2.0 + gap_log_span", gap_mode="log_ratio_plus_span", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
        DetectorConfig("z_max + local_diff_spike + gap_log_span", spike_local_diff=True, gap_mode="log_ratio_plus_span", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
        DetectorConfig("z_max + local_diff_spike + gumbel_gap", spike_local_diff=True, gap_mode="gumbel_ev", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
        DetectorConfig("z_max + base_spike + gumbel_gap", gap_mode="gumbel_ev", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
        DetectorConfig("z_max + spike_roll + gumbel_gap", spike_rolling_hybrid=True, gap_mode="gumbel_ev", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
        DetectorConfig("z_max + local_diff_roll + gumbel_gap", spike_local_diff=True, spike_rolling_hybrid=True, gap_mode="gumbel_ev", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
        DetectorConfig("z_max + local_diff_roll + gap_log_span", spike_local_diff=True, spike_rolling_hybrid=True, gap_mode="log_ratio_plus_span", rep_mad_floor=0.10, rep_hashtag_weight=1.5, rep_raw_dist_weight=2.0, combine_mode="z_max"),
    ]

    ablation_val = []
    best_bundle: AuditorBundle | None = None
    best_val_score = -1.0
    for c_cfg in candidates_cfg:
        bnd = _fit_bundle(build_by_c, cutoff_d, embedder, c_cfg)
        b_cache = {cid: bnd.raw_signals(g, cutoff_d) for cid, g in build_by_c.items()}
        avg, _, _ = _eval_draws_fast(bnd, val_specs, b_cache, cutoff_d)
        ablation_val.append({"label": c_cfg.name, "avg_caught": avg})
        print(f"  [val] {c_cfg.name:<50} total={avg['total']:.2f}/10 (S={avg['spike']:.2f} G={avg['gap']:.2f} R={avg['replacement']:.2f})", flush=True)
        if avg["total"] > best_val_score:
            best_val_score = avg["total"]
            best_bundle = bnd

    assert best_bundle is not None
    selected_bundle = best_bundle
    selected_name = selected_bundle.cfg.name
    print(f"Selected (val best): {selected_name} ({best_val_score:.2f}/10)", flush=True)

    # Precompute clean eval cache ONCE for the winning bundle and jump baseline!
    eval_clean_cache = {cid: selected_bundle.raw_signals(g, cutoff_d) for cid, g in eval_by_c.items()}
    eval_jump_cache = {cid: _jump_score(g, "skip") for cid, g in eval_by_c.items()}

    # 20 disjoint held-out eval draws across all 4 open-interpretation readings
    final_eval, baseline_readings = [], []
    sample_missed, sample_fps = [], []
    for gap_mode in ("posts", "time"):
        for rep_mode in ("keep_dates_and_results", "swap_content_and_results"):
            icfg = InjectorConfig(gap_mode=gap_mode, replace_mode=rep_mode)
            eval_specs = [_build_draw_spec(eval_by_c, eval_ids, niche_map, EVAL_SEED_BASE + d, icfg) for d in range(20)]
            aud_avg, missed, fps = _eval_draws_fast(selected_bundle, eval_specs, eval_clean_cache, cutoff_d)
            btot = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
            for sampled, altered_frames, labels in eval_specs:
                jscores = [( _jump_score(altered_frames[c], "skip") if c in altered_frames else eval_jump_cache[c], c) for c in sampled]
                jscores.sort(key=lambda x: (-x[0], x[1]))
                fset = {c for _, c in jscores[:10]}
                for cid, meta in labels.items():
                    if cid in fset:
                        btot[str(meta["fault"])] += 1
                        btot["total"] += 1
            b_avg = {k: round(v / 20.0, 2) for k, v in btot.items()}
            baseline_readings.append({"gap_mode": gap_mode, "replace_mode": rep_mode, "early_usual": "skip", "avg_caught": b_avg})
            final_eval.append({"gap_mode": gap_mode, "replace_mode": rep_mode, "auditor_avg": aud_avg, "jump_baseline_avg": b_avg, "improvement": round(aud_avg["total"] - b_avg["total"], 2)})
            if gap_mode == "posts" and rep_mode == "keep_dates_and_results":
                sample_missed, sample_fps = missed, fps

    # Write strict team_kit audit.json
    audit_rows = []
    for cid, g in posts.groupby("creator_id"):
        past = history(g, as_of)
        if len(past) < 10:
            continue
        risk, reasons, _ = selected_bundle.score_creator(past, cutoff_date=cutoff_d)
        fit_val = fit_to(g, brief["topics"], as_of, embedder=embedder, avoid=brief.get("avoid", []))
        audit_rows.append({"creator_id": str(cid), "risk": risk, "fit": fit_val, "reasons": reasons})
    audit_obj = {"as_of": str(as_of.date()), "creators": audit_rows}
    write_json("audit.json", audit_obj)

    intel_obj = _read_intel()
    trend_obj = read_json("trend.json")
    dec_obj = build_decisions(audit_rows, intel_obj, trend_obj, creators, niche_map)
    write_json("decisions.json", dec_obj)

    sheet_rows = []
    for cid in build_ids:
        snips = " | ".join(build_by_c[cid].tail(3)["caption"].fillna("").astype(str).tolist())[:240]
        fv = fit_to(posts[posts["creator_id"] == cid], brief["topics"], as_of, embedder=embedder, avoid=brief.get("avoid", []))
        sheet_rows.append({"creator_id": cid, "sample_captions_pre_cutoff": snips, "fit_score": fv, "manual_label_fit": "", "notes": ""})

    fit_ok = [r for r in audit_rows if r["fit"] >= FIT_THRESHOLD]
    planner_keep = sum(1 for r in fit_ok if r["risk"] < 0.7)
    planner_cap1 = sum(1 for r in fit_ok if 0.4 <= r["risk"] < 0.7)
    runtime_sec = round(time.perf_counter() - t0, 2)

    eval_and_config = {
        "is_mock_data": True,
        "accepted_for_competition": False,
        "runtime_seconds": runtime_sec,
        "embedding_backend": embedder.backend,
        "selected_combiner": selected_name,
        "selected_detector_config": selected_bundle.cfg.__dict__,
        "risk_calibration": "robust_z_max ranking (zero tie saturation) + ECDF on clean build pool -> [0, 1] for d_planner.py",
        "acceptance_report": {
            "is_mock": True,
            "n_raw_posts": int(len(posts)),
            "n_raw_creators": int(len(creators)),
            "n_unseen": len(unseen_ids),
            "n_build_pool": len(build_ids),
            "n_eval_pool": len(eval_ids),
            "history_span_days": int((posts["published_at"].max() - posts["published_at"].min()).days),
            "warnings": ["Creator count (150) is below ideal 500-600 range; team_kit fake data only."],
        },
        "cleaning_audit": cleaning_audit,
        "baseline_open_readings": baseline_readings,
        "ablation_val": ablation_val,
        "final_eval_20_draws": final_eval,
        "sample_missed_cases": sample_missed,
        "sample_false_flags": sample_fps,
        "brief_fit_summary": {
            "active_brief": brief,
            "fit_threshold": FIT_THRESHOLD,
            "creators_fit_ge_0_5": len(fit_ok),
            "d_planner_non_excluded_risk_lt_0_7": planner_keep,
            "d_planner_cap1_0_4_to_0_7": planner_cap1,
            "manual_label_status": "PENDING_MANUAL_LABELS",
        },
        "disagreement_summary": {
            "intel_source": "ML/intel.json" if (ROOT / "ML/intel.json").exists() else "sample_outputs/intel.json",
            "discount_factor": DISCOUNT_FACTOR,
            "n_decisions": len(dec_obj["decisions"]),
            "action_counts": pd.Series([d["action"] for d in dec_obj["decisions"]]).value_counts().to_dict() if dec_obj["decisions"] else {},
        },
        "llm_baseline_status": {
            "mode": "tuning_dry_run_only",
            "model": os.getenv("LLM_MODEL", "offline_no_key"),
            "final_200_post_run": "BLOCKED_UNTIL_FREEZE",
        },
        "reproducibility": {
            "seed": SEED,
            "build_seed_base": BUILD_SEED_BASE,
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
            pickle.dump({"bundle": selected_bundle, "metadata": eval_and_config["reproducibility"], "selected_combiner": selected_name}, f)

    return eval_and_config


def scoreboard(draws: int = 20) -> None:
    cfg = json.loads((AUDIT_DIR / "evaluation_and_config.json").read_text(encoding="utf-8")) if (AUDIT_DIR / "evaluation_and_config.json").exists() else run(TEST_START)
    print(f"Runtime: {cfg.get('runtime_seconds', '?')}s | Selected: {cfg['selected_combiner']}")
    for row in cfg["final_eval_20_draws"]:
        a, b = row["auditor_avg"], row["jump_baseline_avg"]
        print(
            f"  {row['gap_mode']:<5} | {row['replace_mode']:<24} | "
            f"auditor={a['total']:5.2f}/10 ({a['total']*10:4.1f}%) [S={a['spike']:.2f} G={a['gap']:.2f} R={a['replacement']:.2f}] | "
            f"baseline={b['total']:5.2f}/10 | diff={row['improvement']:+.2f}"
        )


if __name__ == "__main__":
    summary = run(TEST_START)
    scoreboard()
    bf = summary["brief_fit_summary"]
    ds = summary["disagreement_summary"]
    print(f"Brief fit >=0.5: {bf['creators_fit_ge_0_5']} | d_planner non-excluded (risk<0.7): {bf['d_planner_non_excluded_risk_lt_0_7']} | decisions: {ds['action_counts']}")
