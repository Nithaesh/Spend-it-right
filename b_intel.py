"""Person B. Influencer Intel: 28 historical features + LightGBM L1/Quantile + CQR + Duan smearing."""
import json
import pickle
import numpy as np
import pandas as pd
from common import ROOT, TEST_START, TUNE_START, load, history, write_json

HIST_NAMES = [
    "log_usual",
    "med_ratio_3", "med_ratio_5", "med_ratio_10", "med_ratio_30", "med_ratio_60",
    "mean_ratio_3", "mean_ratio_5", "mean_ratio_10", "mean_ratio_30", "mean_ratio_60",
    "iqr_10", "mad_10", "std_10", "std_30", "range_10",
    "zero_frac_10", "zero_frac_30",
    "mean_gap", "recency_days", "log_n_posts", "posts_28d", "posts_56d",
    "weekday_sin", "weekday_cos", "month_sin", "month_cos",
    "trend_10_vs_prev10",
]


def usual_of(past):
    return float(past.result.tail(10).median()) if len(past) >= 10 else None


def _hist_features(past, as_of):
    """Extract 28 leakage-free historical features (no follower count)."""
    res = pd.to_numeric(past["result"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy(dtype=float)
    ts = pd.to_datetime(past["published_at"])
    days = (ts.astype("int64") // 86_400_000_000_000).to_numpy(dtype=float)
    target_day = float(pd.Timestamp(as_of).value // 86_400_000_000_000)
    weekday, month = pd.Timestamp(as_of).weekday(), pd.Timestamp(as_of).month

    if len(res) == 0:
        vec = np.zeros(len(HIST_NAMES), dtype=float)
        vec[18], vec[19] = 7.0, 7.0
        vec[23], vec[24] = np.sin(2 * np.pi * weekday / 7.0), np.cos(2 * np.pi * weekday / 7.0)
        vec[25], vec[26] = np.sin(2 * np.pi * month / 12.0), np.cos(2 * np.pi * month / 12.0)
        return vec

    l = np.log1p(res)
    usual = float(np.median(res[-10:]))
    lu = float(np.log1p(usual))
    vec = np.empty(len(HIST_NAMES), dtype=float)
    vec[0] = lu
    for k_i, k in enumerate((3, 5, 10, 30, 60), start=1):
        vec[k_i] = float(np.log1p(np.median(res[-k:])) - lu)
    for k_i, k in enumerate((3, 5, 10, 30, 60), start=6):
        vec[k_i] = float(np.mean(l[-k:]) - lu)
    w10, w30, r10 = l[-10:], l[-30:], res[-10:]
    vec[11] = float(np.percentile(w10, 75) - np.percentile(w10, 25))
    vec[12] = float(np.median(np.abs(w10 - np.median(w10))))
    vec[13] = float(np.std(w10))
    vec[14] = float(np.std(w30))
    vec[15] = float(np.max(w10) - np.min(w10))
    vec[16] = float(np.mean(r10 <= 0))
    vec[17] = float(np.mean(res[-30:] <= 0))
    gaps = np.diff(days)
    vec[18] = float(np.mean(gaps)) if len(gaps) else 7.0
    vec[19] = float(target_day - days[-1])
    vec[20] = float(np.log1p(len(res)))
    vec[21] = float(np.sum((target_day - days) < 28))
    vec[22] = float(np.sum((target_day - days) < 56))
    vec[23] = float(np.sin(2 * np.pi * weekday / 7.0))
    vec[24] = float(np.cos(2 * np.pi * weekday / 7.0))
    vec[25] = float(np.sin(2 * np.pi * month / 12.0))
    vec[26] = float(np.cos(2 * np.pi * month / 12.0))
    prior = l[-20:-10]
    vec[27] = float(np.mean(w10) - np.mean(prior)) if len(prior) else 0.0
    return vec


def forecast_rows(posts, creators, as_of, bundle, variant="planning"):
    """Generate creator-level predictions using a trained ML/models.pkl bundle."""
    rows = []
    delta = float(bundle.get("delta_plan", 0.0))
    margin_cold = float(bundle.get("margin_cold", 0.0))
    smearing = float(bundle.get("smearing_plan", bundle.get("smearing", 1.0)))
    m_lo, m_mid, m_hi = bundle["plan_lo"], bundle["plan_mid"], bundle["plan_hi"]

    for cid, g in posts.groupby("creator_id"):
        past = history(g, as_of)
        usual = usual_of(past)
        if usual is None:
            continue
        x = _hist_features(past, as_of).reshape(1, -1)
        lo = float(m_lo.predict(x)[0]) - delta
        mid = float(m_mid.predict(x)[0])
        hi = float(m_hi.predict(x)[0]) + delta
        if len(past) <= 12:
            lo -= margin_cold
            hi += margin_cold
        lo, hi = min(lo, mid), max(hi, mid)
        back = lambda y: round((usual + 1.0) * float(np.exp(y)) - 1.0)
        rows.append({
            "creator_id": str(cid), "usual": usual,
            "low": max(0, back(lo)), "mid": back(mid), "high": back(hi),
            "mean": round((usual + 1.0) * float(np.exp(mid)) * smearing - 1.0),
        })
    return rows


def training_values(posts, end):
    """log((result+1)/(usual+1)) for every scorable post published before end."""
    out = []
    for _, g in posts[posts.published_at < end].groupby("creator_id"):
        for row in g.itertuples():
            usual = usual_of(history(g, row.published_at))
            if usual is not None:
                out.append((row.published_at, np.log((row.result + 1) / (usual + 1))))
    return pd.DataFrame(out, columns=["date", "y"])


def predict_log(past_posts, train_y):
    return float(np.quantile(train_y, 0.1)), 0.0, float(np.quantile(train_y, 0.9))


def run(as_of):
    ml_intel = ROOT / "ML" / "intel.json"
    if ml_intel.exists():
        data = json.loads(ml_intel.read_text(encoding="utf-8"))
        if data.get("as_of") == str(as_of.date()) and data.get("creators"):
            write_json("intel.json", data)
            return

    pkl = ROOT / "ML" / "models.pkl"
    creators, posts = load()
    if pkl.exists():
        with pkl.open("rb") as f:
            bundle = pickle.load(f)
        if "plan_lo" in bundle:
            rows = forecast_rows(posts, creators, as_of, bundle, variant="planning")
            write_json("intel.json", {"as_of": str(as_of.date()), "creators": rows})
            return

    train_y = training_values(posts, TUNE_START).y
    mean_factor = float(np.exp(train_y).mean())
    rows = []
    for cid, g in posts.groupby("creator_id"):
        past = history(g, as_of)
        usual = usual_of(past)
        if usual is None:
            continue
        low, mid, high = predict_log(past, train_y)
        back = lambda y: round((usual + 1) * float(np.exp(y)) - 1)
        rows.append({"creator_id": cid, "usual": usual, "low": max(0, back(low)), "mid": back(mid),
                     "high": back(high), "mean": round((usual + 1) * mean_factor - 1)})
    write_json("intel.json", {"as_of": str(as_of.date()), "creators": rows})


if __name__ == "__main__":
    run(TEST_START)
    eval_path = ROOT / "ML" / "evaluation_and_config.json"
    if eval_path.exists():
        ev = json.loads(eval_path.read_text(encoding="utf-8"))
        ft = {r["label"]: r for r in ev.get("final_test", [])}
        base = ft.get("Baseline (All Test)", {})
        main = ft.get("Main [historical_plus_topic_plus_caption] (All Test)", {})
        plan = ft.get("Planning [No Captions] (All Test)", {})
        print(f"Scoreboard (ML final_test, n={main.get('n_posts')}): "
              f"Baseline MAE {base.get('mae', 0):.3f} (cov {base.get('coverage', 0):.1%}) -> "
              f"Main MAE {main.get('mae', 0):.3f} (cov {main.get('coverage', 0):.1%}, width {main.get('mean_width', 0):.3f}), "
              f"Planning MAE {plan.get('mae', 0):.3f} (cov {plan.get('coverage', 0):.1%})")
