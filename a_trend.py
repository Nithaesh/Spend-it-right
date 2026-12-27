"""Person A. Placeholder = last month's growth (the baseline to beat). Replace forecast()."""
import json
import pandas as pd
from common import ROOT, TEST_START, load, write_json

def counts(posts, topics, start, end):
    window = posts[(posts.published_at >= start) & (posts.published_at < end)]
    return {t: int(window.caption.str.contains("|".join(words), case=False).sum())
            for t, words in topics.items()}

def forecast(posts, topics, as_of):
    d = pd.Timedelta(days=28)
    before, last = counts(posts, topics, as_of - 2 * d, as_of - d), counts(posts, topics, as_of - d, as_of)
    recent = counts(posts, topics, as_of - 2 * d, as_of)
    rows = []
    for t in topics:
        if recent[t] < 10:
            continue
        growth = (last[t] + 5) / (before[t] + 5)
        rows.append({"topic": t, "past_posts": last[t], "predicted_posts": round((last[t] + 5) * growth - 5),
                     "growth": round(growth, 3)})
    rows.sort(key=lambda r: -r["growth"])
    return [dict(r, rank=i + 1) for i, r in enumerate(rows)]

def run(as_of):
    _, posts = load()
    topics = json.loads((ROOT / "data/topics.json").read_text())
    write_json("trend.json", {"as_of": str(as_of.date()), "topics": forecast(posts, topics, as_of)})

if __name__ == "__main__":
    run(TEST_START)
    _, posts = load()
    topics = json.loads((ROOT / "data/topics.json").read_text())
    as_of, d = TEST_START - pd.Timedelta(days=28), pd.Timedelta(days=28)   # tuning-period check
    rows = forecast(posts, topics, as_of)
    past, future = counts(posts, topics, as_of - d, as_of), counts(posts, topics, as_of, as_of + d)
    truth = sorted((r["topic"] for r in rows), key=lambda t: -(future[t] + 5) / (past[t] + 5))
    top = max(1, round(0.2 * len(rows)))
    print(f"Scoreboard: {len({r['topic'] for r in rows[:top]} & set(truth[:top]))} of top {top} correct")
