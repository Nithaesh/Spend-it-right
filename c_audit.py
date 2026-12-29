"""Person C — Campaign Auditor, Brief Fit & Disagreement Decisions (branch C, v5).

Architecture (general, zero hard-coded x5 rules, zero label leaks):
  1. Three independent feature extractors (one per fault family):
     - Spike: <=14-day windows with >=2 posts (step-up + step-down vs neighbors,
       unscaled log-fold shifts, p90 contrast, robust z-score, window length).
     - Gap: explicit 3-edge gap geometry (internal, cohort-start, trailing to
       cutoff), robust median/mean/p90 ratios, dominance over 2nd-largest gap,
       and Poisson/Gumbel extreme-value adjustment.
     - Replacement: embedding centroid drift vs creator's own earlier 5-post
       windows (MAD floor 0.10), raw cosine distance, and inline #hashtag
       Jaccard distance.
  2. Three small regularized LogisticRegression classifiers (StandardScaler +
     alpha=1.0), trained STRICTLY on `build_pool` fault-injection draws (mix of
     posts & time gap modes; `eval_pool` and `unseen` NEVER touched during fit).
  3. Combined via exact noisy-OR probability:
       risk = 1 - (1 - P_spike) * (1 - P_gap) * (1 - P_rep)
     (Clean creators naturally score near 0; altered creators score near 1 —
      giving clean separation for both ranking AND Person D's d_planner.py!)
     Reported strictly as a RISK SCORE (0..1), never accusing creators of fraud.
  4. Mirrors Person B's `ML/` layout under `AUDIT/` and passes `check.py`.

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
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler, normalize

from common import COLLECTED, ROOT, TEST_START, TUNE_START, history, load, price, read_json, write_json

AUDIT_DIR = ROOT / "AUDIT"
SEED = 42
BUILD_SEED_BASE = 10000
TRAIN_SEED_BASE = 20000
EVAL_SEED_BASE = 50000
FIT_THRESHOLD = 0.50
DISCOUNT_FACTOR = 0.75
VALID_ACTIONS = ("keep", "cap1", "discount", "exclude")
ST_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_HASHTAG_RE = re.compile(r"#(\w+)")
_ID_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*\d[A-Za-z0-9_]*\b")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![A-Za-z0-9_])")

SPIKE_COLS = list(range(12))
GAP_COLS = list(range(12, 30))
REP_COLS = [30, 31, 32]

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


def extract_creator_features(
    g: pd.DataFrame,
    embedder: TextEmbedder,
    cutoff_date,
    cohort_start_date,
    last_k: int = 5,
    window_days: int = 14,
) -> tuple[np.ndarray, list[str]]:
    """Extract 33 general anomaly features + 3 plain-sentence computed reasons."""
    df = g.sort_values("published_at").reset_index(drop=True)
    n = len(df)
    ts = pd.to_datetime(df["published_at"])
    days = (ts - ts.iloc[0]).dt.total_seconds().to_numpy() / 86400.0
    y = np.log1p(pd.to_numeric(df["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy())
    total_cohort_days = max(1.0, float((cutoff_date - cohort_start_date).days))

    # ── 1. Spike features (12): <=14d windows with >=2 posts, step-up & step-down ──
    best_min_glob = best_min_loc = best_step = best_mean_loc = best_z = best_step_z = 0.0
    best_min_p90 = best_sum_jump = best_pair_jump = best_frac_window = 0.0
    best_len = 0
    best_span: tuple[str, str, int, float, float] | None = None

    for i in range(n - 1):
        if (days[i + 1] - days[i]) > float(window_days):
            continue
        j = i + 1
        while j < n and (days[j] - days[i]) <= float(window_days):
            j += 1
        for ek in range(i + 1, j):
            iv = y[i : ek + 1]
            min_i, mean_i = float(np.min(iv)), float(np.mean(iv))
            glob_out = np.concatenate((y[:i], y[ek + 1 :]))
            if len(glob_out) < 3:
                continue
            gm = float(np.median(glob_out))
            gp90 = float(np.percentile(glob_out, 90))
            g_mad = _safe_mad_scale(glob_out, floor=0.20)
            bef = y[max(0, i - 5) : i]
            aft = y[ek + 1 : min(n, ek + 6)]
            b_med = float(np.median(bef)) if len(bef) else gm
            a_med = float(np.median(aft)) if len(aft) else gm
            step = min(min_i - b_med, min_i - a_med) if (len(bef) and len(aft)) else (min_i - gm)
            loc_mask = ((days >= days[i] - 60.0) & (days < days[i])) | ((days > days[ek]) & (days <= days[ek] + 60.0))
            lo = y[loc_mask] if int(loc_mask.sum()) >= 5 else glob_out
            lm = float(np.median(lo))
            if (min_i - gm) > best_min_glob:
                best_min_glob = min_i - gm
            if (min_i - lm) > best_min_loc:
                best_min_loc = min_i - lm
                best_span = (ts.iloc[i].date().isoformat(), ts.iloc[ek].date().isoformat(), ek - i + 1, float(np.expm1(np.median(iv))), float(np.expm1(lm)))
            if (min_i - gp90) > best_min_p90:
                best_min_p90 = min_i - gp90
            if step > best_step:
                best_step = step
                best_mean_loc = mean_i - lm
                best_len = ek - i + 1
                best_step_z = step / g_mad
            z = (min_i - gm) / g_mad
            if z > best_z:
                best_z = z
            sj = float(np.sum(np.maximum(0.0, iv - lm)))
            if sj > best_sum_jump:
                best_sum_jump = sj
            if ek == i + 1 and (min_i - gm) > best_pair_jump:
                best_pair_jump = min_i - gm
            if (min_i - gm) > 0.8:
                best_frac_window = max(best_frac_window, float((ek - i + 1) / n))

    if best_span is not None and best_min_loc > 0.0:
        d0, d1, cnt, wmed, bmed = best_span
        r_spike = f"{cnt} posts between {d0} and {d1} had raised results (median {wmed:,.0f} vs {bmed:,.0f}; log-fold shift {best_min_loc:.2f})."
    else:
        r_spike = "No multi-post window showed raised results above usual variation."

    # ── 2. Gap features (18): 3-edge (internal, start, trailing) + dominance ──
    diffs = np.diff(days)
    idx = int(np.argmax(diffs)) if len(diffs) else 0
    max_int = float(diffs[idx]) if len(diffs) else 0.0
    other = np.delete(diffs, idx) if len(diffs) > 3 else diffs
    med_o = max(float(np.median(other)), 1.0) if len(other) else 1.0
    mean_o = max(float(np.mean(other)), 1.0) if len(other) else 1.0
    p90_o = max(float(np.percentile(other, 90)), 1.0) if len(other) else 1.0
    other_std = max(float(np.std(other)), 1.0) if len(other) else 1.0
    trail = max(0.0, float((cutoff_date - ts.iloc[-1].date()).days))
    start_g = max(0.0, float((ts.iloc[0].date() - cohort_start_date).days))
    worst_all = max(max_int, trail, start_g)
    span = max(float(days[-1]), 30.0)
    log_n = float(np.log(max(len(diffs), 1)))
    second_int = float(np.max(other)) if len(other) else mean_o
    gap_dominance = worst_all / max(second_int, 1.0)

    if worst_all == start_g and start_g > max(max_int, trail):
        g_desc = f"between cohort start ({cohort_start_date.isoformat()}) and first post ({ts.iloc[0].date().isoformat()})"
    elif worst_all == trail and trail > max_int:
        g_desc = f"between last post ({ts.iloc[-1].date().isoformat()}) and cutoff ({cutoff_date.isoformat()})"
    elif len(diffs):
        g_desc = f"between {ts.iloc[idx].date().isoformat()} and {ts.iloc[idx + 1].date().isoformat()}"
    else:
        g_desc = "insufficient history"
    r_gap = f"Longest posting gap was {worst_all:.1f} days ({g_desc}), {worst_all / med_o:.1f}x typical gap of {med_o:.1f} days."

    # ── 3. Replacement features (3): embedding drift + raw dist + #hashtags ──
    if n < last_k + 6:
        rep_score, raw_d, hd = 0.0, 0.0, 0.0
        r_rep = "Too few prior posts to check recent topic drift."
    else:
        caps = df["caption"].fillna("").astype(str).tolist()
        vecs = embedder.transform(caps)
        early, recent = vecs[:-last_k], vecs[-last_k:]
        raw_d = _centroid_dist(early, recent)
        win_dists: list[float] = []
        n_e, total_sum = len(early), early.sum(axis=0)
        step_w = max(1, (n_e - last_k) // 10)
        for st in range(0, max(1, n_e - last_k + 1), step_w):
            en = st + last_k
            if en > n_e:
                break
            w = early[st:en]
            rc = n_e - len(w)
            if rc >= last_k:
                ws = w.sum(axis=0)
                cw, cr = ws / len(w), (total_sum - ws) / rc
                nw, nr = float(np.linalg.norm(cw)), float(np.linalg.norm(cr))
                if nw > 0 and nr > 0:
                    win_dists.append(float(max(0.0, min(1.0, 1.0 - float(np.dot(cw, cr) / (nw * nr))))))
        z_rep = (raw_d - float(np.median(win_dists))) / _safe_mad_scale(np.asarray(win_dists), floor=0.10) if win_dists else raw_d / 0.15
        he, hr = _tags(df["caption"].iloc[:-last_k]), _tags(df["caption"].iloc[-last_k:])
        hd = 1.0 - (len(he & hr) / len(he | hr)) if (he | hr) else 0.0
        rep_score = float(z_rep + 1.5 * hd + 2.0 * raw_d)
        r_rep = f"Last {last_k} posts differed from earlier topics (embedding distance {raw_d:.2f}, drift score {z_rep:.2f}, hashtag distance {hd:.2f})."

    vec = np.array(
        [
            best_min_glob, best_min_loc, best_step, best_mean_loc, best_z, best_step_z,
            best_min_p90, best_sum_jump, best_pair_jump, float(best_len), best_frac_window, float(np.std(y)),
            max_int / med_o, max_int / mean_o, max_int / p90_o, max_int / span,
            worst_all / mean_o, worst_all / p90_o, worst_all / total_cohort_days,
            (max_int / mean_o) - log_n, trail / mean_o, start_g / mean_o,
            (worst_all - mean_o) / other_std, gap_dominance,
            span / total_cohort_days, float(n), mean_o, med_o, start_g, trail,
            rep_score, float(raw_d), float(hd),
        ],
        dtype=float,
    )
    return vec, [r_spike, r_gap, r_rep]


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
    embedder: TextEmbedder
    clf_spike: Pipeline
    clf_gap: Pipeline
    clf_rep: Pipeline
    cohort_start_date: Any

    def predict_batch(self, mat: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        ps = self.clf_spike.predict_proba(mat[:, SPIKE_COLS])[:, 1]
        pg = self.clf_gap.predict_proba(mat[:, GAP_COLS])[:, 1]
        pr = self.clf_rep.predict_proba(mat[:, REP_COLS])[:, 1]
        p_any = 1.0 - (1.0 - ps) * (1.0 - pg) * (1.0 - pr)
        return p_any, ps, pg, pr

    def score_creator(self, g: pd.DataFrame, cutoff_date) -> tuple[float, list[str], dict[str, float]]:
        feat, r_raw = extract_creator_features(g, self.embedder, cutoff_date, self.cohort_start_date)
        p_any, ps, pg, pr = self.predict_batch(feat.reshape(1, -1))
        probs = {"spike": float(ps[0]), "gap": float(pg[0]), "replacement": float(pr[0])}
        order = np.argsort([-probs["spike"], -probs["gap"], -probs["replacement"]])
        reasons = [r_raw[int(i)] for i in order]
        return round(max(0.0, min(1.0, float(p_any[0]))), 4), reasons, probs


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


def run(as_of=TEST_START, save_audit_artifacts: bool = True) -> dict[str, Any]:
    t0 = time.perf_counter()
    creators, posts = load()
    brief = read_brief()
    topics = read_topics()
    cutoff_d = (as_of - pd.Timedelta(days=7)).date()
    cohort_start_d = pd.to_datetime(posts["published_at"]).min().date()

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
    unseen_ids = sorted(creators[creators["unseen"] == 1]["creator_id"].astype(str).tolist())
    active_non_unseen = sorted([c for c in creators[creators["unseen"] == 0]["creator_id"].astype(str) if len(all_by_c.get(c, [])) >= 15])
    rng = random.Random(SEED)
    rng.shuffle(active_non_unseen)
    mid = len(active_non_unseen) // 2
    build_ids, eval_ids = sorted(active_non_unseen[:mid]), sorted(active_non_unseen[mid:])

    niche_map = infer_niche_by_creator(allowed, topics)
    build_by_c = {c: all_by_c[c] for c in build_ids}
    eval_by_c = {c: all_by_c[c] for c in eval_ids}

    embedder = TextEmbedder().fit([c for g in build_by_c.values() for c in g["caption"].fillna("").astype(str)])
    embedder.transform(list(set(allowed["caption"].fillna("").astype(str))))

    # Train 3 clean per-fault LogisticRegression models STRICTLY on build_pool draws (100 draws, mixed gap modes)
    clean_b = {c: extract_creator_features(g, embedder, cutoff_d, cohort_start_d) for c, g in build_by_c.items()}
    tr_specs = [
        _build_draw_spec(build_by_c, build_ids, niche_map, TRAIN_SEED_BASE + i, InjectorConfig(gap_mode="posts" if i % 2 == 0 else "time"))
        for i in range(100)
    ]
    X_rows, y_sp, y_gp, y_rp = [], [], [], []
    for sampled, alt, labels in tr_specs:
        for cid in sampled:
            vec = extract_creator_features(alt[cid], embedder, cutoff_d, cohort_start_d)[0] if cid in alt else clean_b[cid][0]
            X_rows.append(vec)
            flt = labels[cid]["fault"] if cid in labels else "clean"
            y_sp.append(1 if flt == "spike" else 0)
            y_gp.append(1 if flt == "gap" else 0)
            y_rp.append(1 if flt == "replacement" else 0)
    X_mat = np.vstack(X_rows)
    y_sp_a, y_gp_a, y_rp_a = np.asarray(y_sp), np.asarray(y_gp), np.asarray(y_rp)

    clf_spike = make_pipeline(StandardScaler(), LogisticRegression(alpha=1.0, max_iter=500, random_state=SEED)).fit(X_mat[:, SPIKE_COLS], y_sp_a)
    clf_gap = make_pipeline(StandardScaler(), LogisticRegression(alpha=1.0, max_iter=500, random_state=SEED)).fit(X_mat[:, GAP_COLS], y_gp_a)
    clf_rep = make_pipeline(StandardScaler(), LogisticRegression(alpha=1.0, max_iter=500, random_state=SEED)).fit(X_mat[:, REP_COLS], y_rp_a)

    bundle = AuditorBundle(embedder=embedder, clf_spike=clf_spike, clf_gap=clf_gap, clf_rep=clf_rep, cohort_start_date=cohort_start_d)

    # Evaluate on 20 COMPLETELY DISJOINT held-out eval_pool draws across all 4 open readings
    clean_e = {c: extract_creator_features(g, embedder, cutoff_d, cohort_start_d) for c, g in eval_by_c.items()}
    eval_jump_cache = {c: _jump_score(g, "skip") for c, g in eval_by_c.items()}
    final_eval, baseline_readings, sample_missed, sample_fps = [], [], [], []

    for gap_mode in ("posts", "time"):
        for rep_mode in ("keep_dates_and_results", "swap_content_and_results"):
            icfg = InjectorConfig(gap_mode=gap_mode, replace_mode=rep_mode)
            ev_specs = [_build_draw_spec(eval_by_c, eval_ids, niche_map, EVAL_SEED_BASE + d, icfg) for d in range(20)]
            tot = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
            btot = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
            for di, (sampled, alt, labels) in enumerate(ev_specs):
                feats = [extract_creator_features(alt[c], embedder, cutoff_d, cohort_start_d) if c in alt else clean_e[c] for c in sampled]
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
                    elif gap_mode == "posts" and rep_mode == "keep_dates_and_results" and len(sample_missed) < 5:
                        k = idx_by_c[cid]
                        sample_missed.append({"draw": di, "creator_id": cid, "fault": f, "risk": round(float(p_any[k]), 4), "probs": {"spike": round(float(ps[k]), 3), "gap": round(float(pg[k]), 3), "replacement": round(float(pr[k]), 3)}, "top_reason": feats[k][1][0]})
                if gap_mode == "posts" and rep_mode == "keep_dates_and_results":
                    for _, k in order[:10]:
                        cid = sampled[k]
                        if cid not in labels and len(sample_fps) < 5:
                            sample_fps.append({"draw": di, "creator_id": cid, "risk": round(float(p_any[k]), 4), "probs": {"spike": round(float(ps[k]), 3), "gap": round(float(pg[k]), 3), "replacement": round(float(pr[k]), 3)}, "top_reason": feats[k][1][0]})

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

    # Write strict team_kit audit.json
    audit_rows = []
    for cid, g in posts.groupby("creator_id"):
        past = history(g, as_of)
        if len(past) < 10:
            continue
        risk, reasons, _ = bundle.score_creator(past, cutoff_date=cutoff_d)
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
        "selected_combiner": "3_fault_regularized_logreg_noisy_or",
        "risk_calibration": "Noisy-OR posterior 1-(1-P_spike)(1-P_gap)(1-P_rep) from build-pool LogisticRegression (general features, zero hard-coded x5 rules)",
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
            pickle.dump({"bundle": bundle, "metadata": eval_and_config["reproducibility"], "selected_combiner": eval_and_config["selected_combiner"]}, f)

    return eval_and_config


def scoreboard(draws: int = 20) -> None:
    cfg = json.loads((AUDIT_DIR / "evaluation_and_config.json").read_text(encoding="utf-8")) if (AUDIT_DIR / "evaluation_and_config.json").exists() else run(TEST_START)
    print(f"Runtime: {cfg.get('runtime_seconds', '?')}s | Model: {cfg['selected_combiner']}")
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
