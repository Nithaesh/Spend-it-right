"""Build the Part 3 handoff files from saved posts and the private review file.

This script does not collect new data, call APIs, or edit private files.
It writes handoff data under data/handoff/ (gitignored).
"""

import argparse
import csv
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DEFAULT_POSTS = ROOT / "data" / "posts.parquet"
DEFAULT_REVIEW = ROOT / "private" / "review.csv"
DEFAULT_OUTPUT = ROOT / "data" / "handoff"

# Team date and B's fixed split boundaries.
COLLECTION_DATE = pd.Timestamp("2026-12-27")
TRAIN_END = COLLECTION_DATE - pd.Timedelta(days=142)   # 2026-08-07
TUNE_START = TRAIN_END
TEST_START = COLLECTION_DATE - pd.Timedelta(days=86)  # 2026-10-02
TEST_END = COLLECTION_DATE - pd.Timedelta(days=30)    # 2026-11-27

SEED = 42
UNSEEN_FRACTION = 0.10

# Niche topics are checked on the 8 weeks before the first tuning forecast date.
TOPIC_WINDOW_DAYS = 56
MIN_TOPIC_POSTS = 10
MIN_QUALIFYING_TOPICS = 50

SPLIT_ORDER = [
    "train",
    "tuning",
    "final_test_known",
    "final_test_unseen",
    "unseen_history",
    "outside",
]
MODEL_SPLITS = {"train", "tuning", "final_test_known", "final_test_unseen"}

# Specific niche topics for C/D's dict[topic, list[keyword]] loader.
# Order puts narrower phrases before broader single-word matches.
NICHE_TOPICS = {
    "acne_care": ["acne", "pimple", "pimples"],
    "glass_skin": ["glass skin"],
    "glowing_skin": ["glowing skin", "glow skin"],
    "skin_whitening": ["skin whitening", "whitening"],
    "skin_brightening": ["skin brightening", "brightening"],
    "anti_aging": ["anti aging", "anti-aging"],
    "oily_skin": ["oily skin"],
    "dry_skin": ["dry skin"],
    "dark_spots": ["dark spots", "dark spot"],
    "pigmentation": ["pigmentation"],
    "face_pack": ["face pack"],
    "face_wash": ["face wash"],
    "face_mask": ["face mask"],
    "vitamin_c_serum": ["vitamin c", "vit c"],
    "face_serum": ["serum"],
    "retinol": ["retinol"],
    "niacinamide": ["niacinamide"],
    "moisturizer": ["moisturizer", "moisturiser"],
    "mineral_sunscreen": ["mineral sunscreen"],
    "sunscreen_review": ["sunscreen review"],
    "spf_50": ["spf 50", "spf50"],
    "under_eye_care": ["under eye", "dark circles"],
    "lip_care": ["lip care", "lip balm"],
    "body_care": ["body care", "body lotion"],
    "korean_skincare": ["korean skincare", "korean skin care"],
    "exfoliation": ["exfoliate", "exfoliation", "scrub"],
    "toner": ["toner"],
    "hair_mask": ["hair mask"],
    "hair_oil": ["hair oil"],
    "hair_growth": ["hair growth"],
    "hair_fall": ["hair fall", "hair loss"],
    "hair_transplant": ["hair transplant"],
    "hair_coloring": ["hair color", "hair colour", "hair dye"],
    "dandruff_care": ["dandruff"],
    "frizzy_hair": ["frizzy hair", "frizz"],
    "long_hair": ["long hair"],
    "conditioner": ["conditioner"],
    "hairstyle": ["hairstyle", "hairstyles"],
    "bridal_makeup": ["bridal makeup"],
    "eye_makeup": ["eye makeup"],
    "makeup_tutorial": ["makeup tutorial"],
    "makeup_artist": ["makeup artist"],
    "makeup_look": ["makeup look"],
    "beginner_makeup": ["makeup for beginners", "beginner makeup"],
    "kajal": ["kajal"],
    "lipstick": ["lipstick"],
    "foundation": ["foundation"],
    "concealer": ["concealer"],
    "blush": ["blush"],
    "grwm": ["grwm"],
    "camping": ["camping"],
    "hiking": ["hiking"],
    "trekking": ["trekking"],
    "national_park": ["national park"],
    "road_trip": ["road trip"],
    "travel_vlog": ["travel vlog"],
    "budget_travel": ["budget travel"],
    "solo_travel": ["solo travel"],
    "weight_loss": ["weight loss"],
    "fat_loss": ["fat loss"],
    "belly_fat": ["belly fat"],
    "home_workout": ["home workout", "workout at home"],
    "abs_workout": ["abs workout", "six pack"],
    "dance_workout": ["dance workout"],
    "yoga": ["yoga"],
    "meditation": ["meditation"],
    "diet_plan": ["diet plan"],
    "healthy_food": ["healthy food", "healthy recipe"],
    "self_care": ["self care"],
    "stress_relief": ["stress relief"],
    "lifestyle_vlog": ["lifestyle vlog"],
    "daily_vlog": ["daily vlog", "minivlog"],
}

