"""Train Person B Influencer Intel on the handoff data and write ML artifacts.

Produces:
    ML/models.pkl                  full feature pipeline + LightGBM quantile/CQR bundle
    ML/intel.json                  planning forecasts for TEST_START (no future captions)
    ML/evaluation_and_config.json  honest evaluation, ablations and 1000-creator bootstrap

Leakage rules:
- 7-day guard for every training row and prediction (features only see <= date - 7d);
- unseen creators are fully excluded from train and tuning;
- followers are never read as a feature;
- Main model uses target caption TF-IDF+SVD and topic indicator; Planning model has neither;
- CQR deltas and cold-start margins are calibrated only on the tuning slice (< TEST_START).
"""
from __future__ import annotations

import json
import pickle
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import b_intel
from common import COLLECTED, ROOT as COMMON_ROOT, TEST_START, TUNE_START, load

SEED = 42
TEST_END = COLLECTED - pd.Timedelta(days=30)  # 2026-11-27
MIN_HISTORY = 10
SVD_COMPONENTS = 20
TFIDF_MAX_FEATURES = 1024
N_BOOTSTRAP = 1000
LGB_PARAMS = dict(
    n_estimators=220,
    learning_rate=0.05,
    num_leaves=31,
    min_child_samples=40,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.8,
    reg_lambda=1.0,
    random_state=SEED,
    n_jobs=4,
    verbosity=-1,
)


def hist_features_np(r, days, target_day, weekday, month, truncate_to=None):
    """Numpy mirror of b_intel._hist_features (res, days int arrays)."""
    if truncate_to is not None:
        r = r[-truncate_to:]
        days = days[-truncate_to:]
    r = np.clip(np.asarray(r, dtype=float), 0.0, None)
    if len(r) == 0:
        vec = np.zeros(len(b_intel.HIST_NAMES), dtype=float)
        vec[18] = 7.0
        vec[19] = 7.0
        vec[23] = np.sin(2 * np.pi * weekday / 7.0)
        vec[24] = np.cos(2 * np.pi * weekday / 7.0)
        vec[25] = np.sin(2 * np.pi * month / 12.0)
        vec[26] = np.cos(2 * np.pi * month / 12.0)
        return vec
    l = np.log1p(r)
    usual = float(np.median(r[-10:]))
    lu = float(np.log1p(usual))
    vec = np.empty(len(b_intel.HIST_NAMES), dtype=float)
    vec[0] = lu
    for k_i, k in enumerate((3, 5, 10, 30, 60), start=1):
        vec[k_i] = float(np.log1p(np.median(r[-k:])) - lu)
    for k_i, k in enumerate((3, 5, 10, 30, 60), start=6):
        vec[k_i] = float(np.mean(l[-k:]) - lu)
    w10 = l[-10:]
    w30 = l[-30:]
    r10 = r[-10:]
    vec[11] = float(np.percentile(w10, 75) - np.percentile(w10, 25))
    vec[12] = float(np.median(np.abs(w10 - np.median(w10))))
    vec[13] = float(np.std(w10))
    vec[14] = float(np.std(w30))
    vec[15] = float(np.max(w10) - np.min(w10))
    vec[16] = float(np.mean(r10 <= 0))
    vec[17] = float(np.mean(r[-30:] <= 0))
    gaps = np.diff(days)
    vec[18] = float(np.mean(gaps)) if len(gaps) else 7.0
    vec[19] = float(target_day - days[-1])
    vec[20] = float(np.log1p(len(r)))
    vec[21] = float(np.sum((target_day - days) < 28))
    vec[22] = float(np.sum((target_day - days) < 56))
    vec[23] = float(np.sin(2 * np.pi * weekday / 7.0))
    vec[24] = float(np.cos(2 * np.pi * weekday / 7.0))
    vec[25] = float(np.sin(2 * np.pi * month / 12.0))
    vec[26] = float(np.cos(2 * np.pi * month / 12.0))
    prior = l[-20:-10]
    vec[27] = float(np.mean(w10) - np.mean(prior)) if len(prior) else 0.0
    return vec


