"""Person C. Placeholder = three simple detectors. Replace score(); add the language model."""
import numpy as np
import pandas as pd
from common import TEST_START, load, history, read_json, write_json, ROOT

def score(g, topic_words):
    """Return (risk from 0 to 1, reasons) for one creator's posts."""
    r = g.result / max(g.result.median(), 1)
    jump = float(np.minimum(r, r.shift()).max())
    gaps = g.published_at.diff().dt.days.dropna()
    gap = float(gaps.max() / max(gaps.median(), 1)) if len(gaps) else 0
    tags = g.caption.str.extract(r"#(\w+)")[0]
    new = float((~tags.tail(5).isin(set(tags.iloc[:-5]))).mean()) if len(tags) > 10 else 0
    parts = {"sudden jump in results": min(1, max(0, jump - 2) / 4),
             "long gap in posting": min(1, max(0, gap - 8) / 12),
             "recent posts off-topic": new}
    return max(parts.values()), [k for k, v in parts.items() if v >= 0.4]

def fit_to(g, wanted, as_of):
    recent = g[g.published_at >= as_of - pd.Timedelta(days=28)]
    return float(recent.caption.str.contains("|".join(wanted), case=False).mean()) if len(recent) else 0.0

def run(as_of):
    _, posts = load()
    brief = read_brief()
    rows = []
    for cid, g in posts.groupby("creator_id"):
        past = history(g, as_of)
        if len(past) < 10:
            continue
        risk, reasons = score(past, None)
        rows.append({"creator_id": cid, "risk": round(risk, 2),
                     "fit": round(fit_to(g[g.published_at < as_of], brief["topics"], as_of), 2),
                     "reasons": reasons})
    write_json("audit.json", {"as_of": str(as_of.date()), "creators": rows})

def read_brief():
    import json
    return json.loads((ROOT / "data/brief.json").read_text())

def inject(sample, everyone, rng):
    """Plant the three official faults in 10 of 50 creators."""
    ids = list(sample)
    bad = list(rng.choice(ids, 10, replace=False))
    for n, cid in enumerate(bad):
        g = sample[cid].copy()
        if n < 3:                                   # results x5 for two weeks
            while True:
                start = g.published_at.iloc[rng.integers(len(g))]
                hit = (g.published_at >= start) & (g.published_at < start + pd.Timedelta(days=14))
                if hit.sum() >= 2:
                    break
            g.loc[hit, "result"] *= 5
        elif n < 6:                                 # delete one third of the history
            first, span = g.published_at.min(), g.published_at.max() - g.published_at.min()
            start = first + span * float(rng.uniform(0, 2 / 3))
            g = g[~((g.published_at >= start) & (g.published_at < start + span / 3))]
        else:                                       # last 5 posts from an unrelated creator
            other = everyone[f"c{(int(cid[1:]) + 1) % len(everyone):03d}"].tail(5)
            for col in ("caption", "result"):
                g.loc[g.index[-5:], col] = other[col].values
        sample[cid] = g
    return bad

def scoreboard(draws=20):
    _, posts = load()
    everyone = {cid: g for cid, g in posts.groupby("creator_id") if len(g) >= 20}
    keys, caught = [k for k in everyone], []
    for d in range(draws):
        rng = np.random.default_rng(1000 + d)
        sample = {cid: everyone[cid] for cid in rng.choice(keys, 50, replace=False)}
        lookup = {f"c{i:03d}": everyone.get(f"c{i:03d}", everyone[keys[0]]) for i in range(int(keys[-1][1:]) + 1)}
        bad = inject(sample, lookup, rng)
        flagged = sorted(sample, key=lambda c: -score(sample[c], None)[0])[:10]
        caught.append(len(set(bad) & set(flagged)))
    print(f"Scoreboard: catches {np.mean(caught):.1f} of 10 planted faults")

if __name__ == "__main__":
    run(TEST_START)
    scoreboard()
