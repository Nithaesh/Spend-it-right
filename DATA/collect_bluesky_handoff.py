"""Collect real public Bluesky creator posts into the Part 3 handoff inputs.

This is a reproducible, resumable collector for the Spend It Right public-data
handoff. It uses only the unauthenticated public Bluesky AppView XRPC
endpoints (https://api.bsky.app/xrpc/), caches raw API responses under
DATA/private/bsky_cache/, and writes:

    DATA/data/posts.parquet      (creator_id, date, text, views, followers, collected_at)
    DATA/private/review.csv      (creator_id, suggested, keep_remove)

Engagement `views` is the public likeCount on each original post. Follower
counts are a one-time snapshot from app.bsky.actor.getProfile; they are never
used as ML features, only for pricing and the most_followed baseline. Handles
and DIDs are hashed (SHA-256 with an application salt) before writing the
handoff, so only public post text/engagement/date survive into data/.

Usage:
    python DATA/collect_bluesky_handoff.py --stage search
    python DATA/collect_bluesky_handoff.py --stage profiles
    python DATA/collect_bluesky_handoff.py --stage feeds
    python DATA/collect_bluesky_handoff.py --stage build
"""

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from prepare import (  # noqa: E402
    NICHE_TOPICS,
    TEST_START,
    TEST_END,
    TUNE_START,
    TOPIC_WINDOW_DAYS,
    COLLECTION_DATE,
)

BASE = "https://api.bsky.app/xrpc/"
UA = "Mozilla/5.0 (SpendItRight research; public-data handoff)"
CACHE = HERE / "private" / "bsky_cache"
SEARCH_CACHE = CACHE / "search"
PROFILE_CACHE = CACHE / "profiles.json"
FEED_DIR = CACHE / "feeds"
PRIVATE = HERE / "private"
DATA_OUT = HERE / "data"

TARGET_CREATORS = 583
MIN_ORIGINALS = 40
MIN_PRETEST_POSTS = 10          # posts before 2026-07-31 (train-usable history)
MIN_PRETEST_ALLOWED_POSTS = 40  # posts before TEST_START - 7d = 2026-09-25 (C audit pool)
MIN_TUNING_POSTS = 1
MIN_TEST_POSTS = 1
MAX_FEED_PAGES = 8
FEED_STOP_DATE = "2025-10-01T00:00:00Z"
COLLECT_CUTOFF = "2026-12-27T00:00:00Z"  # C's dataset cutoff date

_window_start = (TUNE_START - pd.Timedelta(days=TOPIC_WINDOW_DAYS)).strftime("%Y-%m-%dT00:00:00Z")
_window_end = TUNE_START.strftime("%Y-%m-%dT00:00:00Z")

_lock = threading.Lock()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_get(method, params, retries=4, timeout=30):
    url = BASE + method + "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": UA, "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as err:
            last = err
            if err.code in (429, 500, 502, 503, 504):
                time.sleep(min(30, 2.0 * (2 ** attempt)))
                continue
            raise
        except Exception as err:  # network hiccup: retry with backoff
            last = err
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET {method} failed after {retries} tries: {last!r}")


def safe_name(value):
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:20]


