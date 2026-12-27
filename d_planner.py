"""Person D. Reads the three agents' files (or the samples) and writes plan.json."""
import argparse
import json
import numpy as np
import pandas as pd
import pulp
from common import ROOT, TEST_START, history, load, price, read_json, write_json

DEFAULT_BUDGET = 1_000_000
MIN_CREATORS, MAX_MEGA, MAX_POSTS, MAX_SHARE, MEGA = 4, 2, 3, 0.35, 1_000_000

def delivery_probs(dates, as_of):
    """Chance the creator publishes at least 1, 2, 3 posts in a 28-day window."""
    counts = []
    for w in range(26):
        end = as_of - pd.Timedelta(days=7 * w)
        start = end - pd.Timedelta(days=28)
        if len(dates) == 0 or start < dates.min():
            break
        counts.append(int(((dates >= start) & (dates < end)).sum()))
    return [(sum(n >= k for n in counts) + 1) / (len(counts) + 2) for k in (1, 2, 3)]

def decide(c):
    """Placeholder rule. Person C replaces this with the language model."""
    if c["risk"] >= 0.7:
        return "exclude", "high audit risk: " + ", ".join(c["reasons"])
    if c["risk"] >= 0.4:
        return "cap1", "medium audit risk: " + ", ".join(c["reasons"])
    return "keep", ""

def trend_factor(captions, growth, topics):
    """Mean topic growth over a creator's recent posts, limited to 0.8-1.25."""
    per_post = [max((growth[t] for t, words in topics.items()
                     if t in growth and any(w.lower() in text.lower() for w in words)), default=1.0)
                for text in captions]
    return float(np.clip(np.mean(per_post), 0.8, 1.25)) if per_post else 1.0

def follower_rates(posts, followers, as_of):
    """No-intel baseline: results assumed proportional to follower count."""
    med = history(posts, as_of).groupby("creator_id").result.median()
    r = (med / med.index.map(followers)).dropna()
    return {"low": r.quantile(0.1), "mid": r.median(), "high": r.quantile(0.9), "mean": r.mean()}

def solve(pool, budget):
    prob = pulp.LpProblem("plan", pulp.LpMaximize)
    ids, ks = range(len(pool)), range(MAX_POSTS)
    x = {(i, k): pulp.LpVariable(f"x_{i}_{k}", cat="Binary") for i in ids for k in ks}
    prob += pulp.lpSum(x[i, k] * c["p"][k] * c["score"] for i, c in enumerate(pool) for k in ks)
    prob += pulp.lpSum(x[i, k] * c["price"] for i, c in enumerate(pool) for k in ks) <= budget
    prob += pulp.lpSum(x[i, 0] for i in ids) >= MIN_CREATORS
    prob += pulp.lpSum(x[i, 0] for i, c in enumerate(pool) if c["followers"] >= MEGA) <= MAX_MEGA
    for i, c in enumerate(pool):
        prob += pulp.lpSum(x[i, k] * c["price"] for k in ks) <= MAX_SHARE * budget
        prob += x[i, 1] <= x[i, 0]
        prob += x[i, 2] <= x[i, 1]
        if c["action"] == "cap1":
            prob += x[i, 1] == 0
    prob.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=30))
    if pulp.LpStatus[prob.status] != "Optimal":
        return None
    n = [sum(int(round(x[i, k].value() or 0)) for k in ks) for i in ids]
    return [dict(c, posts=m) for c, m in zip(pool, n) if m]

def total_range(chosen, runs=5000):
    rng, total = np.random.default_rng(7), np.zeros(runs)
    for c in chosen:
        u = rng.random(runs)
        published = sum((u < p).astype(int) for p in c["p"])
        low, high = max(c["low"], 1), max(c["high"], 2)
        mid, sigma = np.log(low * high) / 2, np.log(high / low) / 2.563
        shared = rng.standard_normal(runs)
        for k in range(c["posts"]):
            total += (published > k) * np.exp(mid + sigma * (0.7 * shared + 0.71 * rng.standard_normal(runs)))
    return dict(zip(("low", "mid", "high"), map(int, np.percentile(total, [10, 50, 90]))))

def validate(plan):
    """Independent check of every hard rule on the finished plan."""
    rows, budget = plan["creators"], plan["budget"]
    broken = [name for name, ok in {
        "fewer than 4 creators": len({r["creator_id"] for r in rows}) >= MIN_CREATORS,
        "more than 2 creators with 1M+": sum(r["followers"] >= MEGA for r in rows) <= MAX_MEGA,
        "post count outside 1-3": all(1 <= r["posts"] <= MAX_POSTS for r in rows),
        "over 35% on one creator": all(r["amount"] <= MAX_SHARE * budget + 1e-6 for r in rows),
        "wrong rate card price": all(r["amount"] == r["posts"] * price(r["followers"]) for r in rows),
        "over budget": sum(r["amount"] for r in rows) <= budget}.items() if not ok]
    if broken:
        raise SystemExit("Plan breaks rules: " + "; ".join(broken))

