"""Person D. Reads the three agents' files (or the samples) and writes plan.json."""
import argparse
import json
import numpy as np
import pandas as pd
import pulp
from common import ROOT, TEST_START, creator_name, creator_names, history, load, price, read_json, write_json

DEFAULT_BUDGET = 1_000_000
MIN_CREATORS, MAX_MEGA, MAX_POSTS, MAX_SHARE, MEGA = 4, 2, 3, 0.35, 1_000_000
# Explicit planner weights. Every agent contribution is controlled by one of these values.
SCORE_DEFAULTS = {
    "point": "mean",          # Intel point estimate: "mean" (smearing) or "mid" (median)
    "risk_aversion": 0.05,     # Intel uncertainty penalty: mean - risk_aversion * (high - low)
    "trend_weight": 1.0,       # Weight of Trend Scout momentum signal
    "audit_penalty": 0.15,     # Audit risk penalty: max(audit_floor, 1 - audit_penalty * risk)
    "audit_floor": 0.5,
}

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

ACTION_SEVERITY = {"keep": 0, "discount": 1, "cap1": 2, "exclude": 3}


def decide(c):
    """Calibrated risk rule: exclude only high-confidence faults (>=0.85), cap medium-high (>=0.65)."""
    if c["risk"] >= 0.85:
        return "exclude", "high audit risk: " + ", ".join(c["reasons"])
    if c["risk"] >= 0.65:
        return "cap1", "medium audit risk: " + ", ".join(c["reasons"])
    return "keep", ""


def stricter_action(rule_action, stored_action):
    """The stored decision can add a stricter action, never loosen the risk rule."""
    if ACTION_SEVERITY.get(stored_action, 0) > ACTION_SEVERITY.get(rule_action, 0):
        return stored_action
    return rule_action

def trend_factor(past, growth, topics, weight=1.0, clip=(0.7, 1.35)):
    """Trend Scout contribution: weighted topic momentum for one creator.

    Uses the creator's topic mix from pre-plan history (topic labels when the
    dataset has them, otherwise caption keyword matches). Returns 1.0 when the
    creator has no forecast topic (no relevant evidence, no bonus).
    """
    if past is None or len(past) == 0 or not growth:
        return 1.0
    if "topic" in past.columns:
        counts = past["topic"].astype(str).value_counts()
        known = {t: float(n) for t, n in counts.items() if t in growth}
        total = sum(known.values())
        if total > 0:
            expected = sum(n * float(growth[t]) for t, n in known.items()) / total
            return float(np.clip(1.0 + weight * (expected - 1.0), clip[0], clip[1]))
    if "caption" not in past.columns:
        return 1.0
    captions = past["caption"].fillna("").astype(str).tail(30)
    per_post = [max((growth[t] for t, words in topics.items()
                     if t in growth and any(w.lower() in text.lower() for w in words)), default=1.0)
                for text in captions]
    mean_growth = float(np.mean(per_post)) if per_post else 1.0
    return float(np.clip(1.0 + weight * (mean_growth - 1.0), clip[0], clip[1]))


def creator_score(c, use_trend=True, use_audit=True, use_intel=True, score_params=None):
    """Score one eligible creator. All three agent contributions are explicit here."""
    p = {**SCORE_DEFAULTS, **(score_params or {})}
    if use_intel:
        point = float(c.get(p.get("point", "mean"), c["mean"]))
        base = point - float(p["risk_aversion"]) * (float(c["high"]) - float(c["low"]))
    else:
        base = float(c["mean"])
    base = max(base, 0.0)
    if use_trend:
        base *= float(c.get("trend", 1.0))
    if use_audit and c.get("risk") is not None:
        base *= max(float(p["audit_floor"]), 1.0 - float(p["audit_penalty"]) * float(c["risk"]))
    return float(base)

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

