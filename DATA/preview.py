"""Print aggregate-only checks for the Part 3 handoff files.

Never prints creator IDs, channel names, captions/titles, keys, or salt.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from collect import calculate_counts, count_sunscreen_mentions
from prepare import COLLECTION_DATE, DEFAULT_OUTPUT, MODEL_SPLITS, SPLIT_ORDER

ROOT = Path(__file__).parent


def load_handoff(data_dir):
    """Read handoff files and return posts, creators, and aggregate metadata."""
    posts = pd.read_csv(data_dir / "posts.csv")
    creators = pd.read_csv(data_dir / "creators.csv")
    posts["published_at"] = pd.to_datetime(posts["published_at"], utc=True)
    metadata_path = data_dir / "metadata.json"
    metadata = (
        json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata_path.exists()
        else {}
    )
    return posts, creators, metadata


def recent_cutoff_error(posts):
    """Return how many C-onward posts incorrectly sit in a model split."""
    late = posts["published_at"] >= pd.Timestamp(COLLECTION_DATE, tz="UTC")
    return int((late & posts["split"].isin(MODEL_SPLITS)).sum())


def run_preview(data_dir=DEFAULT_OUTPUT):
    """Compute and print aggregate-only handoff checks."""
    posts, creators, metadata = load_handoff(data_dir)
    if len(creators) == 0 or posts["post_id"].duplicated().any():
        raise RuntimeError("Handoff files have missing creators or duplicate post IDs.")

    late_in_model = recent_cutoff_error(posts)
    if late_in_model:
        raise RuntimeError("Posts from the collection date onward entered a model split.")

    topics = json.loads((data_dir / "topics.json").read_text(encoding="utf-8"))
    topic_info = metadata.get("topics", {})
    qualifying_topics = topic_info.get("qualifying_count")
    if (
        len(topics) < 50
        or not isinstance(qualifying_topics, int)
        or qualifying_topics < 50
    ):
        raise RuntimeError("Niche topics do not meet the 50-topic minimum.")

    followers = dict(zip(creators["creator_id"], creators["followers"]))
    work = posts.rename(
        columns={"published_at": "date", "caption": "text", "result": "views"}
    ).copy()
    work["date"] = work["date"].dt.tz_convert(None)
    work["followers"] = work["creator_id"].map(followers)

    snapshot = pd.Timestamp(metadata.get("snapshot_time_utc", work["date"].max()))
    if snapshot.tzinfo is None:
        snapshot = snapshot.tz_localize("UTC")
    counts = calculate_counts(work, now=snapshot)

    split_rows = posts["split"].value_counts().reindex(SPLIT_ORDER, fill_value=0)
    split_creators = (
        posts.groupby("split")["creator_id"]
        .nunique()
        .reindex(SPLIT_ORDER, fill_value=0)
    )
    late = posts["published_at"] >= pd.Timestamp(COLLECTION_DATE, tz="UTC")
    bands = counts["bands"]
    band_order = ["<10k", "10k-49,999", "50k-249,999", "250k-999,999", "1M+", "unknown"]
    band_text = ", ".join(f"{name}={bands.get(name, 0)}" for name in band_order)

    lines = [
        "Part 3 handoff preview (aggregate only)",
        f"Creators in handoff: {len(creators)}",
        f"Unseen creators: {int(creators['unseen'].sum())}",
        f"Total posts: {len(posts)}",
        f"Niche topics: {len(topics)}",
        f"Topics with 10+ pre-tuning posts: {qualifying_topics}",
        f"Missing views: {int(posts['result'].isna().sum())}",
        f"Date range (UTC): {work['date'].min():%Y-%m-%d %H:%M} to {work['date'].max():%Y-%m-%d %H:%M}",
        "Split rows: " + ", ".join(f"{name}={int(split_rows[name])}" for name in SPLIT_ORDER),
        "Split creators: " + ", ".join(f"{name}={int(split_creators[name])}" for name in SPLIT_ORDER),
        f"Posts retained from collection date onward: {int(late.sum())}",
        f"Collection-date-onward posts inside model splits: {late_in_model}",
        f"Usable channels (40+ videos spanning 365+ days): {counts['qualifying']}",
        f"Subscriber bands: {band_text}",
        f"Recently active usable channels (3+ videos in last 28 days): {counts['recent_3_plus']}",
        f"Sunscreen/SPF mentions: {count_sunscreen_mentions(work)}",
    ]
    print("\n".join(lines))
    return {
        "creators": len(creators),
        "unseen": int(creators["unseen"].sum()),
        "posts": len(posts),
        "usable": counts["qualifying"],
        "bands": bands,
        "recent": counts["recent_3_plus"],
        "late_in_model": late_in_model,
        "topics": len(topics),
        "qualifying_topics": qualifying_topics,
    }


def main():
    parser = argparse.ArgumentParser(description="Preview Part 3 handoff files.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run_preview(args.data_dir)


if __name__ == "__main__":
    main()