def parse_dt(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def norm_date(value):
    """Normalize any ISO timestamp to one consistent UTC format for pandas parsing."""
    dt = parse_dt(value)
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def search_params(q, limit):
    return {
        "q": q,
        "since": _window_start,
        "until": _window_end,
        "limit": limit,
        "sort": "top",
    }


# --------------------------------------------------------------------------
# Stage 1: discovery searches for every niche topic keyword
# --------------------------------------------------------------------------
def stage_search(max_pages=2):
    SEARCH_CACHE.mkdir(parents=True, exist_ok=True)
    jobs = []
    for topic, words in NICHE_TOPICS.items():
        for word in words:
            jobs.append((topic, word))
    print(f"[search] {len(jobs)} keyword queries across {len(NICHE_TOPICS)} topics", flush=True)

    def run_one(job):
        topic, word = job
        out_path = SEARCH_CACHE / f"{topic}__{re.sub(r'[^a-z0-9]+', '_', word.lower())}.json"
        if out_path.exists():
            try:
                cached = json.loads(out_path.read_text(encoding="utf-8"))
                if cached.get("posts") is not None:
                    return topic, word, len(cached["posts"]), "cached"
            except Exception:
                pass
        posts = []
        cursor = None
        try:
            for page in range(max_pages):
                params = search_params(word, 100)
                if cursor:
                    params["cursor"] = cursor
                data = http_get("app.bsky.feed.searchPosts", params)
                batch = data.get("posts", [])
                posts.extend(batch)
                cursor = data.get("cursor")
                if not cursor or len(batch) < 100:
                    break
                time.sleep(0.15)
        except Exception as err:
            if not posts:
                return topic, word, 0, f"ERR {err!r}"
        slim = []
        for p in posts:
            rec = p.get("record") or {}
            author = p.get("author") or {}
            if not author.get("did") or not rec.get("createdAt"):
                continue
            slim.append(
                {
                    "uri": p.get("uri"),
                    "did": author.get("did"),
                    "createdAt": rec.get("createdAt"),
                    "text": rec.get("text") or "",
                    "likeCount": int(p.get("likeCount") or 0),
                    "topic_query": topic,
                }
            )
        out_path.write_text(json.dumps({"topic": topic, "word": word, "posts": slim}), encoding="utf-8")
        return topic, word, len(slim), "ok"

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(run_one, j) for j in jobs]
        done = 0
        for fut in as_completed(futs):
            done += 1
            topic, word, n, status = fut.result()
            if status.startswith("ERR") or n == 0:
                print(f"  [{done}/{len(jobs)}] {topic}/{word}: {n} {status}", flush=True)
            elif done % 20 == 0:
                print(f"  [{done}/{len(jobs)}] {topic}/{word}: {n} {status}", flush=True)
    print(f"[search] done in {time.time() - t0:.1f}s", flush=True)


# --------------------------------------------------------------------------
# Helpers to load discovery posts
# --------------------------------------------------------------------------
def load_seed_posts():
    """Return list of seed posts and dict did -> set(topic_query)."""
    posts = {}
    did_topics = {}
    if not SEARCH_CACHE.exists():
        return [], {}
    for path in sorted(SEARCH_CACHE.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for p in data.get("posts", []):
            uri = p.get("uri")
            did = p.get("did")
            if not uri or not did:
                continue
            if uri not in posts:
                posts[uri] = p
            else:
                posts[uri].setdefault("topic_query", p.get("topic_query"))
            did_topics.setdefault(did, set()).add(p.get("topic_query"))
    return list(posts.values()), did_topics


def key_count(did):
    return hashlib.sha256(did.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Stage 2: profile snapshot for candidate authors
# --------------------------------------------------------------------------
def stage_profiles():
    seeds, did_topics = load_seed_posts()
    candidates = sorted(did_topics.keys())
    print(f"[profiles] {len(candidates)} candidate authors from {len(seeds)} seed posts", flush=True)
    cache = {}
    if PROFILE_CACHE.exists():
        cache = json.loads(PROFILE_CACHE.read_text(encoding="utf-8"))
    todo = [did for did in candidates if did not in cache]
    print(f"[profiles] {len(todo)} profiles to fetch", flush=True)
    if not todo:
        return cache

    def fetch(did):
        try:
            prof = http_get("app.bsky.actor.getProfile", {"actor": did})
            return did, {
                "did": did,
                "handle": prof.get("handle") or "",
                "displayName": prof.get("displayName") or "",
                "followersCount": int(prof.get("followersCount") or 0),
                "postsCount": int(prof.get("postsCount") or 0),
                "createdAt": prof.get("createdAt"),
            }
        except Exception as err:
            return did, {"did": did, "error": repr(err)}

    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch, did) for did in todo]
        for fut in as_completed(futs):
            did, info = fut.result()
            done += 1
            if "error" not in info:
                cache[did] = info
            if done % 200 == 0:
                with _lock:
                    PROFILE_CACHE.write_text(json.dumps(cache), encoding="utf-8")
                print(f"  [profiles] {done}/{len(todo)} in {time.time() - t0:.1f}s", flush=True)
    PROFILE_CACHE.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    print(f"[profiles] cached {len(cache)} profiles in {time.time() - t0:.1f}s", flush=True)
    return cache


# --------------------------------------------------------------------------
# Stage 3: author feeds
# --------------------------------------------------------------------------
def feed_path(did):
    return FEED_DIR / f"{safe_name(did)}.json"