def solve(pool, budget, force=None, max_mega=MAX_MEGA, min_creators=MIN_CREATORS, max_posts=MAX_POSTS, max_share=MAX_SHARE):
    prob = pulp.LpProblem("plan", pulp.LpMaximize)
    ids, ks = range(len(pool)), range(max_posts)
    x = {(i, k): pulp.LpVariable(f"x_{i}_{k}", cat="Binary") for i in ids for k in ks}
    prob += pulp.lpSum(x[i, k] * c["p"][k] * c["score"] for i, c in enumerate(pool) for k in ks)
    prob += pulp.lpSum(x[i, k] * c["price"] for i, c in enumerate(pool) for k in ks) <= budget
    prob += pulp.lpSum(x[i, 0] for i in ids) >= min_creators
    prob += pulp.lpSum(x[i, 0] for i, c in enumerate(pool) if c["followers"] >= MEGA) <= max_mega
    for i, c in enumerate(pool):
        if c["creator_id"] == force:
            prob += x[i, 0] >= 1
        prob += pulp.lpSum(x[i, k] * c["price"] for k in ks) <= max_share * budget
        for k in range(1, max_posts):
            prob += x[i, k] <= x[i, k - 1]
        if c["action"] == "cap1" and max_posts > 1:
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

def why_skipped(c, pool, chosen, budget, names=None):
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
    extra = f" and drops {', '.join(creator_name(i, names) for i in dropped)}" if dropped else ""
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

def find_disagreements(pool, excluded, picked, names=None):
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
                        "creator_name": creator_name(cid, names),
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
                        "creator_name": [creator_name(calm["creator_id"], names), creator_name(wild["creator_id"], names)],
                        "detail": f"means {calm['mean']:,} and {wild['mean']:,}, ranges "
                                  f"{calm['low']:,}–{calm['high']:,} and {wild['low']:,}–{wild['high']:,}",
                        "settled": f"score penalizes wider ranges (with intel on); chosen: "
                                   f"{', '.join(creator_name(i, names) for i in chosen_ids)}"})
    return out

def what_would_change(pool, excluded, chosen, budget, names=None):
    """Concrete triggers, each tested by re-solving."""
    def diff(new):
        if new is None:
            return "no valid plan"
        old, new = posts_of(chosen), posts_of(new)
        moved = [f"{creator_name(i, names)}: {old.get(i, 0)}→{new.get(i, 0)} posts" for i in sorted(set(old) | set(new))
                 if old.get(i, 0) != new.get(i, 0)]
        return ", ".join(moved) or "no change"
    out = []
    flagged = excluded + [c for c in pool if c["action"] == "cap1"]
    for c in sorted(flagged, key=lambda c: c["p"][0] * c["score"] / c["price"], reverse=True)[:2]:
        cleared = [p for p in pool if p["creator_id"] != c["creator_id"]] + [dict(c, action="keep")]
        out.append({"trigger": f"{creator_name(c['creator_id'], names)} passes audit", "effect": diff(solve(cleared, budget))})
    for step in (1.2, 0.8):
        new = int(budget * step)
        out.append({"trigger": f"budget becomes ₹{new:,}", "effect": diff(solve(pool, new))})
    return out

def flip_points(pool, chosen, budget, max_mega=MAX_MEGA, min_creators=MIN_CREATORS, max_posts=MAX_POSTS, max_share=MAX_SHARE, names=None):
    """For each chosen creator, find the % drop in expected score that causes it to lose posts or drop out."""
    out = []
    for c in chosen:
        cid, orig_posts = c["creator_id"], c["posts"]
        drop_pct = None
        for pct in (10, 20, 30, 40, 50, 60, 75, 90):
            mod_pool = [dict(p, score=p["score"] * (1.0 - pct / 100.0)) if p["creator_id"] == cid else p for p in pool]
            alt = solve(mod_pool, budget, max_mega=max_mega, min_creators=min_creators, max_posts=max_posts, max_share=max_share)
            new_posts = posts_of(alt).get(cid, 0) if alt else 0
            if new_posts < orig_posts:
                drop_pct = pct
                note = f"drops out at -{pct}% expected score" if new_posts == 0 else f"drops {orig_posts}->{new_posts} posts at -{pct}% score"
                break
        if drop_pct is None:
            note = "stays unchanged even at -90% expected score"
        out.append({"creator_id": cid, "creator_name": creator_name(cid, names), "posts": orig_posts,
                    "flip_drop_pct": drop_pct, "note": note})
    return out