# Keep the old name available for any local callers.
TOPIC_WORDS = NICHE_TOPICS


def load_review(review_file):
    """Read review rows without changing the private file."""
    if not review_file.exists():
        raise RuntimeError("The review file was not found.")
    with review_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        needed = {"creator_id", "suggested", "keep_remove"}
        if not needed <= fields:
            raise RuntimeError("The review file has an unexpected format.")
        rows = list(reader)
    seen = set()
    for row in rows:
        creator_id = (row.get("creator_id") or "").strip()
        if not creator_id or creator_id in seen:
            raise RuntimeError("The review file has a missing or duplicate creator_id.")
        seen.add(creator_id)
    return rows


def choose_creators(rows):
    """Keep earlier keep decisions and blank rows whose suggestion is keep."""
    kept = set()
    counts = {
        "explicit_keep": 0,
        "blank_suggested_keep": 0,
        "blank_suggested_unsure": 0,
        "blank_suggested_remove": 0,
        "explicit_remove": 0,
        "explicit_unsure": 0,
    }
    for row in rows:
        creator_id = row["creator_id"].strip()
        decision = (row.get("keep_remove") or "").strip().lower()
        suggestion = (row.get("suggested") or "").strip().lower()

        if decision == "keep":
            kept.add(creator_id)
            counts["explicit_keep"] += 1
        elif decision == "remove":
            counts["explicit_remove"] += 1
        elif decision == "unsure":
            counts["explicit_unsure"] += 1
        elif decision == "":
            if suggestion == "keep":
                kept.add(creator_id)
                counts["blank_suggested_keep"] += 1
            elif suggestion == "unsure":
                counts["blank_suggested_unsure"] += 1
            else:
                counts["blank_suggested_remove"] += 1
        else:
            raise RuntimeError("Review keep_remove must be keep, remove, unsure, or blank.")
    return kept, counts


def load_posts(posts_file):
    """Read the saved Parquet posts."""
    if not posts_file.exists():
        raise RuntimeError("The posts file was not found.")
    frame = pd.read_parquet(posts_file)
    needed = {"creator_id", "date", "text", "views", "followers", "collected_at"}
    if not needed <= set(frame.columns):
        raise RuntimeError("The posts file has an unexpected format.")
    return frame


def add_topics(frame):
    """Assign one optional topic from safe title keywords, else unknown."""
    text = frame["caption"].str.casefold()
    frame["topic"] = "unknown"
    for topic, words in TOPIC_WORDS.items():
        pattern = "|".join(
            re.escape(word.casefold())
            for word in sorted(words, key=len, reverse=True)
        )
        hit = (frame["topic"] == "unknown") & text.str.contains(
            pattern, regex=True, na=False
        )
        frame.loc[hit, "topic"] = topic
    return frame


def count_qualifying_topics(frame):
    """Count topics with 10+ matches in the 8 weeks before first tuning date."""
    window_start = TUNE_START - pd.Timedelta(days=TOPIC_WINDOW_DAYS)
    window = frame[
        (frame["published_at"] >= window_start) & (frame["published_at"] < TUNE_START)
    ]
    text = window["caption"].fillna("").astype(str).str.casefold()
    qualified = 0
    for words in TOPIC_WORDS.values():
        pattern = "|".join(
            re.escape(word.casefold())
            for word in sorted(words, key=len, reverse=True)
        )
        if int(text.str.contains(pattern, regex=True, na=False).sum()) >= MIN_TOPIC_POSTS:
            qualified += 1
    return qualified


def clean_posts(raw, kept_ids):
    """Keep selected creators and rename fields for the handoff files."""
    frame = raw[raw["creator_id"].astype(str).isin(kept_ids)].copy()
    frame["creator_id"] = frame["creator_id"].astype(str)
    frame["published_at"] = pd.to_datetime(frame["date"], utc=True).dt.tz_convert(None)
    frame["caption"] = frame["text"].fillna("").astype(str)
    frame["views"] = pd.to_numeric(frame["views"], errors="coerce")
    frame["followers"] = pd.to_numeric(frame["followers"], errors="coerce")

    before = len(frame)
    frame = frame.dropna(subset=["creator_id", "published_at", "views", "followers"])
    frame = frame[(frame["creator_id"] != "") & (frame["views"] >= 0)]
    cleaned_out = before - len(frame)
    frame["views"] = frame["views"].astype("int64")
    frame["followers"] = frame["followers"].astype("int64")

    frame = add_topics(frame)
    return frame.reset_index(drop=True), cleaned_out


