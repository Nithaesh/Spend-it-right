"""Collect public YouTube data with the official YouTube Data API v3."""

import csv
import json
import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path

import pandas as pd
import requests

from privacy import (
    DEFAULT_ID_FILE,
    hash_channel_id,
    load_id_map,
    parse_iso_utc,
    require_env,
    save_id_map,
    to_iso_utc,
    utc_now,
)

API_URL = "https://www.googleapis.com/youtube/v3/"

# Search words are grouped by topic, then mixed so each daily slice covers
# every topic. Only 96 search.list calls run per day (limit: 100 per day).
TOPIC_SEARCH_WORDS = {
    "skincare": [
        "skincare", "skincare routine", "skin care tips", "moisturizer",
        "face wash", "serum", "vitamin C serum", "retinol", "niacinamide",
        "acne skincare", "pigmentation", "dark spots", "glowing skin",
        "glass skin", "night skincare routine", "salicylic acid",
        "hyaluronic acid", "summer skincare", "winter skincare",
        "monsoon skincare", "skin barrier care",
    ],
    "sunscreen": [
        "sunscreen", "sunblock", "SPF", "SPF 50", "sunscreen review",
        "sunscreen for oily skin", "sunscreen for dry skin",
        "water resistant sunscreen", "sun protection",
        "sunscreen for acne prone skin", "sunscreen no white cast",
        "sunscreen under makeup", "sunscreen for Indian skin",
        "sunscreen for men", "sunscreen for sensitive skin",
        "mineral sunscreen", "sunscreen stick", "sunscreen spray",
        "sunscreen for combination skin", "reef safe sunscreen",
        "tinted sunscreen",
    ],
    "beauty": [
        "beauty", "beauty tips", "beauty hacks", "beauty products",
        "beauty review", "beauty influencer", "hair care", "hair fall",
        "hair oil", "haircare routine", "hair care tips", "hair mask",
        "hair growth tips", "natural hair care", "skin and hair care",
        "body care routine", "body skincare", "lip care", "beauty routine",
    ],
    "makeup": [
        "makeup", "makeup tutorial", "makeup artist", "bridal makeup",
        "lipstick", "foundation", "concealer", "eyeshadow", "kajal",
        "eyeliner", "makeup haul", "makeup review", "affordable makeup",
        "makeup products", "sweat proof makeup", "everyday makeup",
        "no makeup makeup look", "makeup for beginners", "eye makeup",
        "setting spray",
    ],
    "outdoor": [
        "outdoor", "outdoor skincare", "outdoor activities",
        "outdoor adventure", "camping", "camping India",
        "camping essentials", "bonfire cooking", "picnic", "beach day",
        "beach skincare", "beach essentials", "cycling outdoors",
        "kayaking", "rock climbing", "fishing", "outdoor cooking",
        "outdoor gear", "terrace garden",
    ],
    "hiking": [
        "hiking", "hiking India", "hiking for beginners", "hiking tips",
        "mountain hiking", "trekking", "trekking India",
        "trekking for beginners", "backpacking", "backpacking India",
        "trail running", "nature walk", "summit climb",
        "camping and hiking", "hiking gear", "hiking shoes",
        "hiking trail", "himalayan trek", "western ghats trek",
    ],
    "travel": [
        "travel", "travel vlog", "travel skincare", "travel essentials",
        "budget travel", "solo travel", "travel India", "India travel vlog",
        "travel packing", "travel tips", "beach travel", "mountain travel",
        "road trip India", "backpacking travel", "family travel",
        "weekend getaway", "travel routine", "travel beauty",
        "travel sunscreen", "travel hacks",
    ],
    "wellness": [
        "wellness", "wellness tips", "healthy lifestyle", "healthy habits",
        "self care", "self care routine", "morning routine", "mindfulness",
        "meditation", "yoga", "yoga for beginners", "ayurveda",
        "ayurvedic lifestyle", "nutrition tips", "healthy eating",
        "hydration tips", "sleep routine", "stress relief",
        "skincare and wellness", "wellness vlog",
    ],
    "fitness": [
        "fitness", "fitness tips", "fitness routine", "home workout",
        "workout for beginners", "gym workout", "gym tips", "weight loss",
        "weight loss tips", "fat loss", "muscle building", "cardio workout",
        "strength training", "pilates", "zumba", "dance workout",
        "fitness India", "Indian fitness", "fitness vlog",
        "workout motivation",
    ],
    "lifestyle": [
        "lifestyle", "lifestyle vlog", "daily lifestyle", "daily routine",
        "day in my life", "simple living", "minimal lifestyle",
        "productive day", "habit tracker", "healthy routine",
        "morning skincare", "night routine", "weekend vlog",
        "home lifestyle", "Indian lifestyle", "desi lifestyle",
        "lifestyle tips", "self improvement", "personal growth",
        "skincare and lifestyle",
    ],
    "indian_hinglish": [
        "Indian skincare", "Indian skincare routine", "Indian makeup",
        "Indian makeup artist", "Indian beauty", "desi skincare",
        "desi beauty", "desi makeup", "desi nuskhe", "gharelu nuskhe",
        "skincare in Hindi", "sunscreen kaise lagaye",
        "sunscreen kaise lagate hain", "skin care kaise kare",
        "chehre ki dekhbhal", "makeup kaise kare",
        "makeup tutorial in Hindi", "bridal makeup in Hindi",
        "beauty tips in Hindi", "multani mitti", "ubtan", "besan face pack",
        "ayurvedic skincare", "garmi mein skincare",
        "face pack kaise banaye", "hiking in Hindi", "travel kaise kare",
        "fitness kaise kare", "weight loss kaise kare",
        "healthy lifestyle in Hindi", "yoga in Hindi", "workout in Hindi",
        "lifestyle in Hindi", "gym kaise kare", "ghar par workout",
        "sunscreen kaise chune", "Indian hair care", "desi hair care",
        "ayurvedic beauty tips", "Indian wellness", "Indian travel",
        "Hindi skincare tips", "Hindi fitness tips", "desi fitness tips",
        "Indian skincare tips", "desi makeup tutorial", "Hindi workout tips",
        "gharelu beauty tips", "Indian makeup tutorial",
        "desi skincare routine",
    ],
}