def most_followed_baseline(pool, budget):
    """Greedy baseline: 1 post each from most-followed to least-followed, repeating up to MAX_POSTS within limits."""
    ordered = sorted(pool, key=lambda c: (-c["followers"], c["creator_id"]))
    counts = {c["creator_id"]: 0 for c in ordered}
    spent, mega_picked = 0, 0
    for _round in range(MAX_POSTS):
        progressed = False
        for c in ordered:
            cid, pr = c["creator_id"], c["price"]
            is_mega = c["followers"] >= MEGA
            if counts[cid] >= MAX_POSTS:
                continue
            if counts[cid] == 0 and is_mega and mega_picked >= MAX_MEGA:
                continue
            if spent + pr > budget or (counts[cid] + 1) * pr > MAX_SHARE * budget:
                continue
            if counts[cid] == 0:
                mega_picked += is_mega
            counts[cid] += 1
            spent += pr
            progressed = True
        if not progressed:
            break
    return [dict(c, posts=counts[c["creator_id"]]) for c in ordered if counts[c["creator_id"]] > 0]


def actual_28d_result(chosen, posts_df, as_of, altered_ids=None):
    altered_ids = altered_ids or set()
    end = as_of + pd.Timedelta(days=28)
    window = posts_df[(posts_df["published_at"] >= as_of) & (posts_df["published_at"] < end)]
    total = 0
    for c in chosen:
        if c["creator_id"] in altered_ids:
            continue
        c_posts = window[window["creator_id"] == c["creator_id"]].sort_values("published_at")
        total += int(c_posts["result"].head(c["posts"]).sum())
    return total


def backtest_dates(n_dates=5, budget=DEFAULT_BUDGET, artifact_fn=None):
    """Evaluate actual 28-day results across n_dates weekly plan dates from TEST_START.

    By default every plan date rebuilds the three agent outputs from pre-plan
    data (walkforward.make_artifact_fn). Pass artifact_fn to supply other
    artefacts; artifact_fn=lambda d: {} reproduces the old static-snapshot test
    that reused the 2026-10-02 outputs for all dates.
    """
    if artifact_fn is None:
        from walkforward import make_artifact_fn
        artifact_fn = make_artifact_fn()
    creators_df, posts = load()
    followers = dict(zip(creators_df.creator_id, creators_df.followers))
    default_audit = {r["creator_id"]: r for r in read_json("audit.json")["creators"]}
    by_c = dict(tuple(posts.groupby("creator_id")))
    dates = [TEST_START + pd.Timedelta(days=7 * i) for i in range(n_dates)]
    rows = []
    for d_as_of in dates:
        common = dict(save=False, include_sensitivity=False)
        overrides = artifact_fn(d_as_of) if artifact_fn else {}
        audit = ({r["creator_id"]: r for r in overrides["audit_obj"]["creators"]}
                 if "audit_obj" in overrides else default_audit)
        p_full = run(d_as_of, budget, **common, **overrides)
        p_base = run(d_as_of, budget, use_trend=False, use_audit=False, use_intel=False, **common, **overrides)
        p_no_tr = run(d_as_of, budget, use_trend=False, **common, **overrides)
        p_no_au = run(d_as_of, budget, use_audit=False, **common, **overrides)
        p_no_in = run(d_as_of, budget, use_intel=False, **common, **overrides)
        p_tr_in = run(d_as_of, budget, use_audit=False, **common, **overrides)
        p_tr_au = run(d_as_of, budget, use_intel=False, **common, **overrides)
        p_in_au = run(d_as_of, budget, use_trend=False, **common, **overrides)
        mf_pool = [
            {"creator_id": cid, "followers": int(followers[cid]), "price": price(int(followers[cid]))}
            for cid in sorted(set(audit) & set(by_c) & set(followers))
            if audit[cid]["fit"] >= 0.5 and len(by_c[cid][(by_c[cid].published_at < d_as_of) & (by_c[cid].published_at >= d_as_of - pd.Timedelta(days=28))]) >= 3
        ]
        mf_chosen = most_followed_baseline(mf_pool, budget)
        rows.append({
            "date": str(d_as_of.date()),
            "full": actual_28d_result(p_full["creators"], posts, d_as_of),
            "most_followed": actual_28d_result(mf_chosen, posts, d_as_of),
            "planner_baseline": actual_28d_result(p_base["creators"], posts, d_as_of),
            "no_trend": actual_28d_result(p_no_tr["creators"], posts, d_as_of),
            "no_audit": actual_28d_result(p_no_au["creators"], posts, d_as_of),
            "no_intel": actual_28d_result(p_no_in["creators"], posts, d_as_of),
            "trend_intel": actual_28d_result(p_tr_in["creators"], posts, d_as_of),
            "trend_audit": actual_28d_result(p_tr_au["creators"], posts, d_as_of),
            "intel_audit": actual_28d_result(p_in_au["creators"], posts, d_as_of),
        })
    return rows