def eligible_for_unseen(frame):
    """Copy B's eligibility: at least one row with 10+ posts dated 7+ days earlier."""
    eligible = set()
    for creator_id, group in frame.groupby("creator_id", sort=False):
        dates = group["published_at"].sort_values().to_numpy()
        cutoff = dates - np.timedelta64(7, "D")
        prior_count = np.searchsorted(dates, cutoff, side="right")
        if (prior_count >= 10).any():
            eligible.add(creator_id)
    return eligible


def choose_unseen(eligible_ids):
    """Choose one channel-level unseen list with B's exact seeded method."""
    creator_ids = np.array(sorted(eligible_ids))
    rng = np.random.default_rng(SEED)
    if len(creator_ids) < 10:
        return set()
    unseen_n = max(1, int(round(UNSEEN_FRACTION * len(creator_ids))))
    return set(rng.choice(creator_ids, size=unseen_n, replace=False).tolist())


def assign_splits(frame, unseen_ids):
    """Label B periods and keep C-onward posts outside all model splits."""
    date = frame["published_at"]
    is_unseen = frame["creator_id"].isin(unseen_ids)

    split = pd.Series("outside", index=frame.index, dtype="object")
    split[date < TRAIN_END] = "train"
    split[(date >= TRAIN_END) & (date < TEST_START)] = "tuning"
    split[(date >= TEST_START) & (date < TEST_END)] = "final_test_known"
    split[(date >= TEST_START) & (date < TEST_END) & is_unseen] = "final_test_unseen"
    split[(date < TEST_START) & is_unseen & split.isin(["train", "tuning"])] = "unseen_history"
    frame["split"] = split

    # Guard: C-onward rows and all unseen pre-test rows stay out of fitting splits.
    late_in_model = (frame["published_at"] >= COLLECTION_DATE) & frame["split"].isin(MODEL_SPLITS)
    unseen_in_fit = is_unseen & frame["split"].isin({"train", "tuning"})
    if late_in_model.any():
        raise RuntimeError("A post from the collection date onward entered a model split.")
    if unseen_in_fit.any():
        raise RuntimeError("An unseen creator entered train or tuning.")
    return frame


def count_by_split(frame, column):
    """Return aggregate counts per split; accepts a post column or creator id."""
    if column == "post_id":
        return frame["split"].value_counts().reindex(SPLIT_ORDER, fill_value=0).to_dict()
    return (
        frame.groupby("split")["creator_id"]
        .nunique()
        .reindex(SPLIT_ORDER, fill_value=0)
        .to_dict()
    )


def write_csv(frame, path):
    """Write a CSV with UTC timestamps in a timezone-naive, sortable format."""
    frame.to_csv(path, index=False, date_format="%Y-%m-%d %H:%M:%S")