def mix_topic_words(groups):
    """Take one word from each topic in turn so every slice has all topics."""
    words = []
    longest = max((len(group) for group in groups), default=0)
    for index in range(longest):
        for group in groups:
            if index < len(group):
                words.append(group[index])
    return words


SEARCH_WORDS = mix_topic_words(TOPIC_SEARCH_WORDS.values())
SEARCH_WORDS_PER_RUN = 96

# These broad topic words decide the review suggestion (keep/remove/unsure).
TOPIC_MATCH_WORDS = [
    "skincare", "skin care", "skin", "sunscreen", "sun screen", "sunblock",
    "sun block", "spf", "sun protection", "beauty", "makeup", "cosmetic",
    "cosmetics", "hair care", "haircare", "hair fall", "hair oil", "hair mask",
    "acne", "serum", "moisturizer", "retinol", "face wash", "outdoor",
    "camping", "hiking", "trekking", "backpacking", "trail", "travel", "trip",
    "wellness", "healthy", "health", "self care", "yoga", "meditation",
    "ayurveda", "nutrition", "fitness", "workout", "gym", "weight loss",
    "fat loss", "exercise", "lifestyle", "daily routine", "morning routine",
    "multani mitti", "ubtan", "besan", "ayurvedic", "gharelu", "desi",
    "hindi", "garmi", "monsoon",
]
TOPIC_PATTERN = re.compile(
    r"(?<![a-z])(?:"
    + "|".join(
        re.escape(word.casefold())
        for word in sorted(set(TOPIC_MATCH_WORDS), key=len, reverse=True)
    )
    + r")(?![a-z])"
)
SUNSCREEN_TERMS = ("sunscreen", "sun screen", "sunblock", "sun block", "spf")

# Quota: search.list has its own 100 calls/day bucket.
# All other calls below cost 1 unit each from the 10,000 unit daily pool.
MAX_CHANNELS = 1875
DAYS_BACK = 450
SPAN_DAYS = 365
RECENT_DAYS = 28
MIN_VIDEOS = 40
MIN_RECENT_VIDEOS = 3

PAGE_SIZE = 50
# 20 pages per channel is the upload scan limit.
MAX_UPLOAD_PAGES = 20

# Temporary errors are retried a limited number of times.
MAX_ATTEMPTS = 4
RETRY_BASE_SECONDS = 2
QUOTA_ERROR_PREFIX = "quota_exhausted:"
QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded"}
TEMPORARY_STATUSES = {408, 429, 500, 502, 503, 504}
TEMPORARY_REASONS = {
    "rateLimitExceeded",
    "userRateLimitExceeded",
    "backendError",
    "internalError",
}

DATA_FILE = Path("data") / "posts.parquet"
PRIVATE_FILE = DEFAULT_ID_FILE
REVIEW_FILE = Path("private") / "review.csv"
ERROR_LOG_FILE = Path("private") / "error_log.json"
SEARCH_ROTATION_FILE = Path("private") / "search_rotation.json"
REVIEW_COLUMNS = [
    "creator_id",
    "channel_name",
    "description",
    "title_1",
    "title_2",
    "suggested",
    "reason",
    "keep_remove",
]
REVIEW_SORT_ORDER = {"unsure": 0, "remove": 1, "keep": 2}
VALID_DECISIONS = {"keep", "remove", "unsure"}

POST_COLUMNS = [
    "platform",
    "creator_id",
    "date",
    "text",
    "views",
    "likes",
    "followers",
    "collected_at",
]
COUNT_COLUMNS = ["views", "likes", "followers"]
SUBSCRIBER_BANDS = ["<10k", "10k-49,999", "50k-249,999", "250k-999,999", "1M+"]