def backtest_5_dates(budget=DEFAULT_BUDGET):
    """Evaluate actual 28-day results across the 5 official plan dates."""
    return backtest_dates(5, budget)


def auditor_removal_test(budget=DEFAULT_BUDGET, seed=42):
    import random
    _, posts = load()
    audit = {r["creator_id"]: r for r in read_json("audit.json")["creators"]}
    elig = sorted(cid for cid, r in audit.items() if r["fit"] >= 0.5)
    rng = random.Random(seed)
    altered = set(rng.sample(elig, k=max(1, round(0.20 * len(elig)))))
    faults = {cid: {"risk": 0.95, "reason": "Injected 20% pre-plan fault"} for cid in altered}
    p_with = run(TEST_START, budget, use_audit=True, extra_faults=faults, save=False, include_sensitivity=False)
    p_without = run(TEST_START, budget, use_audit=False, extra_faults=faults, save=False, include_sensitivity=False)
    r_with = actual_28d_result(p_with["creators"], posts, TEST_START, altered_ids=altered)
    r_without = actual_28d_result(p_without["creators"], posts, TEST_START, altered_ids=altered)
    return {"n_altered": len(altered), "with_auditor": r_with, "without_auditor": r_without, "saved_results": r_with - r_without}


def disagreement_ledger(as_of=TEST_START, budget=DEFAULT_BUDGET):
    _, posts = load()
    p_with = run(as_of, budget, use_audit=True, save=False, include_sensitivity=False)
    p_ign = run(as_of, budget, use_audit=False, save=False, include_sensitivity=False)
    r_with = actual_28d_result(p_with["creators"], posts, as_of)
    r_ign = actual_28d_result(p_ign["creators"], posts, as_of)
    return {
        "as_of": str(as_of.date()),
        "decisions_applied": len(read_json("decisions.json").get("decisions", [])),
        "actual_with_decisions": r_with,
        "actual_ignoring_decisions": r_ign,
        "net_gain": r_with - r_ign,
    }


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

