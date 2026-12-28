"""Person C — Campaign Auditor, Brief Fit & Disagreement Decisions (branch C).

Drop-in replacement for the team_kit placeholder `c_audit.py`, structured to
mirror Person B's `ML/` deliverables under `AUDIT/`:
  - AUDIT/audit.json                  (exact team_kit contract)
  - AUDIT/decisions.json              (exact team_kit contract; action enum: keep/cap1/discount/exclude)
  - AUDIT/brief.json                  (exact team_kit contract)
  - AUDIT/evaluation_and_config.json  (mirrors ML/evaluation_and_config.json)
  - AUDIT/models.pkl                  (pickled Auditor bundle + ECDF calibrator)
  - AUDIT/fit_labeling_sheet_build.csv
  - AUDIT/person_c_campaign_auditor_kaggle.ipynb
  - AUDIT/NOTES_C.md

Also writes `outputs/audit.json` and `outputs/decisions.json` so `run_all.py`,
`d_planner.py`, and `check.py` work out of the box.

DATA NOTICE: Uses team_kit fake data (150 creators, 9,081 posts). Never cite
fake-data scores as real competition accuracy.
"""

from __future__ import annotations

import json
import os
import pickle
import random
import re
from dataclasses import asdict, dataclass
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
    """Prefer Person B's real ML/intel.json when available, else outputs/ or sample_outputs/."""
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
            return np.asarray(self._st_model.encode(cleaned, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)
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


# ── Three independent detectors (NO hard-coded x5 rules or labels) ────────────
def detect_spike(g: pd.DataFrame, window_days: int = 14) -> tuple[float, str]:
    df = g.sort_values("published_at").reset_index(drop=True)
    if len(df) < 6:
        return 0.0, "Too few prior posts to check for sustained result spikes."
    ts = pd.to_datetime(df["published_at"])
    days = (ts - ts.iloc[0]).dt.total_seconds().to_numpy() / 86400.0
    y = np.log1p(pd.to_numeric(df["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy())
    best_score, best_span = 0.0, None
    n = len(df)
    for i in range(n - 1):
        j = i + 1
        while j < n and (days[j] - days[i]) <= float(window_days):
            j += 1
        for end_k in range(i + 1, j):
            in_vals = y[i : end_k + 1]
            out_vals = np.concatenate((y[:i], y[end_k + 1 :]))
            if len(out_vals) < 3:
                continue
            med = float(np.median(out_vals))
            scale = _safe_mad_scale(out_vals, floor=0.20)
            min_z = float(np.min((in_vals - med) / scale))
            if min_z > best_score:
                best_score = min_z
                best_span = (ts.iloc[i].date().isoformat(), ts.iloc[end_k].date().isoformat(), end_k - i + 1, float(np.expm1(np.median(in_vals))), float(np.expm1(med)))
    if best_span is None or best_score <= 0.0:
        return 0.0, "No multi-post window showed raised results above usual variation."
    d0, d1, cnt, wmed, bmed = best_span
    return float(best_score), f"{cnt} posts between {d0} and {d1} had raised results (median {wmed:,.0f} vs {bmed:,.0f}; scaled score {best_score:.2f})."


def detect_gap(g: pd.DataFrame, cutoff_date, include_trailing: bool = True, use_history_span: bool = False) -> tuple[float, str]:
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
    if use_history_span:
        span_days = max(1.0, float((ts.iloc[-1] - ts.iloc[0]).total_seconds()) / 86400.0)
        ratio = max(ratio, ratio + 0.5 * max(0.0, (300.0 - span_days) / 50.0))
    return float(ratio), f"Longest posting gap was {worst:.1f} days ({desc}), {ratio:.1f}x typical gap of {typ:.1f} days."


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


def detect_replacement(g: pd.DataFrame, embedder: TextEmbedder, extra_weights: dict[str, float] | None = None, last_k: int = 5) -> tuple[float, str]:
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
        z = (last_d - float(np.median(win_dists))) / _safe_mad_scale(np.asarray(win_dists), floor=0.05)
    else:
        z = last_d / 0.15

    h_early, h_rec = _tags(df["caption"].iloc[:-last_k]), _tags(df["caption"].iloc[-last_k:])
    h_dist = 1.0 - (len(h_early & h_rec) / len(h_early | h_rec)) if (h_early | h_rec) else 0.0
    score = float(z)
    if extra_weights:
        y = np.log1p(pd.to_numeric(df["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy())
        res_jump = abs(float(np.median(y[-last_k:])) - float(np.median(y[:-last_k]))) / _safe_mad_scale(y[:-last_k], floor=0.20)
        lens = df["caption"].fillna("").astype(str).str.len().to_numpy(dtype=float)
        len_shift = abs(float(np.median(lens[-last_k:])) - float(np.median(lens[:-last_k]))) / _safe_mad_scale(lens[:-last_k], floor=10.0)
        gaps = pd.to_datetime(df["published_at"]).diff().dt.total_seconds().dropna().to_numpy() / 86400.0
        rhy_shift = abs(float(np.median(gaps[-last_k:])) - float(np.median(gaps[:-last_k]))) / _safe_mad_scale(gaps[:-last_k], floor=1.0) if len(gaps) > last_k + 2 else 0.0
        extras = {"result_jump": res_jump, "hashtag_jaccard_dist": h_dist, "length_shift": len_shift, "rhythm_shift": rhy_shift}
        for k, w in extra_weights.items():
            score += float(w) * float(extras.get(k, 0.0))

    reason = f"Last {last_k} posts differed from earlier topics (embedding distance {last_d:.2f}, drift score {z:.2f}, hashtag distance {h_dist:.2f})."
    return float(score), reason


# ── Fault injector & jump baseline (PS Appendix p. 14) ────────────────────────
@dataclass(frozen=True)
class InjectorConfig:
    sample_size: int = 50
    n_spike: int = 3
    n_gap: int = 3
    n_replacement: int = 4
    gap_mode: str = "posts"
    replace_mode: str = "keep_dates_and_results"


def _build_draw(posts: pd.DataFrame, pool_ids: list[str], niche_map: dict[str, str], seed: int, cfg: InjectorConfig):
    rng = random.Random(seed)
    pool = sorted(set(pool_ids))
    sampled = rng.sample(pool, k=cfg.sample_size)
    by_c = {str(cid): g.sort_values("published_at").reset_index(drop=True).copy() for cid, g in posts[posts["creator_id"].isin(pool)].groupby("creator_id")}
    bad = rng.sample(sampled, k=cfg.n_spike + cfg.n_gap + cfg.n_replacement)
    s_ids, g_ids, r_ids = set(bad[: cfg.n_spike]), set(bad[cfg.n_spike : cfg.n_spike + cfg.n_gap]), set(bad[cfg.n_spike + cfg.n_gap :])
    frames, labels = [], {}
    for cid in sampled:
        df = by_c[cid].copy()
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
            donor = by_c[rng.choice(sorted(cands))]
            k = min(5, len(df), len(donor))
            for ti, di in zip(range(len(df) - k, len(df)), range(len(donor) - k, len(donor))):
                df.loc[ti, "caption"] = donor.loc[di, "caption"]
                if cfg.replace_mode == "swap_content_and_results":
                    df.loc[ti, "result"] = donor.loc[di, "result"]
            labels[cid] = {"fault": "replacement", "donor_creator_id": str(donor["creator_id"].iloc[0]), "n_posts_replaced": k}
        frames.append(df)
    out = pd.concat(frames, ignore_index=True).sample(frac=1.0, random_state=seed).reset_index(drop=True)
    return out, labels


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


# ── Calibrated AuditorModel (ECDF keeps ranking identical AND fits d_planner!) ─
@dataclass
class AuditorBundle:
    embedder: TextEmbedder
    ref_raw: dict[str, np.ndarray]
    ref_combined: np.ndarray            # ECDF of clean build-pool max(p1, p2, p3) -> Uniform(0,1)!
    combine_mode: str = "percentile_max"
    logreg: LogisticRegression | None = None
    extra_rep_weights: dict[str, float] | None = None
    use_history_span: bool = False

    def score_creator(self, g: pd.DataFrame, cutoff_date) -> tuple[float, list[str], dict[str, float]]:
        s_sp, r_sp = detect_spike(g)
        s_gp, r_gp = detect_gap(g, cutoff_date=cutoff_date, use_history_span=self.use_history_span)
        s_rp, r_rp = detect_replacement(g, embedder=self.embedder, extra_weights=self.extra_rep_weights)
        pct = {
            "spike": _ecdf_percentile(s_sp, self.ref_raw["spike"]),
            "gap": _ecdf_percentile(s_gp, self.ref_raw["gap"]),
            "replacement": _ecdf_percentile(s_rp, self.ref_raw["replacement"]),
        }
        if self.combine_mode == "logreg" and self.logreg is not None:
            risk = float(self.logreg.predict_proba(np.array([[pct["spike"], pct["gap"], pct["replacement"]]]))[0, 1])
        else:
            raw_comb = max(pct["spike"], pct["gap"], pct["replacement"])
            # Monotonic ECDF calibration on clean build creators:
            # preserves exact ranking AND puts clean median risk near 0.50 (compatible with d_planner.py!)
            risk = _ecdf_percentile(raw_comb, self.ref_combined)
        paired = sorted([(pct["spike"], r_sp), (pct["gap"], r_gp), (pct["replacement"], r_rp)], key=lambda x: -x[0])
        reasons = [msg for _, msg in paired]
        return round(max(0.0, min(1.0, risk)), 4), reasons, pct


def score(g: pd.DataFrame, topic_words=None) -> tuple[float, list[str]]:
    """team_kit-compatible standalone score() entrypoint (uses saved AUDIT/models.pkl if present)."""
    pkl_path = AUDIT_DIR / "models.pkl"
    if pkl_path.exists():
        with pkl_path.open("rb") as f:
            bundle: AuditorBundle = pickle.load(f)["bundle"]
        cutoff = (pd.to_datetime(g["published_at"]).max().date())
        risk, reasons, _ = bundle.score_creator(g, cutoff_date=cutoff)
        return risk, reasons
    # Minimal fallback if models.pkl has not been built yet
    r = g.result / max(g.result.median(), 1)
    jump = float(np.minimum(r, r.shift()).max())
    gaps = g.published_at.diff().dt.days.dropna()
    gap = float(gaps.max() / max(gaps.median(), 1)) if len(gaps) else 0
    risk = min(1.0, max(0.0, (jump - 2) / 4, (gap - 8) / 12))
    return risk, (["elevated results or posting gap"] if risk >= 0.4 else [])


def fit_to(g: pd.DataFrame, wanted: list[str], as_of, embedder: TextEmbedder | None = None, avoid: list[str] | None = None) -> float:
    """One deterministic fit rule (0..1), compatible with d_planner.py's fit >= 0.50 filter."""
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


def _fit_bundle(build_posts: pd.DataFrame, cutoff_date, embedder: TextEmbedder, extra_rep_weights=None, use_history_span=False, combine_mode="percentile_max", logreg=None) -> AuditorBundle:
    raw_b: dict[str, list[float]] = {"spike": [], "gap": [], "replacement": []}
    for _, g in build_posts.groupby("creator_id"):
        if len(g) < 10:
            continue
        raw_b["spike"].append(detect_spike(g)[0])
        raw_b["gap"].append(detect_gap(g, cutoff_date=cutoff_date, use_history_span=use_history_span)[0])
        raw_b["replacement"].append(detect_replacement(g, embedder=embedder, extra_weights=extra_rep_weights)[0])
    ref_raw = {k: np.sort(np.asarray(v, dtype=float)) for k, v in raw_b.items()}
    comb = np.sort(np.asarray([
        max(_ecdf_percentile(raw_b["spike"][i], ref_raw["spike"]),
            _ecdf_percentile(raw_b["gap"][i], ref_raw["gap"]),
            _ecdf_percentile(raw_b["replacement"][i], ref_raw["replacement"]))
        for i in range(len(raw_b["spike"]))
    ], dtype=float))
    return AuditorBundle(embedder=embedder, ref_raw=ref_raw, ref_combined=comb, combine_mode=combine_mode, logreg=logreg, extra_rep_weights=extra_rep_weights, use_history_span=use_history_span)


def _eval_draws(bundle: AuditorBundle, draws, cutoff_date) -> tuple[dict[str, float], list[dict[str, Any]], list[dict[str, Any]]]:
    totals = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
    missed, fps = [], []
    for di, (df_d, labels) in enumerate(draws):
        scores = []
        details = {}
        for cid, g in df_d.groupby("creator_id"):
            if len(g) < 10:
                continue
            r, reasons, pct = bundle.score_creator(g, cutoff_date=cutoff_date)
            scores.append((r, str(cid)))
            details[str(cid)] = (r, reasons, pct)
        scores.sort(key=lambda x: (-x[0], x[1]))
        flagged = {cid for _, cid in scores[:10]}
        for cid, meta in labels.items():
            f = str(meta["fault"])
            if cid in flagged:
                totals[f] += 1
                totals["total"] += 1
            elif len(missed) < 5 and cid in details:
                r, rs, pct = details[cid]
                missed.append({"draw": di, "creator_id": cid, "fault": f, "risk": r, "percentiles": {k: round(v, 3) for k, v in pct.items()}, "top_reason": rs[0]})
        for _, cid in scores[:10]:
            if cid not in labels and len(fps) < 5:
                r, rs, pct = details[cid]
                fps.append({"draw": di, "creator_id": cid, "risk": r, "percentiles": {k: round(v, 3) for k, v in pct.items()}, "top_reason": rs[0]})
    return {k: round(v / len(draws), 2) for k, v in totals.items()}, missed, fps


def run(as_of=TEST_START, save_audit_artifacts: bool = True) -> dict[str, Any]:
    creators, posts = load()
    brief = read_brief()
    topics = read_topics()
    cutoff_d = (as_of - pd.Timedelta(days=7)).date()

    # Cleaning audit (mirrors ML/evaluation_and_config.json)
    cleaning_audit = {
        "raw_rows": int(len(posts)),
        "null_captions": int(posts["caption"].isna().sum()),
        "duplicate_post_ids": int(posts["post_id"].duplicated().sum()),
        "negative_results": int((posts["result"] < 0).sum()),
        "zero_results": int((posts["result"] == 0).sum()),
        "clean_rows": int(len(posts)),
    }

    # Respect team_kit unseen==1 strictly (never in build/eval!)
    allowed = history(posts, as_of).copy()
    pre_counts = allowed.groupby("creator_id").size().to_dict()
    unseen_ids = sorted(creators[creators["unseen"] == 1]["creator_id"].astype(str).tolist())
    active_non_unseen = sorted([c for c in creators[creators["unseen"] == 0]["creator_id"].astype(str) if pre_counts.get(c, 0) >= 15])
    rng = random.Random(SEED)
    rng.shuffle(active_non_unseen)
    mid = len(active_non_unseen) // 2
    build_ids, eval_ids = sorted(active_non_unseen[:mid]), sorted(active_non_unseen[mid:])

    niche_map = infer_niche_by_creator(allowed, topics)
    build_posts = allowed[allowed["creator_id"].isin(build_ids)].copy()
    embedder = TextEmbedder().fit(build_posts["caption"].fillna("").astype(str).tolist())

    # Fit base bundle & LR combiner strictly on build pool
    base_bundle = _fit_bundle(build_posts, cutoff_d, embedder)
    train_draws = [_build_draw(allowed, build_ids, niche_map, BUILD_SEED_BASE + i, InjectorConfig()) for i in range(12)]
    val_draws = [_build_draw(allowed, build_ids, niche_map, BUILD_SEED_BASE + 1000 + i, InjectorConfig()) for i in range(10)]
    x_tr, y_tr = [], []
    for df_d, labels in train_draws:
        for cid, g in df_d.groupby("creator_id"):
            if len(g) < 10:
                continue
            _, _, pct = base_bundle.score_creator(g, cutoff_d)
            x_tr.append([pct["spike"], pct["gap"], pct["replacement"]])
            y_tr.append(1 if str(cid) in labels else 0)
    lr = LogisticRegression(alpha=1.0, max_iter=500, random_state=SEED).fit(np.asarray(x_tr), np.asarray(y_tr))

    # Validation ablations
    val_candidates = [
        ("percentile_max (base)", base_bundle),
        ("logreg (3 pct features)", _fit_bundle(build_posts, cutoff_d, embedder, combine_mode="logreg", logreg=lr)),
        ("percentile_max + history_span", _fit_bundle(build_posts, cutoff_d, embedder, use_history_span=True)),
        ("percentile_max + rep:hashtag_jaccard_dist", _fit_bundle(build_posts, cutoff_d, embedder, extra_rep_weights={"hashtag_jaccard_dist": 1.0})),
        ("percentile_max + rep:rhythm_shift", _fit_bundle(build_posts, cutoff_d, embedder, extra_rep_weights={"rhythm_shift": 1.0})),
    ]
    ablation_val = []
    for name, b in val_candidates:
        avg, _, _ = _eval_draws(b, val_draws, cutoff_d)
        ablation_val.append({"label": name, "avg_caught": avg})

    # Choose best simple model (prefer base unless hashtag_jaccard_dist beats meaningfully)
    selected_name = "percentile_max (base)"
    selected_bundle = base_bundle
    if ablation_val[1]["avg_caught"]["total"] > ablation_val[0]["avg_caught"]["total"] + 0.15:
        selected_name, selected_bundle = val_candidates[1]

    # 20 disjoint held-out eval draws across open interpretations
    final_eval = []
    baseline_readings = []
    sample_missed, sample_fps = [], []
    for gap_mode in ("posts", "time"):
        for rep_mode in ("keep_dates_and_results", "swap_content_and_results"):
            cfg = InjectorConfig(gap_mode=gap_mode, replace_mode=rep_mode)
            eval_draws = [_build_draw(allowed, eval_ids, niche_map, EVAL_SEED_BASE + d, cfg) for d in range(20)]
            aud_avg, missed, fps = _eval_draws(selected_bundle, eval_draws, cutoff_d)
            btot = {"total": 0, "spike": 0, "gap": 0, "replacement": 0}
            for df_d, labels in eval_draws:
                jscores = sorted([(_jump_score(g, "skip"), str(cid)) for cid, g in df_d.groupby("creator_id")], key=lambda x: (-x[0], x[1]))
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

    # Write strict team_kit audit.json (ECDF-calibrated risk + d_planner-ready fit!)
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

    # Disagreement decisions using Person B's real ML/intel.json when present
    intel_obj = _read_intel()
    trend_obj = read_json("trend.json")
    dec_obj = build_decisions(audit_rows, intel_obj, trend_obj, creators, niche_map)
    write_json("decisions.json", dec_obj)

    # Export labeling sheet (build pool only)
    sheet_rows = []
    for cid in build_ids:
        snips = " | ".join(build_posts[build_posts["creator_id"] == cid].tail(3)["caption"].fillna("").astype(str).tolist())[:240]
        fv = fit_to(posts[posts["creator_id"] == cid], brief["topics"], as_of, embedder=embedder, avoid=brief.get("avoid", []))
        sheet_rows.append({"creator_id": cid, "sample_captions_pre_cutoff": snips, "fit_score": fv, "manual_label_fit": "", "notes": ""})

    # Compute compatibility check with d_planner.py thresholds (risk < 0.7 & fit >= 0.5)
    fit_ok = [r for r in audit_rows if r["fit"] >= FIT_THRESHOLD]
    planner_keep = sum(1 for r in fit_ok if r["risk"] < 0.7)
    planner_cap1 = sum(1 for r in fit_ok if 0.4 <= r["risk"] < 0.7)

    eval_and_config = {
        "is_mock_data": True,
        "accepted_for_competition": False,
        "embedding_backend": embedder.backend,
        "selected_combiner": selected_name,
        "risk_calibration": "ecdf_on_clean_build_pool (monotonic; preserves ranking; clean median ~0.50 for d_planner.py)",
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
    main_row = cfg["final_eval_20_draws"][0]
    print(
        f"Scoreboard (eval {draws} draws, fake data): "
        f"auditor={main_row['auditor_avg']['total']:.2f}/10 "
        f"(S={main_row['auditor_avg']['spike']:.2f}, G={main_row['auditor_avg']['gap']:.2f}, R={main_row['auditor_avg']['replacement']:.2f}) "
        f"vs baseline={main_row['jump_baseline_avg']['total']:.2f}/10 (diff={main_row['improvement']:+.2f})"
    )


if __name__ == "__main__":
    summary = run(TEST_START)
    scoreboard()
    bf = summary["brief_fit_summary"]
    ds = summary["disagreement_summary"]
    print(f"Brief fit >=0.5: {bf['creators_fit_ge_0_5']} | d_planner non-excluded (risk<0.7): {bf['d_planner_non_excluded_risk_lt_0_7']} | decisions: {ds['action_counts']} (intel={ds['intel_source']})")