def fetch_feed_for(did, max_pages=MAX_FEED_PAGES):
    """Fetch original (non-reply, non-repost) posts for a DID, cached.

    Pages back newest-first until we reach FEED_STOP_DATE (2025-10-01, the
    earliest date needed for training) or run out of pages/cursor.
    """
    FEED_DIR.mkdir(parents=True, exist_ok=True)
    path = feed_path(did)
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and "posts" in cached:
                return cached["posts"], "cached"
        except Exception:
            pass
    originals = {}
    cursor = None
    stop_dt = parse_dt(FEED_STOP_DATE)
    cutoff_dt = parse_dt(COLLECT_CUTOFF)
    for page in range(max_pages):
        params = {"actor": did, "limit": 100, "filter": "posts_no_replies"}
        if cursor:
            params["cursor"] = cursor
        try:
            data = http_get("app.bsky.feed.getAuthorFeed", params)
        except Exception:
            break
        items = data.get("feed", [])
        if not items:
            break
        for it in items:
            if "reason" in it:
                continue
            post = it.get("post") or {}
            rec = post.get("record") or {}
            if "reply" in rec:
                continue
            uri = post.get("uri")
            created = rec.get("createdAt")
            dt = parse_dt(created)
            if not uri or dt is None or dt >= cutoff_dt:
                continue
            originals[uri] = {
                "uri": uri,
                "createdAt": created,
                "text": rec.get("text") or "",
                "views": int(post.get("likeCount") or 0),
            }
        cursor = data.get("cursor")
        if not cursor:
            break
        if originals:
            earliest = min(parse_dt(p["createdAt"]) for p in originals.values())
            if earliest < stop_dt:
                break
        time.sleep(0.05)
    posts = sorted(originals.values(), key=lambda x: x["createdAt"])
    path.write_text(json.dumps({"did": did, "posts": posts}), encoding="utf-8")
    return posts, "ok"


def feed_stats(posts):
    tune_start = TUNE_START.strftime("%Y-%m-%d")
    test_start = TEST_START.strftime("%Y-%m-%d")
    test_end = TEST_END.strftime("%Y-%m-%d")
    pre_test_cutoff = (TEST_START - pd.Timedelta(days=7)).strftime("%Y-%m-%d")   # 2026-09-25
    train_guard_cutoff = (TUNE_START - pd.Timedelta(days=7)).strftime("%Y-%m-%d")  # 2026-07-31
    n_tuning = sum(1 for p in posts if tune_start <= p["createdAt"][:10] < test_start)
    n_test = sum(1 for p in posts if test_start <= p["createdAt"][:10] < test_end)
    n_pre_test = sum(1 for p in posts if p["createdAt"][:10] < pre_test_cutoff)
    n_pretest = sum(1 for p in posts if p["createdAt"][:10] < train_guard_cutoff)
    n_train = sum(1 for p in posts if p["createdAt"][:10] < tune_start)
    months = len({p["createdAt"][:7] for p in posts})
    likes = [p["views"] for p in posts]
    return {
        "n_originals": len(posts),
        "n_tuning": n_tuning,
        "n_test": n_test,
        "n_pre_test": n_pre_test,
        "n_pretest": n_pretest,
        "n_train": n_train,
        "months": months,
        "max_like": max(likes) if likes else 0,
    }


def is_valid_feed(st):
    return (
        st["n_originals"] >= MIN_ORIGINALS
        and st["n_pretest"] >= MIN_PRETEST_POSTS
        and st["n_pre_test"] >= MIN_PRETEST_ALLOWED_POSTS
        and st["n_tuning"] >= MIN_TUNING_POSTS
        and st["n_test"] >= MIN_TEST_POSTS
    )


def band_of(followers):
    if followers < 10_000:
        return "under_10k"
    if followers < 50_000:
        return "10k_50k"
    if followers < 250_000:
        return "50k_250k"
    if followers < 1_000_000:
        return "250k_1m"
    return "1m_plus"


def class_key(did, profiles):
    info = profiles.get(did, {})
    followers = info.get("followersCount", 0)
    band = band_of(followers)
    order = {"1m_plus": 0, "250k_1m": 1, "50k_250k": 2, "10k_50k": 3, "under_10k": 4}
    return order.get(band, 5)