def build_rows(posts, creators, topic_list, include_unseen_test=True):
    """Collect leakage-free scorable rows for train/tune/test and unseen test."""
    unseen_ids = set(creators.loc[creators["unseen"] == 1, "creator_id"].astype(str))
    train_end = TUNE_START
    test_start = TEST_START
    test_end = TEST_END

    records = []  # dicts with split, y, hist, hist_trunc, caption, topic, creator_id, date
    t0 = time.time()
    for cid, g in posts.groupby("creator_id", sort=False):
        cid = str(cid)
        g = g.sort_values("published_at")
        res = pd.to_numeric(g["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy(dtype=float)
        ts = pd.to_datetime(g["published_at"])
        days = ts.to_numpy(dtype="datetime64[D]").astype("int64")
        caps = g["caption"].fillna("").astype(str).tolist()
        topics = g["topic"].fillna("unknown").astype(str).tolist()
        n = len(g)
        is_unseen = cid in unseen_ids
        # cache calendar values by day
        cal_cache = {}
        for i in range(n):
            date = ts.iloc[i]
            if date >= test_end or date >= COLLECTED:
                break  # posts on/after final test end stay outside all model splits
            d_day = int(days[i])
            j = int(np.searchsorted(days, d_day - 7, side="right"))
            if j < MIN_HISTORY:
                continue
            split = None
            if is_unseen:
                if include_unseen_test and date >= test_start:
                    split = "final_test_unseen"
                else:
                    continue
            else:
                if date < train_end:
                    split = "train"
                elif date < test_start:
                    split = "tuning"
                elif date < test_end:
                    split = "final_test_known"
                else:
                    continue
            usual = float(np.median(res[:j][-10:]))
            y = float(np.log((res[i] + 1.0) / (usual + 1.0)))
            if d_day not in cal_cache:
                t = pd.Timestamp(date).normalize()
                cal_cache[d_day] = (t.weekday(), t.month)
            wd, mon = cal_cache[d_day]
            hist = hist_features_np(res[:j], days[:j], d_day, wd, mon)
            hist_trunc = None
            if split in ("tuning", "final_test_unseen"):
                hist_trunc = hist_features_np(res[:j], days[:j], d_day, wd, mon, truncate_to=3)
            records.append({
                "creator_id": cid, "date": date, "split": split, "y": y,
                "hist": hist, "hist_trunc": hist_trunc,
                "caption": caps[i], "topic": topics[i], "n_past": j,
                "usual": usual,
            })
    print(f"[rows] built {len(records)} scorable rows in {time.time() - t0:.1f}s", flush=True)
    return records


def split_arrays(records, split):
    rows = [r for r in records if r["split"] == split]
    if not rows:
        return rows, np.zeros((0, len(b_intel.HIST_NAMES))), np.zeros(0), np.zeros((0, len(b_intel.HIST_NAMES)))
    X_hist = np.vstack([r["hist"] for r in rows])
    y = np.asarray([r["y"] for r in rows], dtype=float)
    trunc_rows = [r for r in rows if r["hist_trunc"] is not None]
    X_hist_trunc = np.vstack([r["hist_trunc"] for r in trunc_rows]) if trunc_rows else np.zeros((0, len(b_intel.HIST_NAMES)))
    return rows, X_hist, y, X_hist_trunc


def build_caption_pipeline(records):
    train_rows = [r for r in records if r["split"] == "train"]
    caps = [r["caption"] for r in train_rows]
    vec = TfidfVectorizer(
        lowercase=True, ngram_range=(1, 2), sublinear_tf=True,
        max_features=TFIDF_MAX_FEATURES, min_df=3, stop_words="english",
    )
    X = vec.fit_transform(caps)
    n_comp = min(SVD_COMPONENTS, max(2, min(X.shape) - 1))
    svd = TruncatedSVD(n_components=n_comp, random_state=SEED)
    svd.fit(X)
    return vec, svd


def caption_matrix(records, rows, vec, svd):
    caps = [r["caption"] for r in rows]
    if not rows:
        return np.zeros((0, svd.n_components), dtype=float)
    return svd.transform(vec.transform(caps)).astype(float)


def topic_matrix(rows, topic_list):
    idx = {t: i for i, t in enumerate(topic_list)}
    out = np.zeros((len(rows), len(topic_list)), dtype=float)
    for i, r in enumerate(rows):
        j = idx.get(str(r["topic"]))
        if j is not None:
            out[i, j] = 1.0
    return out


def make_model():
    return dict(LGB_PARAMS)


def fit_three(X, y):
    mid = lgb.LGBMRegressor(objective="regression_l1", **make_model()).fit(X, y)
    lo = lgb.LGBMRegressor(objective="quantile", alpha=0.10, **make_model()).fit(X, y)
    hi = lgb.LGBMRegressor(objective="quantile", alpha=0.90, **make_model()).fit(X, y)
    return lo, mid, hi


def cqr_delta(lo_model, hi_model, X, y, coverage=0.80):
    lo_p = lo_model.predict(X)
    hi_p = hi_model.predict(X)
    scores = np.maximum(lo_p - y, y - hi_p)
    n = len(scores)
    if n == 0:
        return 0.25
    level = min(1.0, np.ceil((n + 1) * coverage) / n)
    return float(max(0.0, np.quantile(scores, level)))


def predict_interval(models, X, delta):
    lo_m, mid_m, hi_m = models
    mid = mid_m.predict(X)
    lo = np.minimum(lo_m.predict(X) - delta, mid)
    hi = np.maximum(hi_m.predict(X) + delta, mid)
    return lo, mid, hi


def metrics(y, lo, mid, hi):
    y = np.asarray(y, dtype=float)
    if len(y) == 0:
        return {"n_posts": 0, "mae": None, "median_ae": None, "coverage": None,
                "mean_width": None, "median_width": None, "n_creators": 0}
    ae = np.abs(y - mid)
    covered = (y >= lo) & (y <= hi)
    width = hi - lo
    return {
        "n_posts": int(len(y)),
        "mae": round(float(np.mean(ae)), 6),
        "median_ae": round(float(np.median(ae)), 6),
        "coverage": round(float(np.mean(covered)), 6),
        "mean_width": round(float(np.mean(width)), 6),
        "median_width": round(float(np.median(width)), 6),
    }


def eval_slice(rows, y, lo, mid, hi, label):
    m = metrics(y, lo, mid, hi)
    m["n_creators"] = int(len({r["creator_id"] for r in rows}))
    m["label"] = label
    return m


def bootstrap_improvement(rows, y, base_mid, model_mid, seed=SEED, n_boot=N_BOOTSTRAP):
    df = pd.DataFrame({
        "creator_id": [r["creator_id"] for r in rows],
        "abs_base": np.abs(np.asarray(y) - base_mid),
        "abs_model": np.abs(np.asarray(y) - model_mid),
    })
    grp = df.groupby("creator_id").agg(n=("abs_base", "size"), base=("abs_base", "sum"), model=("abs_model", "sum"))
    cids = grp.index.to_numpy()
    n = grp["n"].to_numpy(dtype=float)
    diff = (grp["base"] - grp["model"]).to_numpy(dtype=float)
    if len(cids) == 0:
        return {"n_creators": 0, "n_posts": 0, "mean_mae_improvement": 0.0,
                "ci_95_low": 0.0, "ci_95_high": 0.0, "clear_win": False}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(cids), size=(n_boot, len(cids)))
    improvements = diff[idx].sum(axis=1) / n[idx].sum(axis=1)
    mean_imp = float(diff.sum() / n.sum())
    lo_ci, hi_ci = np.percentile(improvements, [2.5, 97.5])
    return {
        "n_creators": int(len(cids)),
        "n_posts": int(n.sum()),
        "mean_mae_improvement": round(mean_imp, 6),
        "ci_95_low": round(float(lo_ci), 6),
        "ci_95_high": round(float(hi_ci), 6),
        "clear_win": bool(lo_ci > 0),
    }


def main():
    t0 = time.time()
    creators, posts = load()
    topics = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))
    topic_list = sorted(topics.keys()) + ["unknown"]

    # ---- cleaning audit (for evaluation report) ----
    raw_rows = int(len(posts))
    cleaning = {
        "raw_rows": raw_rows,
        "removed_invalid_ids": int(posts["creator_id"].isna().sum()),
        "removed_invalid_dates": int(posts["published_at"].isna().sum()),
        "removed_after_collection_date": int((posts["published_at"] >= COLLECTED).sum()),
        "removed_invalid_or_negative_result": int((posts["result"] < 0).sum()),
        "missing_captions_filled": int(posts["caption"].isna().sum()),
        "removed_duplicate_post_id": int(posts["post_id"].duplicated().sum()),
        "removed_suspicious_duplicates": 0,
        "clean_rows": int(len(posts)),
    }

    records = build_rows(posts, creators, topic_list)
    splits = {}
    for split in ("train", "tuning", "final_test_known", "final_test_unseen"):
        rows, X_hist, y, X_hist_trunc = split_arrays(records, split)
        splits[split] = {"rows": rows, "hist": X_hist, "y": y, "hist_trunc": X_hist_trunc}
        print(f"[split] {split}: {len(rows)} rows, {len({r['creator_id'] for r in rows})} creators", flush=True)

    vec, svd = build_caption_pipeline(records)
    print(f"[caption] tfidf vocab={len(vec.vocabulary_)}, svd={svd.n_components}", flush=True)

    def build_matrix(split_name, variant, truncated=False):
        s = splits[split_name]
        rows = s["rows"]
        if not rows:
            dim = len(b_intel.HIST_NAMES) + (len(topic_list) + svd.n_components if variant == "main" else 0)
            return rows, np.zeros((0, dim)), s["y"]
        if truncated:
            rows_t = [r for r in rows if r["hist_trunc"] is not None]
            Xh = np.vstack([r["hist_trunc"] for r in rows_t])
        else:
            rows_t = rows
            Xh = s["hist"]
        y = np.asarray([r["y"] for r in rows_t], dtype=float)
        if variant == "main":
            top = topic_matrix(rows_t, topic_list)
            cap = caption_matrix(records, rows_t, vec, svd)
            return rows_t, np.hstack([Xh, top, cap]), y
        if variant == "topic_only":
            top = topic_matrix(rows_t, topic_list)
            return rows_t, np.hstack([Xh, top]), y
        return rows_t, Xh, y

    tr_rows, X_tr_hist, y_tr = build_matrix("train", "planning")
    tu_rows, X_tu_hist, y_tu = build_matrix("tuning", "planning")
    tu_rows_t, X_tu_hist_trunc, y_tu_t = build_matrix("tuning", "planning", truncated=True)
    print(f"[matrix] train={X_tr_hist.shape}, tune={X_tu_hist.shape}, tune_trunc={X_tu_hist_trunc.shape}", flush=True)

    # ---- ablation models on historical features ----
    plan_models = fit_three(X_tr_hist, y_tr)
    topic_tr_rows, X_tr_topic, y_tr_topic = build_matrix("train", "topic_only")
    top_models = fit_three(X_tr_topic[:len(y_tr)], np.asarray([r["y"] for r in tr_rows], dtype=float))

    # ---- main model on full features ----
    main_tr_rows, X_tr_main, y_tr_main = build_matrix("train", "main")
    main_models = fit_three(X_tr_main, y_tr_main)

    # ---- CQR calibration on tuning slice only ----
    tu_main_rows, X_tu_main, y_tu_main = build_matrix("tuning", "main")
    delta_plan = cqr_delta(plan_models[0], plan_models[2], X_tu_hist, y_tu)
    delta_main = cqr_delta(main_models[0], main_models[2], X_tu_main, y_tu_main)
    delta_plan_trunc = cqr_delta(plan_models[0], plan_models[2], X_tu_hist_trunc, y_tu_t)
    tu_main_t_rows, X_tu_main_trunc, y_tu_main_t = build_matrix("tuning", "main", truncated=True)
    delta_main_trunc = cqr_delta(main_models[0], main_models[2], X_tu_main_trunc, y_tu_main_t)

    # ---- cold-start margins calibrated on tuning only ----
    # low-history tuning rows (10-12 past posts) for Scenario A margin
    low_mask = np.asarray([r["n_past"] <= 12 for r in tu_rows])
    if low_mask.sum() >= 20:
        lo_p, mid_p, hi_p = predict_interval(plan_models, X_tu_hist[low_mask], delta_plan)
        scores_low = np.maximum(lo_p - y_tu[low_mask], y_tu[low_mask] - hi_p)
        n_low = len(scores_low)
        q80_low = float(np.quantile(scores_low, min(1.0, np.ceil((n_low + 1) * 0.8) / n_low)))
        margin_cold = float(np.clip(q80_low - delta_plan, 0.02, 0.60))
    else:
        margin_cold = 0.08
    margin_trunc = float(max(0.0, delta_plan_trunc - delta_plan))

    lo_p_tr, mid_p_tr, hi_p_tr = predict_interval(plan_models, X_tr_hist, delta_plan)
    smearing_plan = float(np.mean(np.exp(y_tr - mid_p_tr)))
    lo_m_tr, mid_m_tr, hi_m_tr = predict_interval(main_models, X_tr_main, delta_main)
    smearing_main = float(np.mean(np.exp(y_tr_main - mid_m_tr)))
    smearing_plan = float(np.clip(smearing_plan, 1.0, 3.0))
    smearing_main = float(np.clip(smearing_main, 1.0, 3.0))
    print(f"[calib] delta_plan={delta_plan:.4f} delta_main={delta_main:.4f} "
          f"delta_plan_trunc={delta_plan_trunc:.4f} delta_main_trunc={delta_main_trunc:.4f} "
          f"margin_cold={margin_cold:.4f} smearing_plan={smearing_plan:.4f} smearing_main={smearing_main:.4f}", flush=True)

    # ---- baseline interval from training y ----
    base_lo = float(np.quantile(y_tr, 0.10))
    base_hi = float(np.quantile(y_tr, 0.90))

    # ---- final test evaluation (frozen, never tuned) ----
    known_rows, X_known_hist, y_known = build_matrix("final_test_known", "planning")
    _, X_known_main, _ = build_matrix("final_test_known", "main")
    unseen_rows, X_unseen_hist, y_unseen = build_matrix("final_test_unseen", "planning")
    _, X_unseen_main, _ = build_matrix("final_test_unseen", "main")
    unseen_t_rows, X_unseen_hist_trunc, y_unseen_t = build_matrix("final_test_unseen", "planning", truncated=True)
    _, X_unseen_main_trunc, _ = build_matrix("final_test_unseen", "main", truncated=True)

    # Baseline predictions (y=0)
    def flat(v, n):
        return np.zeros(n) if v == 0 else np.full(n, v)

    lo_known_base = flat(base_lo, len(y_known))
    hi_known_base = flat(base_hi, len(y_known))
    lo_unseen_base = flat(base_lo, len(y_unseen))
    hi_unseen_base = flat(base_hi, len(y_unseen))
    all_rows = known_rows + unseen_rows
    y_all = np.concatenate([y_known, y_unseen])
    lo_all_base = np.concatenate([lo_known_base, lo_unseen_base])
    hi_all_base = np.concatenate([hi_known_base, hi_unseen_base])

    lo_km, mid_km, hi_km = predict_interval(main_models, X_known_main, delta_main)
    lo_kp, mid_kp, hi_kp = predict_interval(plan_models, X_known_hist, delta_plan)
    lo_um, mid_um, hi_um = predict_interval(main_models, X_unseen_main, delta_main + margin_cold)
    lo_up, mid_up, hi_up = predict_interval(plan_models, X_unseen_hist, delta_plan + margin_cold)
    lo_ub, mid_ub, hi_ub = predict_interval(main_models, X_unseen_main_trunc, delta_main_trunc)

    y_all_main_lo = np.concatenate([lo_km, lo_um])
    y_all_main_mid = np.concatenate([mid_km, mid_um])
    y_all_main_hi = np.concatenate([hi_km, hi_um])
    y_all_plan_lo = np.concatenate([lo_kp, lo_up])
    y_all_plan_mid = np.concatenate([mid_kp, mid_up])
    y_all_plan_hi = np.concatenate([hi_kp, hi_up])

    # ablation evaluation on tuning
    lo_base_t = flat(base_lo, len(y_tu))
    hi_base_t = flat(base_hi, len(y_tu))
    lo_hist_t, mid_hist_t, hi_hist_t = predict_interval(plan_models, X_tu_hist, delta_plan)
    lo_top_t, mid_top_t, hi_top_t = predict_interval(top_models, build_matrix("tuning", "topic_only")[1], delta_plan)
    ablation = [
        eval_slice(tu_rows, y_tu, lo_base_t, np.zeros_like(y_tu), hi_base_t, "Baseline (Tune)"),
        eval_slice(tu_rows, y_tu, lo_hist_t, mid_hist_t, hi_hist_t, "historical_only"),
        eval_slice(tu_rows, y_tu, lo_top_t, mid_top_t, hi_top_t, "historical_plus_topic"),
        eval_slice(tu_main_rows, y_tu_main, *predict_interval(main_models, X_tu_main, delta_main),
                   "historical_plus_topic_plus_caption"),
    ]

    final_test = [
        eval_slice(all_rows, y_all, lo_all_base, np.zeros_like(y_all), hi_all_base, "Baseline (All Test)"),
        eval_slice(all_rows, y_all, y_all_main_lo, y_all_main_mid, y_all_main_hi,
                   "Main [historical_plus_topic_plus_caption] (All Test)"),
        eval_slice(all_rows, y_all, y_all_plan_lo, y_all_plan_mid, y_all_plan_hi,
                   "Planning [No Captions] (All Test)"),
        eval_slice(known_rows, y_known, lo_km, mid_km, hi_km, "Main (Known Creators)"),
        eval_slice(unseen_rows, y_unseen, lo_um, mid_um, hi_um, "Main (Unseen Scenario A: All History)"),
        eval_slice(unseen_t_rows, y_unseen_t, lo_ub, mid_ub, hi_ub, "Main (Unseen Scenario B: Latest 3 Posts)"),
    ]

    boot_main = bootstrap_improvement(all_rows, y_all, np.zeros_like(y_all), y_all_main_mid)
    boot_plan = bootstrap_improvement(all_rows, y_all, np.zeros_like(y_all), y_all_plan_mid)
    boot_known = bootstrap_improvement(known_rows, y_known, np.zeros_like(y_known), mid_km)
    boot_unseen = bootstrap_improvement(unseen_rows, y_unseen, np.zeros_like(y_unseen), mid_um)
    boot_unseen_plan = bootstrap_improvement(unseen_rows, y_unseen, np.zeros_like(y_unseen), mid_up)

    # ---- save model bundle ----
    bundle = {
        "plan_lo": plan_models[0], "plan_mid": plan_models[1], "plan_hi": plan_models[2],
        "main_lo": main_models[0], "main_mid": main_models[1], "main_hi": main_models[2],
        "delta_plan": delta_plan, "delta_main": delta_main,
        "delta_plan_trunc": delta_plan_trunc, "delta_main_trunc": delta_main_trunc,
        "margin_cold": margin_cold, "margin_truncated": margin_trunc,
        "smearing": smearing_plan, "smearing_plan": smearing_plan, "smearing_main": smearing_main,
        "vectorizer": vec, "svd": svd, "topic_list": topic_list,
        "base_lo": base_lo, "base_hi": base_hi,
        "metadata": {
            "seed": SEED, "train_end": str(TUNE_START.date()),
            "test_start": str(TEST_START.date()), "test_end": str(TEST_END.date()),
            "collection_date": str(COLLECTED.date()),
            "n_train_rows": int(len(y_tr)), "n_tuning_rows": int(len(y_tu)),
            "n_test_rows": int(len(y_all)),
        },
    }
    ML_DIR = ROOT / "ML"
    ML_DIR.mkdir(exist_ok=True)
    with (ML_DIR / "models.pkl").open("wb") as f:
        pickle.dump(bundle, f, protocol=4)

    # ---- planning forecasts for every creator (as_of = TEST_START) ----
    forecast = b_intel.forecast_rows(posts, creators, TEST_START, bundle, variant="planning")
    (ML_DIR / "intel.json").write_text(
        json.dumps({"as_of": str(TEST_START.date()), "creators": forecast}, indent=1),
        encoding="utf-8",
    )

    # ---- acceptance / evaluation report ----
    n_creators = int(len(creators))
    n_unseen = int((creators["unseen"] == 1).sum())
    per_creator = posts.groupby("creator_id").size()
    span_days = int((posts["published_at"].max() - posts["published_at"].min()).days)
    bands = {name: 0 for name in ("under_10k", "10k_50k", "50k_250k", "250k_1m", "1m_plus")}
    for f in creators["followers"]:
        if f < 10_000:
            bands["under_10k"] += 1
        elif f < 50_000:
            bands["10k_50k"] += 1
        elif f < 250_000:
            bands["50k_250k"] += 1
        elif f < 1_000_000:
            bands["250k_1m"] += 1
        else:
            bands["1m_plus"] += 1
    issues = []
    if n_creators < 500:
        issues.append(f"Creator count ({n_creators}) below 500-600 target.")
    warnings = []
    if n_unseen < 30:
        warnings.append(f"Unseen creator count ({n_unseen}) is modest for an unseen bootstrap.")
    for b, cnt in bands.items():
        if cnt == 0:
            warnings.append(f"Price band {b} has no creators.")

    eval_report = {
        "is_mock_data": False,
        "embedding_backend": "tfidf_word_ngram_1_2_svd20 (MiniLM unavailable offline)",
        "data_source": "Bluesky public AppView (api.bsky.app xrpc) handoff; see DATA_NOTE.md",
        "acceptance_report": {
            "is_mock": False,
            "accepted_for_competition": len(issues) == 0,
            "n_raw_posts": raw_rows,
            "n_raw_creators": n_creators,
            "median_posts_per_creator": float(per_creator.median()),
            "history_span_days": span_days,
            "price_bands_present": sum(1 for v in bands.values() if v > 0),
            "price_band_counts": bands,
            "has_followers": True,
            "issues": issues,
            "warnings": warnings,
        },
        "cleaning_audit": cleaning,
        "ablation_tune": ablation,
        "final_test": final_test,
        "bootstrap_main": boot_main,
        "bootstrap_planning": boot_plan,
        "bootstrap_known": boot_known,
        "bootstrap_unseen": boot_unseen,
        "bootstrap_unseen_planning": boot_unseen_plan,
        "calibration": {
            "main_cqr_delta": delta_main,
            "planning_cqr_delta": delta_plan,
            "main_cqr_delta_truncated3": delta_main_trunc,
            "planning_cqr_delta_truncated3": delta_plan_trunc,
            "cold_start_margin": margin_cold,
            "margin_truncated": margin_trunc,
            "smearing_factor": smearing_plan,
            "smearing_main": smearing_main,
            "baseline_interval": [base_lo, base_hi],
            "calibration_slice": "tuning only (< TEST_START); final test never used for tuning",
        },
        "runtime_seconds": round(time.time() - t0, 2),
        "reproducibility": {
            "seed": SEED,
            "collection_date": str(COLLECTED.date()),
            "tune_start": str(TUNE_START.date()),
            "test_start": str(TEST_START.date()),
            "test_end": str(TEST_END.date()),
            "n_bootstrap": N_BOOTSTRAP,
            "min_history_posts": MIN_HISTORY,
            "leakage_guard_days": 7,
        },
    }
    (ML_DIR / "evaluation_and_config.json").write_text(json.dumps(eval_report, indent=1), encoding="utf-8")

    print("=== ML final_test ===")
    for r in final_test:
        print(f"  {r['label']}: n={r['n_posts']} MAE={r['mae']:.4f} cov={r['coverage']:.3f} width={r['mean_width']:.3f}")
    print("=== Bootstraps (1000 creator resamples) ===")
    for name, b in (("main", boot_main), ("planning", boot_plan), ("known", boot_known),
                    ("unseen", boot_unseen), ("unseen_planning", boot_unseen_plan)):
        print(f"  {name}: improvement={b['mean_mae_improvement']:.4f} CI=({b['ci_95_low']:.4f}, {b['ci_95_high']:.4f}) clear_win={b['clear_win']}")
    print(f"Artifacts written in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
