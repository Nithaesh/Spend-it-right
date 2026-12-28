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

class PlanError(SystemExit):
    """No valid plan. A SystemExit, so the CLI prints the message without a traceback."""

def usual_estimate(past_posts, as_of):
    """Baseline: the creator's usual result (median of the last 10 posts), no model."""
    last = history(past_posts, as_of).result.tail(10)
    if len(last) < 10:
        return None
    usual = round(last.median())
    return {"low": round(last.quantile(0.1)), "mid": usual, "high": round(last.quantile(0.9)), "mean": usual}

def minimum_budget(pool):
    """Smallest budget that can satisfy the rules with these creators (None if no budget can)."""
    picked, mega = [], 0
    for c in sorted(pool, key=lambda c: c["price"]):
        is_mega = c["followers"] >= MEGA
        if len(picked) < MIN_CREATORS and not (is_mega and mega >= MAX_MEGA):
            picked.append(c["price"])
            mega += is_mega
    if len(picked) < MIN_CREATORS:
        return None
    return int(np.ceil(max(sum(picked), max(picked) / MAX_SHARE)))

def solve(pool, budget, force=None, max_mega=MAX_MEGA):
    prob = pulp.LpProblem("plan", pulp.LpMaximize)
    ids, ks = range(len(pool)), range(MAX_POSTS)
    x = {(i, k): pulp.LpVariable(f"x_{i}_{k}", cat="Binary") for i in ids for k in ks}
    prob += pulp.lpSum(x[i, k] * c["p"][k] * c["score"] for i, c in enumerate(pool) for k in ks)
    prob += pulp.lpSum(x[i, k] * c["price"] for i, c in enumerate(pool) for k in ks) <= budget
    prob += pulp.lpSum(x[i, 0] for i in ids) >= MIN_CREATORS
    prob += pulp.lpSum(x[i, 0] for i, c in enumerate(pool) if c["followers"] >= MEGA) <= max_mega
    for i, c in enumerate(pool):
        if c["creator_id"] == force:
            prob += x[i, 0] >= 1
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

def plan_score(chosen):
    return sum(sum(c["p"][:c["posts"]]) * c["score"] for c in chosen)

def posts_of(chosen):
    return {c["creator_id"]: c["posts"] for c in chosen or []}

def why_skipped(c, pool, chosen, budget):
    """Exact reason an eligible creator was left out, found by re-solving."""
    cid, cap = c["creator_id"], MAX_SHARE * budget
    if c["price"] > cap:
        return "share_cap", f"one post costs ₹{c['price']:,}, above the 35% cap of ₹{cap:,.0f}"
    megas = sum(r["followers"] >= MEGA for r in chosen)
    if c["followers"] >= MEGA and megas == MAX_MEGA:
        if cid in posts_of(solve(pool, budget, max_mega=len(pool))):
            return "mega_limit", "would be picked without the limit of 2 creators with 1M+ followers"
    forced = solve(pool, budget, force=cid)
    if forced is None:
        return "infeasible", "no valid plan includes this creator at this budget"
    best = plan_score(chosen)
    loss = max(0, best - plan_score(forced))
    dropped = sorted(set(posts_of(chosen)) - set(posts_of(forced)))
    extra = f" and drops {', '.join(dropped)}" if dropped else ""
    return "lower_return", (f"lower risk-adjusted return: forcing it in lowers the plan score "
                            f"by {loss:,.0f} ({loss / max(best, 1):.2%}){extra}")

def chosen_reason(c, budget, rank, n, use_trend, use_audit, use_intel):
    text = [f"{'Intel' if use_intel else 'Usual-result'} estimate {c['low']:,}–{c['high']:,} per post "
            f"(mean {c['mean']:,})", f"ranks {rank} of {n} eligible on score per rupee",
            f"brief fit {c['fit']:.2f}"]
    if use_trend:
        text.append(f"trend factor {c['trend']:.2f}")
    if use_audit:
        flags = ", ".join(c["reasons"]) or "no warnings"
        text.append(f"audit risk {c['risk']:.2f} ({flags})")
    if c["action"] == "cap1":
        text.append("held to 1 post by the audit rule")
    elif c["posts"] < MAX_POSTS and (c["posts"] + 1) * c["price"] > MAX_SHARE * budget:
        text.append("another post would break the 35% cap")
    return "; ".join(text)