def stage_feeds(max_candidates=1600):
    import re  # local for search cache names only

    seeds, did_topics = load_seed_posts()
    profiles = json.loads(PROFILE_CACHE.read_text(encoding="utf-8")) if PROFILE_CACHE.exists() else {}
    if not profiles:
        raise SystemExit("Run --stage profiles first")

    # seed count per author, and per-topic seed coverage
    seed_by_did = {}
    for p in seeds:
        seed_by_did.setdefault(p["did"], []).append(p)

    def pc_bucket(pc):
        # Author-feed pagination reaches 2025-10-01 within 8 pages for
        # moderate-volume accounts, while very high-volume accounts (pc>=1500)
        # exhaust 8 pages long before the training window starts.
        if 120 <= pc < 1500:
            return 0
        if 1500 <= pc < 2500:
            return 1
        if 80 <= pc < 120:
            return 2
        if 2500 <= pc < 4000:
            return 3
        if 40 <= pc < 80:
            return 4
        return 5

    candidates = []
    for did, topics in did_topics.items():
        info = profiles.get(did)
        if not info or "error" in info:
            continue
        if info.get("postsCount", 0) < MIN_ORIGINALS:
            continue
        import math
        pc = max(1, int(info.get("postsCount", 0)))
        candidates.append(
            (
                pc_bucket(pc),
                -min(len(topics), 4),
                -seed_by_did.get(did, []).__len__(),
                abs(math.log(pc / 450.0)),
                did,
            )
        )
    candidates.sort()
    print(f"[feeds] {len(candidates)} candidates passing postsCount>={MIN_ORIGINALS}", flush=True)

    # We want a valid pool with all five price bands represented. Feed fetch
    # order interleaves bands so availability in every band is known early.
    band_order = {}
    for item in candidates:
        did = item[-1]
        b = band_of(profiles[did]["followersCount"])
        band_order.setdefault(b, []).append(item)

    ordered = []
    # quotas are discovery targets, not final selection; grab extra for failures
    targets = {"1m_plus": 50, "250k_1m": 80, "50k_250k": 100, "10k_50k": 200, "under_10k": 1500}
    pos = {b: 0 for b in band_order}
    while len(ordered) < max_candidates:
        added = False
        for b, target in targets.items():
            lst = band_order.get(b, [])
            if pos.get(b, 0) < min(len(lst), target) and len(ordered) < max_candidates:
                ordered.append(lst[pos[b]])
                pos[b] = pos.get(b, 0) + 1
                added = True
        if not added:
            break

    # cached feeds first
    FEED_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    todo = []
    for item in ordered:
        did = item[-1]
        p = feed_path(did)
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                results[did] = d.get("posts", [])
            except Exception:
                todo.append(did)
        else:
            todo.append(did)

    print(f"[feeds] {len(ordered)} planned, {len(results)} cached, {len(todo)} to fetch", flush=True)
    t0 = time.time()
    done = 0

    def fetch(did):
        try:
            posts, _ = fetch_feed_for(did)
            return did, posts, None
        except Exception as err:
            return did, [], repr(err)

    valid_count = 0
    for path in FEED_DIR.glob("*.json"):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        posts = d.get("posts") or []
        if len(posts) >= MIN_ORIGINALS and is_valid_feed(feed_stats(posts)):
            valid_count += 1
    if valid_count:
        print(f"[feeds] cached valid pool already has {valid_count} creators", flush=True)
    if valid_count >= 720:
        print(f"[feeds] early stop: valid pool {valid_count} already reached", flush=True)
        return
    workers = int(os.environ.get("BSKY_WORKERS", "20"))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(fetch, did) for did in todo]
        for fut in as_completed(futs):
            did, posts, err = fut.result()
            done += 1
            results[did] = posts
            if len(posts) >= MIN_ORIGINALS and is_valid_feed(feed_stats(posts)):
                valid_count += 1
            if done % 100 == 0:
                print(f"  [feeds] {done}/{len(todo)} fetched, valid={valid_count}, {time.time() - t0:.1f}s", flush=True)
            if valid_count >= 720:
                for f in futs:
                    f.cancel()
                print(f"  [feeds] early stop: valid pool {valid_count} reached at {done} fetched", flush=True)
                break
    print(f"[feeds] fetched {done} in {time.time() - t0:.1f}s (valid={valid_count})", flush=True)


# --------------------------------------------------------------------------
# Stage 4: select 583 creators and write handoff inputs
# --------------------------------------------------------------------------
SALT = b"spend-it-right-public-handoff-v1"


def creator_hash(did):
    return hashlib.sha256(SALT + did.encode("utf-8")).hexdigest()