def is_quota_error(error):
    """Return True when an API error means the daily quota is exhausted."""
    return bool(getattr(error, "quota", False)) or str(error).startswith(QUOTA_ERROR_PREFIX)


def is_temporary_error(error):
    """Return True when an API error is worth retrying."""
    return bool(getattr(error, "temporary", False))


def add_error_count(error_counts, method, status, reason):
    """Add one API error to a summary keyed by method, status and reason."""
    if error_counts is None:
        return
    key = (str(method), int(status), str(reason))
    error_counts[key] = error_counts.get(key, 0) + 1


def merge_error_counts(total, extra):
    """Return a new summary with two error-count summaries added together."""
    merged = dict(total)
    for key, count in extra.items():
        merged[key] = merged.get(key, 0) + count
    return merged


def load_error_counts(error_log_file=None):
    """Read the private error summary as (method, status, reason) -> count."""
    path = ERROR_LOG_FILE if error_log_file is None else Path(error_log_file)
    if not path.exists():
        return {}
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RuntimeError("Could not read the private error log.") from None
    if not isinstance(items, list):
        raise RuntimeError("The private error log has an unexpected format.")
    counts = {}
    for item in items:
        try:
            key = (str(item["method"]), int(item["status"]), str(item["reason"]))
            count = int(item["count"])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError("The private error log has an unexpected format.") from None
        if count > 0:
            counts[key] = counts.get(key, 0) + count
    return counts