def run(as_of, budget=None, use_trend=True, use_audit=True, use_intel=True, save=True):
    creators, posts = load()
    brief = json.loads((ROOT / "data/brief.json").read_text())
    budget = int(budget if budget is not None else brief.get("budget", DEFAULT_BUDGET))
    followers = dict(zip(creators.creator_id, creators.followers))
    intel = {r["creator_id"]: r for r in read_json("intel.json")["creators"]}
    audit = {r["creator_id"]: r for r in read_json("audit.json")["creators"]}
    topics = json.loads((ROOT / "data/topics.json").read_text())
    growth = {r["topic"]: r["growth"] for r in read_json("trend.json")["topics"]} if use_trend else {}
    rates = None if use_intel else follower_rates(posts, followers, as_of)
    by_creator = dict(tuple(posts.groupby("creator_id")))
    pool, excluded, decisions = [], [], []
    for cid in sorted(set(intel) & set(audit) & set(by_creator) & set(followers)):
        past = by_creator[cid][by_creator[cid].published_at < as_of]
        recent = past[past.published_at >= as_of - pd.Timedelta(days=28)]
        # "fit" is brief relevance, so it stays on even when the audit is off
        if audit[cid]["fit"] < 0.5 or len(recent) < 3:
            continue
        size = int(followers[cid])
        est = intel[cid] if use_intel else {k: round(v * size) for k, v in rates.items()}
        c = dict(est, creator_id=cid, followers=size, price=price(size),
                 p=delivery_probs(past.published_at, as_of),
                 risk=audit[cid]["risk"] if use_audit else None,
                 reasons=audit[cid]["reasons"] if use_audit else [])
        c["trend"] = trend_factor(recent.caption.fillna(""), growth, topics) if use_trend else 1.0
        c["score"] = (c["mean"] - 0.1 * (c["high"] - c["low"])) * c["trend"]
        c["action"], why = decide(c) if use_audit else ("keep", "")
        if c["action"] != "keep":
            decisions.append({"creator_id": cid, "action": c["action"], "reason": why, "by": "placeholder-rule"})
        if c["action"] == "exclude":
            excluded.append(dict(c, why=why))
        else:
            pool.append(c)
    chosen = solve(pool, budget)
    if chosen is None:
        raise SystemExit(f"No plan meets the limits ({len(pool)} eligible creators, budget {budget:,})")
    picked = {c["creator_id"] for c in chosen}
    value = lambda c: c["p"][0] * c["score"] / c["price"]
    passed = sorted((c for c in pool if c["creator_id"] not in picked), key=value, reverse=True)[:5]
    rejected = sorted(excluded, key=value, reverse=True)[:5] + [
        dict(c, why="not selected: the optimizer found a better mix within the limits") for c in passed]
    rows = [{"creator_id": c["creator_id"], "followers": c["followers"], "price_per_post": c["price"],
             "posts": c["posts"], "amount": c["posts"] * c["price"], "low": c["low"], "mid": c["mid"],
             "high": c["high"], "expected": round(sum(c["p"][:c["posts"]]) * c["mean"]),
             "publish_chance": [round(p, 2) for p in c["p"][:c["posts"]]],
             "audit_risk": c["risk"], "trend_factor": round(c["trend"], 3),
             "reasons": c["reasons"] or ["no audit warnings" if use_audit else "audit off"]}
            for c in chosen]
    spent = sum(r["amount"] for r in rows)
    plan = {"as_of": str(as_of.date()), "budget": budget, "spent": spent, "remaining": budget - spent,
            "toggles": {"use_trend": use_trend, "use_audit": use_audit, "use_intel": use_intel},
            "creators": rows, "total": total_range(chosen),
            # same yardstick for every toggle setting, so plans can be compared
            "total_on_intel": total_range([dict(c, **{k: intel[c["creator_id"]][k]
                                                      for k in ("low", "high")}) for c in chosen]),
            "rejected": [{"creator_id": c["creator_id"], "followers": c["followers"], "why": c["why"]}
                         for c in rejected],
            "what_would_change_it": [], "approved": False}
    validate(plan)
    if save:
        write_json("decisions.json", {"decisions": decisions})
        write_json("plan.json", plan)
    return plan

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int)
    for name in ("trend", "audit", "intel"):
        ap.add_argument(f"--no-{name}", dest=f"use_{name}", action="store_false")
    plan = run(TEST_START, **vars(ap.parse_args()))
    print(f"Scoreboard: spent {plan['spent']:,} on {len(plan['creators'])} creators; total {plan['total']}; "
          f"on intel yardstick {plan['total_on_intel']}")