def stage_build(target=TARGET_CREATORS):
    seeds, did_topics = load_seed_posts()
    profiles = json.loads(PROFILE_CACHE.read_text(encoding="utf-8")) if PROFILE_CACHE.exists() else {}
    if not FEED_DIR.exists():
        raise SystemExit("No feeds fetched yet")

    feeds = {}
    for path in FEED_DIR.glob("*.json"):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        did = d.get("did")
        posts = d.get("posts") or []
        if did and did in profiles and len(posts) >= MIN_ORIGINALS:
            feeds[did] = posts

    valid = {}
    seed_counts = {}
    for p in seeds:
        seed_counts[p["did"]] = seed_counts.get(p["did"], 0) + 1
    for did, posts in feeds.items():
        st = feed_stats(posts)
        if not is_valid_feed(st):
            continue
        info = profiles[did]
        valid[did] = {
            "did": did,
            "band": band_of(info["followersCount"]),
            "followers": int(info["followersCount"]),
            "n_originals": st["n_originals"],
            "n_pretest": st["n_pretest"],
            "n_pre_test": st["n_pre_test"],
            "n_train": st["n_train"],
            "n_tuning": st["n_tuning"],
            "n_test": st["n_test"],
            "months": st["months"],
            "topics_hit": len(did_topics.get(did, set())),
            "seed_posts": seed_counts.get(did, 0),
        }
    print(f"[build] valid creators: {len(valid)} (>= {MIN_ORIGINALS} originals, tuning/test present)", flush=True)
    from collections import Counter

    print("[build] band availability:", dict(Counter(v["band"] for v in valid.values())), flush=True)

    # Seed posts keyed by did for guaranteed topic coverage.
    topic_to_dids = {}
    for p in seeds:
        if p["did"] in valid:
            topic_to_dids.setdefault(p["topic_query"], {}).setdefault(p["did"], 0)
            topic_to_dids[p["topic_query"]][p["did"]] += 1

    # Selection: ensure every topic has >= 12 seed-linked posts among selected
    # creators (when possible), then balance follower bands, then fill by data.
    selected = set()
    band_rank = {"1m_plus": 0, "250k_1m": 1, "50k_250k": 2, "10k_50k": 3, "under_10k": 4}

    def add(did):
        selected.add(did)

    # 1) topic coverage if search returns enough matching seed posts.
    for topic in NICHE_TOPICS:
        cand = topic_to_dids.get(topic, {})
        cur = sum(
            n
            for did, n in cand.items()
            if did in selected
        )
        if cur < 12:
            for did in sorted(cand, key=lambda d: (-cand[d], -valid[d]["n_originals"])):
                if did in selected:
                    continue
                add(did)
                cur += cand[did]
                if cur >= 12 or len(selected) >= target:
                    break

    # 2) round-robin across bands for the rest.
    by_band = {}
    for did, info in valid.items():
        by_band.setdefault(info["band"], []).append(did)
    for b in by_band:
        by_band[b].sort(
            key=lambda d: (
                -min(valid[d]["n_train"], 300),
                -min(valid[d]["n_pretest"], 150),
                -min(valid[d]["n_test"], 30),
                -valid[d]["topics_hit"],
                -valid[d]["n_originals"],
                d,
            )
        )
    band_cycle = ["1m_plus", "250k_1m", "50k_250k", "10k_50k", "under_10k"]
    # keep a soft cap on 1m+ / 250k-1m so single mega accounts do not crowd out
    # creators with rich per-creator histories; they remain eligible for plan use.
    caps = {"1m_plus": 20, "250k_1m": 120, "50k_250k": 180, "10k_50k": 240, "under_10k": 600}
    band_taken = Counter(valid[d]["band"] for d in selected)
    idx = {b: 0 for b in by_band}
    while len(selected) < target:
        progressed = False
        for b in band_cycle:
            if len(selected) >= target:
                break
            lst = by_band.get(b, [])
            while idx.get(b, 0) < len(lst) and lst[idx[b]] in selected:
                idx[b] += 1
            if idx.get(b, 0) >= len(lst):
                continue
            if band_taken[b] >= caps[b]:
                # skip capped band for now but allow fill later if short
                continue
            did = lst[idx[b]]
            idx[b] += 1
            add(did)
            band_taken[b] += 1
            progressed = True
        if not progressed:
            # fill from any remaining sorted by n_originals
            remaining = sorted(
                (d for d in valid if d not in selected),
                key=lambda d: (-valid[d]["n_originals"], -valid[d]["topics_hit"], d),
            )
            for did in remaining[: target - len(selected)]:
                add(did)
                band_taken[valid[did]["band"]] += 1
            break

    print(f"[build] selected {len(selected)} creators", flush=True)
    print("[build] selected bands:", dict(Counter(valid[d]["band"] for d in selected)), flush=True)

    # 3) write raw handoff frames. Merge author-feed originals with discovery
    #    seed posts so every topic's window evidence is complete.
    collected_at = now_iso()
    rows = []
    by_did = {}
    for did in sorted(selected):
        by_did[did] = valid[did]
    # seed posts by did
    seed_by_did = {}
    for p in seeds:
        if p["did"] in selected:
            seed_by_did.setdefault(p["did"], {})[p["uri"]] = p

    for did in sorted(selected):
        cid = creator_hash(did)
        followers = valid[did]["followers"]
        seen = set()
        merged = []
        for p in feeds[did]:
            if p["uri"] in seen:
                continue
            seen.add(p["uri"])
            dnorm = norm_date(p["createdAt"])
            if dnorm is None:
                continue
            merged.append(
                {
                    "creator_id": cid,
                    "date": dnorm,
                    "text": p.get("text") or "",
                    "views": int(p.get("views") or 0),
                    "followers": int(followers),
                    "collected_at": collected_at,
                }
            )
        for uri, p in seed_by_did.get(did, {}).items():
            if uri in seen:
                continue
            # only include seed posts inside the cutoff and valid dates
            dt = parse_dt(p.get("createdAt"))
            if dt is None or dt >= parse_dt(COLLECT_CUTOFF):
                continue
            seen.add(uri)
            merged.append(
                {
                    "creator_id": cid,
                    "date": norm_date(p["createdAt"]),
                    "text": p.get("text") or "",
                    "views": int(p.get("likeCount") or 0),
                    "followers": int(followers),
                    "collected_at": collected_at,
                }
            )
        rows.extend(merged)

    frame = pd.DataFrame(rows, columns=["creator_id", "date", "text", "views", "followers", "collected_at"])
    frame = frame.sort_values(["creator_id", "date", "text", "views"], kind="mergesort").reset_index(drop=True)

    DATA_OUT.mkdir(parents=True, exist_ok=True)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(DATA_OUT / "posts.parquet", index=False)

    creators = pd.DataFrame(
        [{"creator_id": creator_hash(did), "suggested": "keep", "keep_remove": "keep"} for did in sorted(selected)]
    )
    creators.to_csv(PRIVATE / "review.csv", index=False)

    # Private provenance mapping (never enters data/).
    mapping = {
        creator_hash(did): {
            "did": did,
            "handle": profiles.get(did, {}).get("handle", ""),
            "followers": valid[did]["followers"],
            "band": valid[did]["band"],
            "n_originals": valid[did]["n_originals"],
            "n_tuning": valid[did]["n_tuning"],
            "n_test": valid[did]["n_test"],
            "topics_hit": valid[did]["topics_hit"],
        }
        for did in sorted(selected)
    }
    (PRIVATE / "selected_creators.json").write_text(json.dumps(mapping, indent=1), encoding="utf-8")

    summary = {
        "collected_at": collected_at,
        "cutoff": COLLECT_CUTOFF,
        "target_creators": target,
        "selected_creators": len(selected),
        "posts": int(len(frame)),
        "bands": dict(Counter(valid[d]["band"] for d in selected)),
        "n_topic_queries": len(NICHE_TOPICS),
        "api": "Bluesky public AppView (api.bsky.app xrpc, unauthenticated)",
        "engagement_definition": "likeCount on original posts",
    }
    (PRIVATE / "collection_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=["all", "search", "profiles", "feeds", "build"],
        default="all",
    )
    parser.add_argument("--max-candidates", type=int, default=1600)
    parser.add_argument("--target", type=int, default=TARGET_CREATORS)
    args = parser.parse_args()
    if args.stage in ("all", "search"):
        stage_search()
    if args.stage in ("all", "profiles"):
        stage_profiles()
    if args.stage in ("all", "feeds"):
        stage_feeds(max_candidates=args.max_candidates)
    if args.stage in ("all", "build"):
        stage_build(target=args.target)


if __name__ == "__main__":
    main()
