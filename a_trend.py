"""Person A. Walk-forward LightGBM + Ridge topic growth forecaster with 5-date backtest."""
import json
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from common import ROOT, TEST_START, load, write_json

WINDOW = pd.Timedelta(days=28)
HISTORY = pd.Timedelta(days=56)
WEEK = pd.Timedelta(days=7)
SMOOTHING = 5.0
MIN_POSTS = 10
SEED = 42
WEEK_COLS = [f"w{i}" for i in range(1, 9)]
FEAT_COLS = [*WEEK_COLS, "last4_ratio", "accel", "vol", "nonzero_weeks"]


def counts(posts, topics, start, end):
    window = posts[(posts.published_at >= start) & (posts.published_at < end)]
    return {t: int(window.caption.str.contains("|".join(words), case=False, na=False).sum())
            for t, words in topics.items()}


def _daily_topic_counts(posts, topics):
    ts = pd.to_datetime(posts["published_at"]).dt.normalize()
    if "topic" in posts.columns:
        daily = posts.assign(day=ts).groupby(["day", "topic"]).size().unstack(fill_value=0)
        return daily.reindex(columns=list(topics.keys()), fill_value=0).sort_index()
    caps = posts["caption"].fillna("").astype(str)
    data = {t: caps.str.contains("|".join(words), case=False).astype(int) for t, words in topics.items()}
    df = pd.DataFrame(data)
    df["day"] = ts.to_numpy()
    return df.groupby("day").sum().sort_index()


def _feature_frame(daily, topic_names, origin):
    weeks = []
    for i in range(8):
        s, e = origin - WEEK * (8 - i), origin - WEEK * (7 - i)
        weeks.append(daily[(daily.index >= s) & (daily.index < e)].sum(axis=0).astype(int))
    frame = pd.DataFrame({f"w{i + 1}": weeks[i] for i in range(8)}, index=topic_names)
    frame.index.name = "topic"
    frame["prior4"] = frame[WEEK_COLS[:4]].sum(axis=1)
    frame["last4"] = frame[WEEK_COLS[4:]].sum(axis=1)
    frame["history8"] = frame["prior4"] + frame["last4"]
    frame["last4_ratio"] = (frame["last4"] + SMOOTHING) / (frame["prior4"] + SMOOTHING)
    frame["accel"] = (frame["w7"] + frame["w8"] + 2.0) / (frame["w5"] + frame["w6"] + 2.0)
    w_arr = frame[WEEK_COLS].to_numpy(dtype=float)
    frame["vol"] = np.std(w_arr, axis=1)
    frame["nonzero_weeks"] = (w_arr > 0).sum(axis=1)
    return frame


def _make_examples(daily, topic_names, origins, with_target=True):
    parts = []
    for origin in origins:
        frame = _feature_frame(daily, topic_names, origin)
        frame = frame[frame["history8"] >= MIN_POSTS].copy()
        if with_target:
            next4 = daily[(daily.index >= origin) & (daily.index < origin + WINDOW)].sum(axis=0).astype(int)
            frame["growth"] = (next4.reindex(frame.index).astype(float) + SMOOTHING) / (frame["last4"].astype(float) + SMOOTHING)
        parts.append(frame.reset_index())
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["topic", *FEAT_COLS])