def find_disagreements(pool, excluded, picked):
    """Where the agents (or two similar estimates) point different ways, and what was done."""
    out, everyone = [], pool + excluded
    top = {c["creator_id"] for c in sorted(everyone, key=lambda c: c["mean"] / c["price"], reverse=True)[:10]}
    for c in everyone:
        cid = c["creator_id"]
        favour = (["Trend Scout"] if c["trend"] >= 1.05 else []) + (["estimate (top 10 per rupee)"] if cid in top else [])
        if c["action"] != "keep" and favour:
            done = "excluded" if c["action"] == "exclude" else "limited to 1 post"
            done += "" if c["action"] == "exclude" else (", chosen" if cid in picked else ", not chosen")
            out.append({"type": "audit_vs_" + ("trend" if c["trend"] >= 1.05 else "estimate"), "creators": [cid],
                        "detail": f"favoured by {' and '.join(favour)}, but audit risk is {c['risk']:.2f}",
                        "settled": f"audit rule wins: {done}"})
    width = lambda c: (c["high"] - c["low"]) / max(c["mean"], 1)
    used = set()
    for a in sorted(pool, key=lambda c: c["creator_id"] not in picked):
        for b in pool:
            ids = {a["creator_id"], b["creator_id"]}
            if (len(ids) < 2 or ids & used or a["creator_id"] not in picked or a["price"] != b["price"]
                    or abs(a["mean"] - b["mean"]) > 0.1 * max(a["mean"], b["mean"])
                    or abs(width(a) - width(b)) < 0.25 * max(width(a), width(b))):
                continue
            used |= ids
            calm, wild = sorted((a, b), key=width)
            chosen_ids = [i for i in (calm["creator_id"], wild["creator_id"]) if i in picked]
            out.append({"type": "similar_mean_different_range", "creators": [calm["creator_id"], wild["creator_id"]],
                        "detail": f"means {calm['mean']:,} and {wild['mean']:,}, ranges "
                                  f"{calm['low']:,}–{calm['high']:,} and {wild['low']:,}–{wild['high']:,}",
                        "settled": f"score penalizes wider ranges (with intel on); chosen: {', '.join(chosen_ids)}"})
    return out

