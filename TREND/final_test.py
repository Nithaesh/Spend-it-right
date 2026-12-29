"""Final-test scoring for the selected TREND/trend.py model.

DO NOT run this while choosing tuning variants. It is the only TREND script
that loads final-test rows, and it scores the already-selected model against
the two official baselines (last-month growth and expected random choice) on
the five final-test origins starting 2026-10-02. Recent momentum is reported
as an extra comparison, not an official baseline.
"""

from __future__ import annotations

import pandas as pd

import trend

FINAL_TEST_START = pd.Timestamp("2026-10-02")
FINAL_TEST_END = pd.Timestamp("2026-11-27")
FINAL_TEST_ORIGINS = [FINAL_TEST_START + trend.WEEK * i for i in range(5)]
EVAL_SPLITS = {"train", "tuning", "final_test_known", "final_test_unseen"}


def load_eval_posts(handoff_dir, topics):
    """Load allowed history and final-test rows, in chunks, for evaluation."""
    parts = []
    for chunk in pd.read_csv(
        handoff_dir / "posts.csv",
        usecols=["published_at", "topic", "split"],
        chunksize=50000,
    ):
        chunk = chunk[chunk["split"].isin(EVAL_SPLITS)].copy()
        chunk["topic"] = chunk["topic"].fillna("").astype(str)
        chunk = chunk[chunk["topic"].isin(topics)]
        if not chunk.empty:
            parts.append(chunk)

    posts = pd.concat(parts, ignore_index=True)
    posts["published_at"] = pd.to_datetime(posts["published_at"], utc=True).dt.tz_convert(None)
    posts = posts.dropna(subset=["published_at", "topic"]).reset_index(drop=True)
    if posts.empty:
        raise RuntimeError("No evaluation rows found.")
    if posts["published_at"].max() >= FINAL_TEST_END:
        raise RuntimeError("Evaluation loaded a row outside the final-test period.")
    return posts


def score_date(frame, model):
    actual = pd.Series(
        frame["growth"].to_numpy(dtype=float),
        index=frame["topic"].astype(str).to_numpy(),
        dtype=float,
    )
    truth_count = max(1, round(trend.TOP_FRACTION * len(frame)))
    truth = set(trend.top_topics(actual, truth_count))
    k = min(trend.TOP_N, len(frame))

    scores = {
        "last_month": trend.baseline_growth(frame),
        "recent_momentum": trend.recent_momentum(frame),
        "model": trend.predict_growth(model, frame),
    }
    hits = {
        name: len(set(trend.top_topics(score, k)) & truth)
        for name, score in scores.items()
    }
    # Expected overlap for k random picks from n topics when truth_count are hot.
    random_expected = k * truth_count / len(frame)
    return len(frame), truth_count, k, hits, random_expected


def main():
    handoff_dir = trend.DEFAULT_HANDOFF

    # Training uses train/tuning rows only; targets end by the final-test start.
    train_posts, topics = trend.load_handoff(handoff_dir)
    train_daily = trend.daily_topic_counts(train_posts, topics)
    train_origins = trend.training_origins(
        train_posts["published_at"].min(), trend.FINAL_ORIGIN, strict=False
    )
    train_examples = trend.make_examples(train_daily, topics, train_origins, with_target=True)
    if (train_examples["origin"].max() + trend.WINDOW) > FINAL_TEST_START:
        raise RuntimeError("Final-test script training target reaches final-test rows.")
    model = trend.fit_model(train_examples)

    # Final-test rows are loaded only here, for scoring the frozen model.
    eval_posts = load_eval_posts(handoff_dir, topics)
    eval_daily = trend.daily_topic_counts(eval_posts, topics)

    rows = []
    for origin in FINAL_TEST_ORIGINS:
        frame = trend.make_examples(eval_daily, topics, [origin], with_target=True)
        if frame.empty:
            raise RuntimeError(f"No eligible topics at final-test origin {origin.date()}.")
        n, truth_count, k, hits, random_expected = score_date(frame, model)
        rows.append(
            {
                "origin": origin,
                "n": n,
                "truth_count": truth_count,
                "k": k,
                "hits": hits,
                "random_expected": random_expected,
            }
        )

    print(f"Final test dates: {', '.join(str(o.date()) for o in FINAL_TEST_ORIGINS)}")
    print(f"Train examples: {len(train_examples)} ({len(train_origins)} weekly origins)")
    print("Official baselines: last_month and random_expected.")
    print("Extra comparison (not an official baseline): recent_momentum.")
    print("Score (predicted top 10 vs actual fastest-growing 20%):")
    for row in rows:
        hits = row["hits"]
        print(
            f"  {row['origin'].date()}: eligible={row['n']}, "
            f"fastest20%={row['truth_count']}, "
            f"last_month={hits['last_month']}/{row['k']}, "
            f"random_expected={row['random_expected']:.2f}/{row['k']}, "
            f"recent_momentum(extra)={hits['recent_momentum']}/{row['k']}, "
            f"model={hits['model']}/{row['k']}"
        )
    print(
        "Mean hits: "
        f"last_month={sum(row['hits']['last_month'] for row in rows) / len(rows):.2f}, "
        f"random_expected={sum(row['random_expected'] for row in rows) / len(rows):.2f}, "
        f"recent_momentum(extra)={sum(row['hits']['recent_momentum'] for row in rows) / len(rows):.2f}, "
        f"model={sum(row['hits']['model'] for row in rows) / len(rows):.2f}"
    )


if __name__ == "__main__":
    main()
