"""Person B. Placeholder = the usual-result baseline. Replace predict_log()."""
import numpy as np
import pandas as pd
from common import TEST_START, TUNE_START, load, history, write_json

def usual_of(past):
    return float(past.result.tail(10).median()) if len(past) >= 10 else None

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
    """Return (low, mid, high) on the log scale. YOUR MODEL GOES HERE."""
    return float(np.quantile(train_y, 0.1)), 0.0, float(np.quantile(train_y, 0.9))

def run(as_of):
    creators, posts = load()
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
    _, posts = load()
    values = training_values(posts, TEST_START)
    train, tune = values[values.date < TUNE_START].y, values[values.date >= TUNE_START].y
    low, mid, high = predict_log(None, train)
    print(f"Scoreboard (tuning): error {np.abs(tune - mid).mean():.3f}, "
          f"coverage {((tune >= low) & (tune <= high)).mean():.0%}, width {high - low:.3f}")