def what_would_change(pool, excluded, chosen, budget):
    """Concrete triggers, each tested by re-solving."""
    def diff(new):
        if new is None:
            return "no valid plan"
        old, new = posts_of(chosen), posts_of(new)
        moved = [f"{i}: {old.get(i, 0)}→{new.get(i, 0)} posts" for i in sorted(set(old) | set(new))
                 if old.get(i, 0) != new.get(i, 0)]
        return ", ".join(moved) or "no change"
    out = []
    flagged = excluded + [c for c in pool if c["action"] == "cap1"]
    for c in sorted(flagged, key=lambda c: c["p"][0] * c["score"] / c["price"], reverse=True)[:2]:
        cleared = [p for p in pool if p["creator_id"] != c["creator_id"]] + [dict(c, action="keep")]
        out.append({"trigger": f"{c['creator_id']} passes audit", "effect": diff(solve(cleared, budget))})
    for step in (1.2, 0.8):
        new = int(budget * step)
        out.append({"trigger": f"budget becomes ₹{new:,}", "effect": diff(solve(pool, new))})
    return out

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
    if budget <= 0:
        raise PlanError("Budget must be a positive number of rupees")
    followers = dict(zip(creators.creator_id, creators.followers))
    intel = {r["creator_id"]: r for r in read_json("intel.json")["creators"]}
    audit = {r["creator_id"]: r for r in read_json("audit.json")["creators"]}
    topics = json.loads((ROOT / "data/topics.json").read_text())
    growth = {r["topic"]: r["growth"] for r in read_json("trend.json")["topics"]} if use_trend else {}
    by_creator = dict(tuple(posts.groupby("creator_id")))
    pool, excluded, decisions = [], [], []
    for cid in sorted(set(intel) & set(audit) & set(by_creator) & set(followers)):
        past = by_creator[cid][by_creator[cid].published_at < as_of]
        recent = past[past.published_at >= as_of - pd.Timedelta(days=28)]
        # "fit" is brief relevance, so it stays on even when the audit is off
        if audit[cid]["fit"] < 0.5 or len(recent) < 3:
            continue
        size = int(followers[cid])
        est = intel[cid] if use_intel else usual_estimate(past, as_of)
        if est is None:
            continue
        c = dict(est, creator_id=cid, followers=size, price=price(size),
                 p=delivery_probs(past.published_at, as_of), fit=audit[cid]["fit"],
                 risk=audit[cid]["risk"] if use_audit else None,
                 reasons=audit[cid]["reasons"] if use_audit else [])
        c["trend"] = trend_factor(recent.caption.fillna(""), growth, topics) if use_trend else 1.0
        c["score"] = (c["mean"] - (0.1 if use_intel else 0) * (c["high"] - c["low"])) * c["trend"]
        c["action"], why = decide(c) if use_audit else ("keep", "")
        if c["action"] != "keep":
            decisions.append({"creator_id": cid, "action": c["action"], "reason": why, "by": "placeholder-rule"})
        if c["action"] == "exclude":
            excluded.append(dict(c, why=why))
        else:
            pool.append(c)
    chosen = solve(pool, budget)
    if chosen is None:
        need = minimum_budget(pool)
        hint = (f"Only {len(pool)} creators are eligible; at least 4 are required." if need is None
                else f"Raise the budget to at least ₹{need:,}." if budget < need
                else "The solver found no valid plan.")
        raise PlanError(f"No plan meets the rules at ₹{budget:,}. {hint}")
    picked = set(posts_of(chosen))
    value = lambda c: c["p"][0] * c["score"] / c["price"]
    ranked = [c["creator_id"] for c in sorted(pool, key=value, reverse=True)]
    flagged = sorted(excluded, key=value, reverse=True)[:2]
    passed = sorted((c for c in pool if c["creator_id"] not in picked), key=value, reverse=True)[:5 - len(flagged)]
    skipped = [(c, "audit_flag", f"flagged by Campaign Auditor: {c['why']} (risk {c['risk']:.2f})") for c in flagged]
    skipped += [(c, *why_skipped(c, pool, chosen, budget)) for c in passed]
    rows = [{"creator_id": c["creator_id"], "followers": c["followers"], "price_per_post": c["price"],
             "posts": c["posts"], "amount": c["posts"] * c["price"], "low": c["low"], "mid": c["mid"],
             "high": c["high"], "expected": round(sum(c["p"][:c["posts"]]) * c["mean"]),
             "publish_chance": [round(p, 2) for p in c["p"][:c["posts"]]],
             "audit_risk": c["risk"], "trend_factor": round(c["trend"], 3),
             "reason": chosen_reason(c, budget, ranked.index(c["creator_id"]) + 1, len(ranked),
                                     use_trend, use_audit, use_intel),
             "reasons": c["reasons"] or ["no audit warnings" if use_audit else "audit off"]}
            for c in chosen]
    spent = sum(r["amount"] for r in rows)
    plan = {"as_of": str(as_of.date()), "budget": budget, "spent": spent, "remaining": budget - spent,
            "toggles": {"use_trend": use_trend, "use_audit": use_audit, "use_intel": use_intel},
            "creators": rows, "total": total_range(chosen),
            # same yardstick for every toggle setting, so plans can be compared
            "total_on_intel": total_range([dict(c, **{k: intel[c["creator_id"]][k]
                                                      for k in ("low", "high")}) for c in chosen]),
            "rejected": [{"creator_id": c["creator_id"], "followers": c["followers"], "why": why, "code": code,
                          "fit": c["fit"], "low": c["low"], "high": c["high"], "price_per_post": c["price"]}
                         for c, code, why in skipped],
            "disagreements": find_disagreements(pool, excluded, picked),
            "risk_notes": [f"{c['creator_id']}: {', '.join(c['reasons'])} (risk {c['risk']:.2f})"
                           for c in chosen if c["reasons"]]
                          + ([] if use_audit else ["Audit is off: no fraud or risk screening was applied."]),
            "what_would_change_it": what_would_change(pool, excluded, chosen, budget), "approved": False}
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