def run(as_of, budget=None, use_trend=True, use_audit=True, use_intel=True, save=True,
        brief_override=None, extra_faults=None, limits=None, include_sensitivity=True,
        score_params=None, intel_obj=None, audit_obj=None, trend_obj=None, decisions_obj=None):
    import time
    t0 = time.perf_counter()
    sp = {**SCORE_DEFAULTS, **(score_params or {})}
    creators, posts = load()
    brief = brief_override or json.loads((ROOT / "data/brief.json").read_text())
    budget = int(budget if budget is not None else brief.get("budget", DEFAULT_BUDGET))
    if budget <= 0:
        raise PlanError("Budget must be a positive number of rupees")
    lim = limits or {}
    min_creators = int(lim.get("min_creators", MIN_CREATORS))
    max_mega = int(lim.get("max_mega", MAX_MEGA))
    max_posts = int(lim.get("max_posts", MAX_POSTS))
    max_share = float(lim.get("max_share", MAX_SHARE))

    followers = dict(zip(creators.creator_id, creators.followers))
    intel = {r["creator_id"]: r for r in (intel_obj if intel_obj is not None else read_json("intel.json"))["creators"]}
    audit = {r["creator_id"]: r for r in (audit_obj if audit_obj is not None else read_json("audit.json"))["creators"]}
    c_decisions = ({d["creator_id"]: d for d in (decisions_obj if decisions_obj is not None else read_json("decisions.json")).get("decisions", [])}
                   if use_audit else {})
    topics = json.loads((ROOT / "data/topics.json").read_text())
    growth = ({r["topic"]: r["growth"] for r in (trend_obj if trend_obj is not None else read_json("trend.json"))["topics"]}
              if use_trend else {})
    by_creator = dict(tuple(posts.groupby("creator_id")))
    names = creator_names()
    pool, excluded, decisions = [], [], []
    for cid in sorted(set(intel) & set(audit) & set(by_creator) & set(followers)):
        past = by_creator[cid][by_creator[cid].published_at < as_of]
        recent = past[past.published_at >= as_of - pd.Timedelta(days=28)]
        fit_val = audit[cid]["fit"]
        if brief_override is not None:
            import c_audit as _ca
            # Same leakage guard and vectorizer as the auditor, so the brief
            # override matches audit.json when the brief is the default one.
            fit_val = _ca.fit_to(history(by_creator[cid], as_of), brief["topics"], as_of,
                                 avoid=brief.get("avoid", []))
        if fit_val < 0.5 or len(recent) < 3:
            continue
        size = int(followers[cid])
        est = intel[cid] if use_intel else usual_estimate(past, as_of)
        if est is None:
            continue
        risk_val = audit[cid]["risk"] if use_audit else None
        reasons_val = list(audit[cid]["reasons"]) if use_audit else []
        if use_audit and extra_faults and cid in extra_faults:
            risk_val = max(risk_val or 0.0, float(extra_faults[cid].get("risk", 0.92)))
            reasons_val = [extra_faults[cid].get("reason", "Live planted fault detected by Auditor")] + reasons_val
        c = dict(est, creator_id=cid, followers=size, price=price(size),
                 p=delivery_probs(past.published_at, as_of), fit=fit_val,
                 risk=risk_val, reasons=reasons_val)
        # Topic momentum applies to the creator's current content mix (last 28 days).
        c["trend"] = (trend_factor(recent if len(recent) else past, growth, topics,
                                    weight=float(sp["trend_weight"]))
                       if use_trend else 1.0)
        c["score"] = creator_score(c, use_trend=use_trend, use_audit=use_audit,
                                   use_intel=use_intel, score_params=sp)
        if use_audit and extra_faults and cid in extra_faults:
            c["action"], why = decide(c)
        else:
            rule_action, rule_why = decide(c) if use_audit else ("keep", "")
            source = "placeholder-rule"
            if use_audit and cid in c_decisions:
                d_entry = c_decisions[cid]
                c["action"] = stricter_action(rule_action, d_entry["action"])
                why = d_entry["reason"] if c["action"] == d_entry["action"] else rule_why
                source = d_entry.get("by", "placeholder-rule")
            else:
                c["action"], why = rule_action, rule_why
            if use_audit and c["action"] == "discount":
                c["score"] *= 0.75
            if use_audit and c["action"] != "keep":
                decisions.append({"creator_id": cid, "action": c["action"], "reason": why, "by": source})
        if c["action"] == "exclude":
            excluded.append(dict(c, why=why))
        else:
            pool.append(c)
    chosen = solve(pool, budget, max_mega=max_mega, min_creators=min_creators, max_posts=max_posts, max_share=max_share)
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
    skipped += [(c, *why_skipped(c, pool, chosen, budget, names)) for c in passed]
    rows = [{"creator_id": c["creator_id"], "creator_name": creator_name(c["creator_id"], names),
             "followers": c["followers"], "price_per_post": c["price"],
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
            "rejected": [{"creator_id": c["creator_id"], "creator_name": creator_name(c["creator_id"], names),
                          "followers": c["followers"], "why": why, "code": code,
                          "fit": c["fit"], "low": c["low"], "high": c["high"], "price_per_post": c["price"]}
                         for c, code, why in skipped],
            "disagreements": find_disagreements(pool, excluded, picked, names),
            "risk_notes": [f"{creator_name(c['creator_id'], names)}: {', '.join(c['reasons'])} (risk {c['risk']:.2f})"
                           for c in chosen if c["reasons"]]
                          + ([] if use_audit else ["Audit is off: no fraud or risk screening was applied."]),
            "what_would_change_it": what_would_change(pool, excluded, chosen, budget, names) if include_sensitivity else [],
            "flip_points": flip_points(pool, chosen, budget, max_mega=max_mega, min_creators=min_creators, max_posts=max_posts, max_share=max_share, names=names) if include_sensitivity else [],
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "approved": False}
    if lim == {}:
        validate(plan)
    if save:
        if not (ROOT / "outputs" / "decisions.json").exists():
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