def run_prepare(posts_file=DEFAULT_POSTS, review_file=DEFAULT_REVIEW, output_dir=DEFAULT_OUTPUT):
    """Create all handoff files and return aggregate counts only."""
    review_rows = load_review(review_file)
    kept_ids, review_counts = choose_creators(review_rows)
    raw = load_posts(posts_file)

    snapshot = pd.to_datetime(raw["collected_at"], utc=True).max()
    frame, cleaned_out = clean_posts(raw, kept_ids)
    frame = frame.sort_values(
        ["creator_id", "published_at", "caption", "views"], kind="mergesort"
    ).reset_index(drop=True)
    frame["post_id"] = [f"p{index:07d}" for index in range(1, len(frame) + 1)]

    eligible_ids = eligible_for_unseen(frame)
    unseen_ids = choose_unseen(eligible_ids)
    frame = assign_splits(frame, unseen_ids)

    qualifying_topics = count_qualifying_topics(frame)
    if len(TOPIC_WORDS) < MIN_QUALIFYING_TOPICS or qualifying_topics < MIN_QUALIFYING_TOPICS:
        raise RuntimeError("Fewer than 50 niche topics have 10+ pre-tuning posts.")

    # One follower snapshot per creator; followers are never model features.
    latest = frame.sort_values(["creator_id", "published_at"]).drop_duplicates(
        "creator_id", keep="last"
    )
    creators = latest[["creator_id", "followers"]].copy()
    creators["unseen"] = creators["creator_id"].isin(unseen_ids).astype(int)
    creators = creators.sort_values("creator_id").reset_index(drop=True)

    team_posts = frame.assign(result=frame["views"])[
        ["post_id", "creator_id", "published_at", "caption", "result", "topic", "split"]
    ]
    # B's default loader reads canonical result and followers without remapping.
    b_posts = frame.assign(date=frame["published_at"], result=frame["views"])[
        [
            "creator_id", "date", "caption", "result", "views",
            "followers", "topic", "split",
        ]
    ]

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(team_posts, output_dir / "posts.csv")
    write_csv(creators, output_dir / "creators.csv")
    write_csv(b_posts, output_dir / "b_posts.csv")
    (output_dir / "topics.json").write_text(
        json.dumps(TOPIC_WORDS, indent=1), encoding="utf-8"
    )

    counts = {
        "review_rows": len(review_rows),
        "review_kept": len(kept_ids),
        "review_dropped": len(review_rows) - len(kept_ids),
        "review_rules": review_counts,
        "creators_in_handoff": int(len(creators)),
        "kept_without_posts": int(len(kept_ids) - len(creators)),
        "posts": int(len(team_posts)),
        "invalid_rows_dropped": int(cleaned_out),
        "unseen_eligible_creators": int(len(eligible_ids)),
        "unseen_creators": int(len(unseen_ids)),
        "topic_count": int(len(TOPIC_WORDS)),
        "qualifying_topics": int(qualifying_topics),
        "split_rows": count_by_split(frame, "post_id"),
        "split_creators": count_by_split(frame, "creator_id"),
        "posts_from_collection_date": int((frame["published_at"] >= COLLECTION_DATE).sum()),
        "creators_with_posts_from_collection_date": int(
            frame.loc[frame["published_at"] >= COLLECTION_DATE, "creator_id"].nunique()
        ),
    }
    metadata = {
        "collection_date": str(COLLECTION_DATE.date()),
        "snapshot_time_utc": snapshot.isoformat(),
        "review_mode": "automated",
        "review_rule": (
            "Keep explicit keep_remove=keep. For blank keep_remove, keep only "
            "suggested=keep; drop blank suggested=unsure/remove. Earlier decisions kept."
        ),
        "split_boundaries": {
            "train_end_exclusive": str(TRAIN_END.date()),
            "tuning_start": str(TUNE_START.date()),
            "final_test_start": str(TEST_START.date()),
            "final_test_end_exclusive": str(TEST_END.date()),
            "collection_date_cutoff": str(COLLECTION_DATE.date()),
        },
        "topics": {
            "count": int(len(TOPIC_WORDS)),
            "window_start": str(
                (TUNE_START - pd.Timedelta(days=TOPIC_WINDOW_DAYS)).date()
            ),
            "window_end_exclusive": str(TUNE_START.date()),
            "min_posts": MIN_TOPIC_POSTS,
            "qualifying_count": int(qualifying_topics),
            "minimum_required": MIN_QUALIFYING_TOPICS,
            "selection_uses_final_test": False,
        },
        "unseen": {
            "seed": SEED,
            "fraction": UNSEEN_FRACTION,
            "eligible_creators": int(len(eligible_ids)),
            "selected_creators": int(len(unseen_ids)),
            "rule": "B method on eligible example creators; channel-level holdout",
        },
        "counts": counts,
    }
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=1), encoding="utf-8"
    )
    return counts, snapshot


def format_prepare_summary(counts):
    """Format aggregate counts only."""
    lines = [
        "Review mode: automated (option b)",
        f"Creators kept: {counts['review_kept']}",
        f"Creators with posts in handoff: {counts['creators_in_handoff']}",
        f"Kept creators without posts: {counts['kept_without_posts']}",
        f"Posts in handoff: {counts['posts']}",
        f"Eligible creators for unseen: {counts['unseen_eligible_creators']}",
        f"Unseen creators: {counts['unseen_creators']}",
        f"Niche topics: {counts['topic_count']}",
        f"Topics with 10+ pre-tuning posts: {counts['qualifying_topics']}",
    ]
    lines += [f"Split rows: {key}={counts['split_rows'][key]}" for key in SPLIT_ORDER]
    lines.append(
        "Posts from 2026-12-27 onward (all outside model splits): "
        f"{counts['posts_from_collection_date']}"
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Build Part 3 handoff files.")
    parser.add_argument("--posts", type=Path, default=DEFAULT_POSTS)
    parser.add_argument("--review", type=Path, default=DEFAULT_REVIEW)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    counts, _ = run_prepare(args.posts, args.review, args.output_dir)
    print(format_prepare_summary(counts))


if __name__ == "__main__":
    main()