def save_error_counts(error_counts, error_log_file=None):
    """Write the private error summary without leaving a half-written file."""
    path = ERROR_LOG_FILE if error_log_file is None else Path(error_log_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    items = [
        {"method": method, "status": status, "reason": reason, "count": count}
        for (method, status, reason), count in sorted(error_counts.items())
        if count > 0
    ]
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
    os.replace(temp_path, path)


def format_error_counts(error_counts):
    """Format earlier errors by method, status and reason. Counts only."""
    if not error_counts:
        return "Earlier errors: 0"
    lines = ["Earlier errors:"]
    for (method, status, reason), count in sorted(error_counts.items()):
        lines.append(f"method={method} status={status} reason={reason} count={count}")
    return "\n".join(lines)


def make_api_error(endpoint, status, reason, temporary=False):
    """Build a safe API error whose message never includes URLs or keys."""
    quota = reason in QUOTA_REASONS
    if quota:
        message = f"{QUOTA_ERROR_PREFIX}{endpoint}"
    else:
        message = f"YouTube API request failed for {endpoint}: HTTP {status} ({reason})."
    error = RuntimeError(message)
    error.method = endpoint
    error.status = status
    error.reason = reason
    error.quota = quota
    error.temporary = bool(temporary and not quota)
    return error


def make_network_error(endpoint, reason):
    """Build a safe temporary error for a timeout or connection problem."""
    error = RuntimeError(f"YouTube API request failed for {endpoint} (network error).")
    error.method = endpoint
    error.status = 0
    error.reason = reason
    error.quota = False
    error.temporary = True
    return error


def retry_wait(attempt):
    """Wait a little longer before each retry (2s, 4s, 8s)."""
    time.sleep(RETRY_BASE_SECONDS * (2 ** (attempt - 1)))


def api_get(endpoint, params, api_key, error_counts=None):
    """Call one official API endpoint. Retry temporary errors with a limit."""
    query = dict(params)
    query["key"] = api_key
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = requests.get(API_URL + endpoint, params=query, timeout=30)
        except requests.RequestException as error:
            reason = "timeout" if isinstance(error, requests.Timeout) else "networkError"
            api_error = make_network_error(endpoint, reason)
            add_error_count(error_counts, endpoint, 0, reason)
            if attempt < MAX_ATTEMPTS:
                retry_wait(attempt)
                continue
            raise api_error from None

        if response.ok:
            try:
                return response.json()
            except ValueError:
                add_error_count(error_counts, endpoint, response.status_code, "invalidJson")
                raise RuntimeError(f"YouTube API returned invalid JSON for {endpoint}.") from None

        status = response.status_code
        reason = "unknown"
        try:
            body = response.json()
            errors = body.get("error", {}).get("errors", [])
            if errors:
                reason = errors[0].get("reason", "unknown")
        except (ValueError, AttributeError):
            pass

        quota = reason in QUOTA_REASONS
        temporary = (not quota) and (
            status in TEMPORARY_STATUSES or reason in TEMPORARY_REASONS
        )
        api_error = make_api_error(endpoint, status, reason, temporary)
        if not quota:
            add_error_count(error_counts, endpoint, status, reason)
        if quota or not temporary or attempt == MAX_ATTEMPTS:
            raise api_error from None
        retry_wait(attempt)


def parse_count(value):
    """Turn an API count string into an integer, keeping missing values empty."""
    if value is None or (isinstance(value, str) and value == ""):
        return pd.NA
    try:
        return int(value)
    except (TypeError, ValueError):
        return pd.NA


def select_search_words(rotation=0, count=SEARCH_WORDS_PER_RUN):
    """Take a wrapping slice of the topic pool for one day's search calls."""
    if not SEARCH_WORDS:
        return []
    count = max(0, min(int(count), len(SEARCH_WORDS)))
    start = int(rotation) % len(SEARCH_WORDS)
    return [SEARCH_WORDS[(start + offset) % len(SEARCH_WORDS)] for offset in range(count)]


def next_search_rotation(rotation, used_count):
    """Return the next starting point after one day's search slice."""
    if not SEARCH_WORDS:
        return 0
    return (int(rotation) + int(used_count)) % len(SEARCH_WORDS)


def load_search_rotation(rotation_file=None):
    """Read the private search rotation index. Missing file means start at 0."""
    path = SEARCH_ROTATION_FILE if rotation_file is None else Path(rotation_file)
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RuntimeError("Could not read the search rotation file.") from None
    value = data.get("next_index") if isinstance(data, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError("The search rotation file has an unexpected format.")
    return value % len(SEARCH_WORDS)


def save_search_rotation(rotation, rotation_file=None):
    """Write the private search rotation index without a half-written file."""
    path = SEARCH_ROTATION_FILE if rotation_file is None else Path(rotation_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    value = int(rotation) % len(SEARCH_WORDS)
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(json.dumps({"next_index": value}, indent=2) + "\n", encoding="utf-8")
    os.replace(temp_path, path)


def search_channel_lists(api_key, error_counts=None, search_words=None):
    """Search each chosen keyword once. Return channel lists, quota flag and errors."""
    words = select_search_words(0) if search_words is None else list(search_words)
    channel_lists = []
    errors = 0
    for keyword in words:
        try:
            data = api_get(
                "search",
                {
                    "part": "snippet",
                    "q": keyword,
                    "type": "channel",
                    "maxResults": PAGE_SIZE,
                },
                api_key,
                error_counts,
            )
        except RuntimeError as error:
            if is_quota_error(error):
                return channel_lists, True, errors
            if is_temporary_error(error):
                errors += 1
                continue
            raise

        channel_ids = []
        for item in data.get("items", []):
            channel_id = (item.get("id") or {}).get("channelId")
            if channel_id:
                channel_ids.append(channel_id)
        channel_lists.append(channel_ids)
    return channel_lists, False, errors


def pick_channels(channel_lists, limit=None, exclude_ids=None):
    """Take unique, unseen channels round-robin across keywords, up to the limit."""
    if limit is None:
        limit = MAX_CHANNELS
    limit = max(0, min(limit, MAX_CHANNELS))
    exclude = set(exclude_ids or [])
    if limit == 0:
        return []
    picked = []
    seen = set()
    longest = max((len(channel_ids) for channel_ids in channel_lists), default=0)
    for index in range(longest):
        for channel_ids in channel_lists:
            if index >= len(channel_ids):
                continue
            channel_id = channel_ids[index]
            if channel_id in seen or channel_id in exclude:
                continue
            seen.add(channel_id)
            picked.append(channel_id)
            if len(picked) == limit:
                return picked
    return picked


def get_channels(channel_ids, api_key, error_counts=None):
    """Return uploads playlist, followers and name for each channel."""
    results = {}
    unique_ids = list(dict.fromkeys(channel_ids))
    for start in range(0, len(unique_ids), PAGE_SIZE):
        batch = unique_ids[start:start + PAGE_SIZE]
        data = api_get(
            "channels",
            {
                "part": "snippet,contentDetails,statistics",
                "id": ",".join(batch),
                "maxResults": PAGE_SIZE,
            },
            api_key,
            error_counts,
        )
        for item in data.get("items", []):
            channel_id = item.get("id")
            if not channel_id:
                continue
            snippet = item.get("snippet") or {}
            stats = item.get("statistics") or {}
            related = (item.get("contentDetails") or {}).get("relatedPlaylists") or {}
            uploads = related.get("uploads")
            if stats.get("hiddenSubscriberCount"):
                followers = pd.NA
            else:
                followers = parse_count(stats.get("subscriberCount"))
            results[channel_id] = {
                "channel_name": snippet.get("title") or "",
                "description": snippet.get("description") or "",
                "uploads_playlist_id": uploads,
                "followers": followers,
            }
    return results


def get_channel_metadata(channel_ids, api_key, error_counts=None):
    """Look up display names and descriptions only, with one snippet call."""
    metadata = {}
    unique_ids = list(dict.fromkeys(channel_ids))
    for start in range(0, len(unique_ids), PAGE_SIZE):
        batch = unique_ids[start:start + PAGE_SIZE]
        data = api_get(
            "channels",
            {
                "part": "snippet",
                "id": ",".join(batch),
                "maxResults": PAGE_SIZE,
            },
            api_key,
            error_counts,
        )
        for item in data.get("items", []):
            channel_id = item.get("id")
            if not channel_id:
                continue
            snippet = item.get("snippet") or {}
            metadata[channel_id] = {
                "channel_name": snippet.get("title") or "",
                "description": snippet.get("description") or "",
            }
    return metadata


def backfill_channel_metadata(id_map, api_key, error_counts=None):
    """Fill missing names/descriptions. Return (quota_reached, errors, changed)."""
    missing_ids = [
        entry["channel_id"]
        for entry in id_map.values()
        if isinstance(entry, dict)
        and entry.get("channel_id")
        and (not entry.get("channel_name") or "description" not in entry)
    ]
    if not missing_ids:
        return False, 0, False
    try:
        metadata = get_channel_metadata(missing_ids, api_key, error_counts)
    except RuntimeError as error:
        if is_quota_error(error):
            return True, 0, False
        if is_temporary_error(error):
            return False, 1, False
        raise

    changed = False
    for entry in id_map.values():
        if not isinstance(entry, dict) or not entry.get("channel_id"):
            continue
        if entry.get("channel_name") and "description" in entry:
            continue
        details = metadata.get(entry["channel_id"])
        if not details:
            continue
        if not entry.get("channel_name") and details.get("channel_name"):
            entry["channel_name"] = details["channel_name"]
            changed = True
        if "description" not in entry:
            entry["description"] = details.get("description") or ""
            changed = True
    return False, 0, changed


def clean_review_decision(value):
    """Keep an earlier keep/remove/unsure choice, or blank for a new row."""
    text = (value or "").strip().lower()
    if text and text not in VALID_DECISIONS:
        raise RuntimeError("Review keep_remove must be keep, remove, unsure, or blank.")
    return text


def load_review_rows(review_file=None):
    """Read the private review file, keyed by creator_id. Keep choices intact."""
    path = REVIEW_FILE if review_file is None else Path(review_file)
    if not path.exists():
        return {}
    rows = {}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = set(reader.fieldnames or [])
            if not fields:
                return {}
            if "creator_id" not in fields or "keep_remove" not in fields:
                raise RuntimeError("The review file has an unexpected format.")
            for row in reader:
                creator_id = (row.get("creator_id") or "").strip()
                if not creator_id:
                    continue
                rows[creator_id] = {
                    "channel_name": (row.get("channel_name") or "").strip(),
                    "description": row.get("description") or "",
                    "keep_remove": clean_review_decision(row.get("keep_remove")),
                }
    except OSError:
        raise RuntimeError("Could not read the review file.") from None
    return rows


def summarize_posts_by_creator(posts):
    """Get two latest titles and the usable rule result for each creator."""
    summaries = {}
    if posts is None or posts.empty:
        return summaries
    for creator_id, group in posts.groupby("creator_id", sort=False):
        dates = pd.to_datetime(group["date"], utc=True)
        span = dates.max() - dates.min() if len(group) > 1 else pd.Timedelta(0)
        ordered = group.sort_values("date", ascending=False, kind="mergesort")
        titles = []
        for value in ordered["text"]:
            if pd.isna(value):
                continue
            title = " ".join(str(value).split())
            if title and title not in titles:
                titles.append(title)
                if len(titles) == 2:
                    break
        titles += [""] * (2 - len(titles))
        summaries[creator_id] = {
            "title_1": titles[0],
            "title_2": titles[1],
            "video_count": len(group),
            "span_days": int(span.total_seconds() // 86400),
            "usable": len(group) >= MIN_VIDEOS and span >= pd.Timedelta(days=SPAN_DAYS),
        }
    return summaries


def contains_topic_word(text):
    """Return True when text contains a broad skincare/beauty/lifestyle term."""
    return bool(TOPIC_PATTERN.search((text or "").casefold()))


def suggest_review(name, description, title_1, title_2, summary):
    """Suggest keep, remove or unsure with one short plain-text reason."""
    description = (description or "").strip()
    title_1 = (title_1 or "").strip()
    title_2 = (title_2 or "").strip()
    if not description and not (title_1 and title_2):
        return "unsure", "Description and titles are too thin to judge."
    combined = " ".join([name or "", description, title_1, title_2])
    if not contains_topic_word(combined):
        return "remove", "No topic keyword match in name, description, or recent titles."
    if summary.get("usable"):
        return "keep", "Topic match and usable (40+ videos over 365+ days)."
    videos = summary.get("video_count", 0)
    span_days = summary.get("span_days", 0)
    return "unsure", f"Topic match but not usable (videos={videos}, span_days={span_days})."


def save_review_file(id_map, review_file=None, posts=None):
    """Rebuild the private review file, keeping earlier keep/remove choices."""
    path = REVIEW_FILE if review_file is None else Path(review_file)
    existing = load_review_rows(path)
    summaries = summarize_posts_by_creator(posts)
    empty_summary = {"title_1": "", "title_2": "", "usable": False, "video_count": 0, "span_days": 0}
    rows = []
    for creator_id, entry in id_map.items():
        old = existing.get(creator_id, {})
        name = (entry.get("channel_name") or old.get("channel_name") or "").strip()
        description = entry.get("description")
        if description is None:
            description = old.get("description") or ""
        summary = summaries.get(creator_id, empty_summary)
        suggested, reason = suggest_review(
            name,
            description,
            summary["title_1"],
            summary["title_2"],
            summary,
        )
        rows.append(
            {
                "creator_id": creator_id,
                "channel_name": name,
                "description": description,
                "title_1": summary["title_1"],
                "title_2": summary["title_2"],
                "suggested": suggested,
                "reason": reason,
                "keep_remove": old.get("keep_remove", ""),
            }
        )
    rows.sort(
        key=lambda row: (
            REVIEW_SORT_ORDER.get(row["suggested"], 3),
            row["channel_name"].casefold(),
            row["creator_id"],
        )
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    try:
        with temp_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=REVIEW_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temp_path, path)
    except Exception:
        if temp_path.exists():
            temp_path.unlink()
        raise


def get_upload_video_ids(
    playlist_id,
    cutoff,
    api_key,
    max_pages=MAX_UPLOAD_PAGES,
    error_counts=None,
):
    """List uploads newest-first until videos fall before the cutoff."""
    video_ids = []
    seen_ids = set()
    seen_tokens = set()
    page_token = None

    # Uploads playlists are newest-first, so stop at the first old video.
    for _ in range(max_pages):
        params = {
            "part": "snippet,contentDetails",
            "playlistId": playlist_id,
            "maxResults": PAGE_SIZE,
        }
        if page_token:
            params["pageToken"] = page_token
        data = api_get("playlistItems", params, api_key, error_counts)

        reached_cutoff = False
        for item in data.get("items", []):
            snippet = item.get("snippet") or {}
            details = item.get("contentDetails") or {}
            published = parse_iso_utc(details.get("videoPublishedAt") or snippet.get("publishedAt"))
            if published is not None and published < cutoff:
                reached_cutoff = True
                break

            resource = snippet.get("resourceId") or {}
            video_id = details.get("videoId") or resource.get("videoId")
            if video_id and video_id not in seen_ids:
                seen_ids.add(video_id)
                video_ids.append(video_id)

        next_token = data.get("nextPageToken")
        if reached_cutoff or not next_token or next_token in seen_tokens:
            break
        seen_tokens.add(next_token)
        page_token = next_token

    return video_ids


def get_videos(video_ids, api_key, error_counts=None):
    """Fetch titles, publish times, views and likes in batches of 50."""
    videos = []
    unique_ids = list(dict.fromkeys(video_ids))
    # The API accepts at most 50 video IDs per request.
    for start in range(0, len(unique_ids), PAGE_SIZE):
        batch = unique_ids[start:start + PAGE_SIZE]
        data = api_get(
            "videos",
            {
                "part": "snippet,statistics",
                "id": ",".join(batch),
                "maxResults": PAGE_SIZE,
            },
            api_key,
            error_counts,
        )
        for item in data.get("items", []):
            snippet = item.get("snippet") or {}
            stats = item.get("statistics") or {}
            videos.append(
                {
                    "video_id": item.get("id"),
                    "title": snippet.get("title", ""),
                    "published_at": parse_iso_utc(snippet.get("publishedAt")),
                    "views": parse_count(stats.get("viewCount")),
                    "likes": parse_count(stats.get("likeCount")),
                }
            )
    return videos


def collect_channel_rows(
    creator_id,
    followers,
    uploads_playlist_id,
    cutoff,
    run_time,
    api_key,
    error_counts=None,
):
    """Build post rows for one channel inside the 450-day window."""
    candidate_ids = get_upload_video_ids(
        uploads_playlist_id,
        cutoff,
        api_key,
        error_counts=error_counts,
    )
    videos = get_videos(candidate_ids, api_key, error_counts)
    rows = []
    for video in videos:
        published = video["published_at"]
        if published is None or published < cutoff:
            continue
        rows.append(
            {
                "platform": "youtube",
                "creator_id": creator_id,
                "date": published,
                "text": video["title"],
                "views": video["views"],
                "likes": video["likes"],
                "followers": followers,
                "collected_at": run_time,
            }
        )
    return rows


def empty_posts_frame():
    """Return an empty DataFrame with the Parquet schema and dtypes."""
    return pd.DataFrame(
        {
            "platform": pd.Series(dtype="object"),
            "creator_id": pd.Series(dtype="object"),
            "date": pd.Series(dtype="datetime64[ns, UTC]"),
            "text": pd.Series(dtype="object"),
            "views": pd.Series(dtype="Int64"),
            "likes": pd.Series(dtype="Int64"),
            "followers": pd.Series(dtype="Int64"),
            "collected_at": pd.Series(dtype="datetime64[ns, UTC]"),
        }
    )


def rows_to_frame(rows):
    """Turn plain row dictionaries into a typed posts DataFrame."""
    if not rows:
        return empty_posts_frame()
    frame = pd.DataFrame(rows, columns=POST_COLUMNS)
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    frame["collected_at"] = pd.to_datetime(frame["collected_at"], utc=True)
    # Nullable Int64 keeps missing counts as null and still allows real zeros.
    for column in COUNT_COLUMNS:
        frame[column] = pd.array(frame[column].tolist(), dtype="Int64")
    return frame[POST_COLUMNS]


def append_rows(posts, rows):
    """Append plain row dictionaries to an existing posts DataFrame."""
    if not rows:
        return posts
    new_posts = rows_to_frame(rows)
    if posts.empty:
        return new_posts
    return pd.concat([posts, new_posts], ignore_index=True)[POST_COLUMNS]


def replace_creator_rows(posts, creator_id, rows):
    """Remove one creator's old rows and optionally add fresh rows."""
    if posts.empty:
        remaining = posts
    else:
        remaining = posts.loc[posts["creator_id"] != creator_id].reset_index(drop=True)
    return append_rows(remaining, rows)


def save_posts(posts, data_file=None):
    """Write posts.parquet without leaving a half-written file."""
    path = DATA_FILE if data_file is None else Path(data_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f"{path.stem}.tmp{path.suffix}")
    try:
        posts.to_parquet(temp_path, index=False)
        os.replace(temp_path, path)
    except Exception:
        if temp_path.exists():
            temp_path.unlink()
        raise


def load_posts(data_file=None):
    """Read posts.parquet, returning an empty typed frame if it is missing."""
    path = DATA_FILE if data_file is None else Path(data_file)
    if not path.exists():
        return empty_posts_frame()
    frame = pd.read_parquet(path)
    return rows_to_frame(frame.to_dict("records"))


def subscriber_band(followers):
    """Put a follower count into one of the five reporting bands."""
    if pd.isna(followers):
        return "unknown"
    count = int(followers)
    if count < 10_000:
        return "<10k"
    if count < 50_000:
        return "10k-49,999"
    if count < 250_000:
        return "50k-249,999"
    if count < 1_000_000:
        return "250k-999,999"
    return "1M+"


def calculate_counts(posts, now=None):
    """Count usable channels, their subscriber bands, and recent activity."""
    if now is None:
        now = utc_now()
    bands = {name: 0 for name in SUBSCRIBER_BANDS}
    bands["unknown"] = 0
    result = {
        "channels": int(posts["creator_id"].nunique()) if not posts.empty else 0,
        "qualifying": 0,
        "bands": bands,
        "recent_3_plus": 0,
    }
    if posts.empty:
        return result

    recent_cutoff = pd.Timestamp(now - timedelta(days=RECENT_DAYS))
    for _, group in posts.groupby("creator_id", sort=False):
        if len(group) < MIN_VIDEOS:
            continue
        dates = pd.to_datetime(group["date"], utc=True)
        if dates.max() - dates.min() < pd.Timedelta(days=SPAN_DAYS):
            continue

        result["qualifying"] += 1
        follower_values = group["followers"].dropna()
        followers = follower_values.iloc[0] if len(follower_values) else pd.NA
        bands[subscriber_band(followers)] += 1
        in_last_28_days = (dates >= recent_cutoff) & (dates <= pd.Timestamp(now))
        if int(in_last_28_days.sum()) >= MIN_RECENT_VIDEOS:
            result["recent_3_plus"] += 1

    return result


def count_sunscreen_mentions(posts):
    """Count collected video titles that mention sunscreen or SPF."""
    if posts is None or posts.empty:
        return 0
    titles = posts["text"].fillna("").astype(str).str.casefold()
    return int(titles.apply(lambda text: any(term in text for term in SUNSCREEN_TERMS)).sum())


def format_counts(counts):
    """Format counts as plain text. No titles, channel IDs or keys are included."""
    band_order = SUBSCRIBER_BANDS + ["unknown"]
    band_text = ", ".join(f"{name}={counts['bands'].get(name, 0)}" for name in band_order)
    return "\n".join(
        [
            f"Channels collected: {counts['channels']}",
            f"Total videos: {counts.get('total_videos', 0)}",
            f"Missing views: {counts.get('missing_views', 0)}",
            f"Errors: {counts.get('errors', 0)}",
            f"Quota reached: {counts.get('quota_reached', 0)}",
            f"Usable channels (40+ videos spanning 365+ days): {counts['qualifying']}",
            f"Subscriber bands: {band_text}",
            f"Recently active usable channels (3+ videos in the last 28 days): {counts['recent_3_plus']}",
            f"Sunscreen/SPF mentions: {counts.get('sunscreen_mentions', 0)}",
        ]
    )


def print_counts(posts, now=None, errors=0, quota_reached=False, channels=None):
    """Print the requested counts only and return them."""
    counts = calculate_counts(posts, now)
    if channels is None:
        counts["channels"] = int(posts["creator_id"].nunique()) if not posts.empty else 0
    else:
        counts["channels"] = int(channels)
    counts["total_videos"] = len(posts)
    counts["missing_views"] = int(posts["views"].isna().sum()) if not posts.empty else 0
    counts["errors"] = int(errors)
    counts["quota_reached"] = 1 if quota_reached else 0
    counts["sunscreen_mentions"] = count_sunscreen_mentions(posts)
    print(format_counts(counts))
    return counts


def collect_all(api_key, salt, now=None, data_file=None, id_file=None, search_rotation=0):
    """Collect until the 1,875-channel cap or quota, checkpointing every channel."""
    if now is None:
        now = utc_now()
    target_data_file = DATA_FILE if data_file is None else Path(data_file)
    target_id_file = PRIVATE_FILE if id_file is None else Path(id_file)
    cutoff = now - timedelta(days=DAYS_BACK)

    posts = load_posts(target_data_file)
    id_map = load_id_map(target_id_file)
    error_counts = {}
    errors = 0
    new_channels = 0
    quota_reached = False
    searched = False
    rotation_after = int(search_rotation) % len(SEARCH_WORDS)

    # Fill names and descriptions for older saved channels without video calls.
    quota_reached, errors, changed = backfill_channel_metadata(id_map, api_key, error_counts)
    if changed:
        save_id_map(id_map, target_id_file)

    remaining = MAX_CHANNELS - len(id_map)
    if quota_reached or remaining <= 0:
        return {
            "posts": posts,
            "new_channels": new_channels,
            "errors": errors,
            "quota_reached": quota_reached,
            "api_errors": error_counts,
            "searched": searched,
            "next_search_rotation": rotation_after,
        }

    known_channel_ids = {
        entry.get("channel_id")
        for entry in id_map.values()
        if isinstance(entry, dict) and entry.get("channel_id")
    }

    search_words = select_search_words(search_rotation)
    searched = True
    channel_lists, search_quota, search_errors = search_channel_lists(
        api_key,
        error_counts,
        search_words,
    )
    rotation_after = next_search_rotation(search_rotation, len(search_words))
    errors += search_errors
    if search_quota:
        quota_reached = True
    channel_ids = pick_channels(
        channel_lists,
        limit=remaining,
        exclude_ids=known_channel_ids,
    )

    channel_info = {}
    can_continue = bool(channel_ids)
    if channel_ids:
        try:
            channel_info = get_channels(channel_ids, api_key, error_counts)
        except RuntimeError as error:
            if is_quota_error(error):
                quota_reached = True
                can_continue = False
            elif is_temporary_error(error):
                errors += len(channel_ids)
                can_continue = False
            else:
                raise

    if can_continue:
        refreshed_at = to_iso_utc(now)
        for channel_id in channel_ids:
            info = channel_info.get(channel_id)
            uploads_playlist_id = info.get("uploads_playlist_id") if info else None
            if not uploads_playlist_id:
                errors += 1
                continue

            creator_id = hash_channel_id(channel_id, salt)
            try:
                rows = collect_channel_rows(
                    creator_id,
                    info["followers"],
                    uploads_playlist_id,
                    cutoff,
                    now,
                    api_key,
                    error_counts,
                )
            except RuntimeError as error:
                if is_quota_error(error):
                    quota_reached = True
                    break
                errors += 1
                continue

            # Checkpoint immediately so a rerun skips this channel.
            id_map[creator_id] = {
                "channel_id": channel_id,
                "channel_name": info.get("channel_name") or "",
                "description": info.get("description") or "",
                "uploads_playlist_id": uploads_playlist_id,
                "last_refreshed_at": refreshed_at,
            }
            posts = append_rows(posts, rows)
            save_posts(posts, target_data_file)
            save_id_map(id_map, target_id_file)
            new_channels += 1

    return {
        "posts": posts,
        "new_channels": new_channels,
        "errors": errors,
        "quota_reached": quota_reached,
        "api_errors": error_counts,
        "searched": searched,
        "next_search_rotation": rotation_after,
    }


def main():
    """Entry point. Prints earlier errors, then counts only."""
    try:
        earlier_errors = load_error_counts()
        print(format_error_counts(earlier_errors))
        load_review_rows()
        api_key = require_env("YT_API_KEY")
        salt = require_env("ID_SALT")
        run_time = utc_now()
        rotation = load_search_rotation()
        result = collect_all(api_key, salt, now=run_time, search_rotation=rotation)
        if result.get("searched"):
            save_search_rotation(result["next_search_rotation"])
        id_map = load_id_map(PRIVATE_FILE)
        save_review_file(id_map, posts=result["posts"])
        run_errors = result.get("api_errors") or {}
        if run_errors:
            save_error_counts(merge_error_counts(earlier_errors, run_errors))
        print_counts(
            result["posts"],
            now=run_time,
            errors=result["errors"],
            quota_reached=result["quota_reached"],
            channels=len(id_map),
        )
        return 0
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