def forecast(posts, topics, as_of):
    """Predict 4-week topic growth using LightGBM+Ridge ensemble on 8-week history (strictly < as_of)."""
    past_posts = posts[posts.published_at < as_of]
    topic_names = list(topics.keys())
    if past_posts.empty:
        return []
    daily = _daily_topic_counts(past_posts, topics)
    min_ts = daily.index.min()

    origins = []
    orig = as_of - WINDOW
    while orig - HISTORY >= min_ts:
        origins.append(orig)
        orig -= WEEK
    origins.reverse()

    train_ex = _make_examples(daily, topic_names, origins, with_target=True)
    frame = _make_examples(daily, topic_names, [as_of], with_target=False)
    if frame.empty:
        return []

    if len(train_ex) >= 20:
        X_tr, y_tr = train_ex[FEAT_COLS], train_ex["growth"].astype(float)
        X_te = frame[FEAT_COLS]
        lgbm = lgb.LGBMRegressor(
            objective="regression_l1", n_estimators=120, learning_rate=0.05, num_leaves=15,
            min_child_samples=min(20, max(5, len(train_ex) // 5)),
            random_state=SEED, n_jobs=1, verbosity=-1,
        ).fit(X_tr, y_tr)
        ridge = make_pipeline(StandardScaler(), Ridge(alpha=15.0, random_state=SEED)).fit(X_tr, y_tr)
        pred_growth = np.clip(0.65 * lgbm.predict(X_te) + 0.35 * ridge.predict(X_te), 0.1, None)
    else:
        pred_growth = frame["last4_ratio"].to_numpy(dtype=float)

    rows = []
    for i, row in frame.iterrows():
        last4 = int(row["last4"])
        g = float(pred_growth[i])
        pred_posts = max(0, round((last4 + SMOOTHING) * g - SMOOTHING))
        rows.append({"topic": row["topic"], "past_posts": last4, "predicted_posts": pred_posts, "growth": round(g, 3)})
    rows.sort(key=lambda r: (-r["growth"], r["topic"]))
    return [dict(r, rank=i + 1) for i, r in enumerate(rows)]


def backtest_dates(posts, topics, start=TEST_START, n_dates=5):
    """Evaluate Trend Scout on n_dates weekly plan dates from start."""
    dates = [start + WEEK * i for i in range(n_dates)]
    out = []
    for d_as_of in dates:
        rows = forecast(posts, topics, d_as_of)
        if not rows:
            continue
        past = counts(posts, topics, d_as_of - WINDOW, d_as_of)
        prior = counts(posts, topics, d_as_of - 2 * WINDOW, d_as_of - WINDOW)
        future = counts(posts, topics, d_as_of, d_as_of + WINDOW)
        elig = [r["topic"] for r in rows]
        truth = sorted(elig, key=lambda t: -(future[t] + SMOOTHING) / (past[t] + SMOOTHING))
        base = sorted(elig, key=lambda t: -(past[t] + SMOOTHING) / (prior[t] + SMOOTHING))
        top_n = max(1, round(0.2 * len(elig)))
        k_pick = min(10, top_n if len(elig) < 20 else 10)
        truth_set = set(truth[:top_n])
        out.append({
            "date": str(d_as_of.date()),
            "eligible": len(elig),
            "top_k": k_pick,
            "model_hits": len(set(elig[:k_pick]) & truth_set),
            "baseline_hits": len(set(base[:k_pick]) & truth_set),
            "random_expected": round(k_pick * (top_n / max(1, len(elig))), 2),
        })
    return out


def backtest_5_dates(posts, topics, start=TEST_START):
    """Evaluate Trend Scout on the 5 official weekly plan dates."""
    return backtest_dates(posts, topics, start, 5)


def run(as_of):
    _, posts = load()
    topics = json.loads((ROOT / "data/topics.json").read_text())
    write_json("trend.json", {"as_of": str(as_of.date()), "topics": forecast(posts, topics, as_of)})


if __name__ == "__main__":
    run(TEST_START)
    _, posts = load()
    topics = json.loads((ROOT / "data/topics.json").read_text())
    bt = backtest_5_dates(posts, topics, TEST_START)
    m_avg = np.mean([r["model_hits"] for r in bt])
    b_avg = np.mean([r["baseline_hits"] for r in bt])
    r_avg = np.mean([r["random_expected"] for r in bt])
    print(f"Scoreboard (5-date backtest): model={m_avg:.2f} hits vs baseline={b_avg:.2f} vs random={r_avg:.2f} (top_k={bt[0]['top_k'] if bt else 0})")
