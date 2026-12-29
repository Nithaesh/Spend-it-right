"""Forecast weekly topic growth from the local Part 3 handoff.

Baseline: last month's growth.
Model: a small LightGBM regressor on the previous 8 weekly topic counts plus
2-week growth, blended 50/50 with 2-week recent momentum.
Only train and tuning rows are loaded; no final-test rows are used.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DEFAULT_HANDOFF = (
    Path(__file__).resolve().parents[2]
    / "Spend it right(1)"
    / "data"
    / "handoff"
)
DEFAULT_OUTPUT = ROOT / "trend.json"

TUNING_START = pd.Timestamp("2026-08-07")
FINAL_ORIGIN = pd.Timestamp("2026-10-02")
WINDOW = pd.Timedelta(days=28)
HISTORY = pd.Timedelta(days=56)
WEEK = pd.Timedelta(days=7)
SMOOTHING = 5.0
MIN_POSTS = 10
TOP_N = 10
TOP_FRACTION = 0.20
SEED = 42

TUNING_ORIGINS = [TUNING_START + WEEK * i for i in range(5)]
WEEK_COLUMNS = [f"w{i}" for i in range(1, 9)]
MODEL_FEATURES = WEEK_COLUMNS + ["growth_2w"]


def load_handoff(handoff_dir: Path):
    """Load topic counts from train/tuning rows only."""
    posts = pd.read_csv(
        handoff_dir / "posts.csv",
        usecols=["published_at", "topic", "split"],
    )
    posts["published_at"] = pd.to_datetime(posts["published_at"], utc=True).dt.tz_convert(None)
    posts["topic"] = posts["topic"].fillna("").astype(str)
    topics = list(
        json.loads((handoff_dir / "topics.json").read_text(encoding="utf-8")).keys()
    )

    posts = posts[posts["split"].isin(["train", "tuning"])].copy()
    posts = posts[posts["topic"].isin(topics)]
    posts = posts.dropna(subset=["published_at", "topic"]).reset_index(drop=True)
    if posts.empty:
        raise RuntimeError("No train/tuning rows found in handoff.")

    # Tuning is the last allowed split and ends at the final-test boundary.
    if posts["published_at"].max() >= FINAL_ORIGIN:
        raise RuntimeError("Train/tuning data unexpectedly reaches the final-test period.")
    return posts, topics


def daily_topic_counts(posts: pd.DataFrame, topics: list[str]) -> pd.DataFrame:
    """Return one row per UTC date and one column per topic."""
    posts = posts.assign(day=posts["published_at"].dt.normalize())
    daily = posts.groupby(["day", "topic"]).size().unstack(fill_value=0)
    daily = daily.reindex(columns=topics, fill_value=0).sort_index()
    return daily


def counts_between(daily: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Count posts in [start, end)."""
    window = daily[(daily.index >= start) & (daily.index < end)]
    counts = window.sum(axis=0).astype(int)
    return counts


def feature_frame(daily: pd.DataFrame, topics: list[str], origin: pd.Timestamp) -> pd.DataFrame:
    """Eight weekly counts and their 4-week sums before origin."""
    weeks = []
    for i in range(8):
        start = origin - WEEK * (8 - i)
        end = origin - WEEK * (7 - i)
        weeks.append(counts_between(daily, start, end))

    frame = pd.DataFrame({f"w{i + 1}": weeks[i] for i in range(8)}, index=topics)
    frame.index.name = "topic"
    frame["prior4"] = frame[WEEK_COLUMNS[:4]].sum(axis=1)
    frame["last4"] = frame[WEEK_COLUMNS[4:]].sum(axis=1)
    frame["history8"] = frame["prior4"] + frame["last4"]
    frame["growth_2w"] = (
        (frame["w7"] + frame["w8"] + SMOOTHING)
        / (frame["w5"] + frame["w6"] + SMOOTHING)
    )
    return frame


def training_origins(
    min_timestamp: pd.Timestamp,
    cutoff: pd.Timestamp,
    strict: bool = True,
) -> list[pd.Timestamp]:
    """Weekly origins whose 4-week target ends before cutoff.

    With strict=True the target must end strictly before cutoff; with
    strict=False it may end exactly at cutoff (the end is exclusive).
    """
    origin = cutoff - WINDOW
    if strict:
        origin -= WEEK
    origins = []
    while origin - HISTORY >= min_timestamp:
        origins.append(origin)
        origin -= WEEK
    return list(reversed(origins))


def make_examples(
    daily: pd.DataFrame,
    topics: list[str],
    origins: list[pd.Timestamp],
    with_target: bool = True,
) -> pd.DataFrame:
    """One row per eligible (origin, topic)."""
    parts = []
    for origin in origins:
        frame = feature_frame(daily, topics, origin)
        frame = frame[frame["history8"] >= MIN_POSTS].copy()
        frame["origin"] = origin
        if with_target:
            next4 = counts_between(daily, origin, origin + WINDOW)
            frame["next4"] = next4.reindex(frame.index).astype(int)
            frame["growth"] = (
                (frame["next4"].astype(float) + SMOOTHING)
                / (frame["last4"].astype(float) + SMOOTHING)
            )
        parts.append(frame.reset_index())
    if not parts:
        return pd.DataFrame(columns=["topic", *WEEK_COLUMNS, "origin"])
    return pd.concat(parts, ignore_index=True)


def make_model() -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(
        n_estimators=150,
        learning_rate=0.05,
        num_leaves=15,
        min_child_samples=20,
        random_state=SEED,
        n_jobs=1,
        verbosity=-1,
    )


def fit_model(examples: pd.DataFrame) -> lgb.LGBMRegressor:
    if examples.empty:
        raise RuntimeError("No eligible training examples.")
    model = make_model()
    model.fit(examples[MODEL_FEATURES], examples["growth"].astype(float))
    return model


def recent_momentum(frame: pd.DataFrame) -> pd.Series:
    """2-week recent momentum: (last 2 weeks + 5) / (prior 2 weeks + 5)."""
    return pd.Series(
        frame["growth_2w"].to_numpy(dtype=float),
        index=frame["topic"].astype(str).to_numpy(),
        dtype=float,
    )


def predict_growth(model: lgb.LGBMRegressor, frame: pd.DataFrame) -> pd.Series:
    model_growth = np.clip(model.predict(frame[MODEL_FEATURES]), 0.0, None)
    momentum = recent_momentum(frame).to_numpy(dtype=float)
    predicted = 0.5 * model_growth + 0.5 * momentum
    return pd.Series(predicted, index=frame["topic"].astype(str).to_numpy(), dtype=float)


def baseline_growth(frame: pd.DataFrame) -> pd.Series:
    """Last month's growth: (last 4 weeks + 5) / (prior 4 weeks + 5)."""
    values = (
        (frame["last4"].astype(float) + SMOOTHING)
        / (frame["prior4"].astype(float) + SMOOTHING)
    )
    return pd.Series(values.to_numpy(), index=frame["topic"].astype(str).to_numpy(), dtype=float)


def top_topics(scores: pd.Series, k: int) -> list[str]:
    ranked = pd.DataFrame(
        {"topic": scores.index.astype(str), "score": scores.to_numpy(dtype=float)}
    )
    ranked = ranked.sort_values(["score", "topic"], ascending=[False, True])
    return ranked["topic"].head(k).tolist()


def score_tuning(
    daily: pd.DataFrame,
    topics: list[str],
    min_timestamp: pd.Timestamp,
) -> list[dict]:
    rows = []
    for origin in TUNING_ORIGINS:
        # Retrain using only examples whose inputs and targets end before origin.
        train_origs = training_origins(min_timestamp, origin, strict=True)
        train_examples = make_examples(daily, topics, train_origs, with_target=True)
        if train_examples.empty:
            raise RuntimeError(f"No training examples before tuning origin {origin.date()}.")
        latest_input_end = train_examples["origin"].max()
        latest_target_end = latest_input_end + WINDOW
        if not (latest_input_end < origin and latest_target_end < origin):
            raise RuntimeError(f"Training data leaks into tuning origin {origin.date()}.")
        model = fit_model(train_examples)

        frame = make_examples(daily, topics, [origin], with_target=True)
        if frame.empty:
            raise RuntimeError(f"No eligible topics at tuning origin {origin.date()}.")

        actual = pd.Series(
            frame["growth"].to_numpy(dtype=float),
            index=frame["topic"].astype(str).to_numpy(),
        )
        n = len(frame)
        truth_count = max(1, round(TOP_FRACTION * n))
        truth = set(top_topics(actual, truth_count))

        predicted_k = min(TOP_N, n)
        base_top10 = top_topics(baseline_growth(frame), predicted_k)
        model_top10 = top_topics(predict_growth(model, frame), predicted_k)

        rows.append(
            {
                "origin": origin,
                "eligible": n,
                "truth_count": truth_count,
                "baseline_hits": len(set(base_top10) & truth),
                "model_hits": len(set(model_top10) & truth),
                "predicted_k": predicted_k,
                "train_examples": len(train_examples),
                "train_origins": len(train_origs),
                "latest_input_end": latest_input_end,
                "latest_target_end": latest_target_end,
            }
        )
    return rows


def write_final_forecast(
    daily: pd.DataFrame,
    topics: list[str],
    model: lgb.LGBMRegressor,
    out_path: Path,
) -> pd.DataFrame:
    frame = make_examples(daily, topics, [FINAL_ORIGIN], with_target=False)
    if frame.empty:
        raise RuntimeError("No eligible topics at the final forecast origin.")

    predicted = predict_growth(model, frame).to_numpy(dtype=float)
    forecast = pd.DataFrame(
        {
            "topic": frame["topic"].astype(str),
            "past_posts": frame["last4"].astype(int),
            "predicted_posts": np.maximum(
                0.0,
                (frame["last4"].astype(float) + SMOOTHING) * predicted - SMOOTHING,
            ),
            "growth_value": predicted,
        }
    )
    forecast["predicted_posts"] = forecast["predicted_posts"].round().astype(int)
    forecast = forecast.sort_values(
        ["growth_value", "topic"], ascending=[False, True]
    ).head(TOP_N).reset_index(drop=True)

    rows = [
        {
            "topic": row["topic"],
            "past_posts": int(row["past_posts"]),
            "predicted_posts": int(row["predicted_posts"]),
            "growth": round(float(row["growth_value"]), 3),
            "rank": rank,
        }
        for rank, (_, row) in enumerate(forecast.iterrows(), start=1)
    ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return len(frame)


def run(handoff_dir: Path, out_path: Path) -> None:
    posts, topics = load_handoff(handoff_dir)
    daily = daily_topic_counts(posts, topics)
    min_timestamp = posts["published_at"].min()

    tuning_rows = score_tuning(daily, topics, min_timestamp)
    baseline_mean = np.mean([row["baseline_hits"] for row in tuning_rows])
    model_mean = np.mean([row["model_hits"] for row in tuning_rows])

    # Refit for the final forecast using every target window ending by 2026-10-02.
    final_origs = training_origins(min_timestamp, FINAL_ORIGIN, strict=False)
    final_examples = make_examples(daily, topics, final_origs, with_target=True)
    if (final_examples["origin"].max() + WINDOW) > FINAL_ORIGIN:
        raise RuntimeError("Final refit uses a target beyond the final forecast date.")
    final_model = fit_model(final_examples)
    final_eligible = write_final_forecast(daily, topics, final_model, out_path)

    print(f"Tuning dates: {', '.join(str(o.date()) for o in TUNING_ORIGINS)}")
    print("Each tuning model uses only training targets ending strictly before its date.")
    print("Tuning score (predicted top 10 vs actual fastest-growing 20%):")
    for row in tuning_rows:
        print(
            f"  {row['origin'].date()}: train={row['train_examples']} examples/"
            f"{row['train_origins']} origins, "
            f"latest input end={row['latest_input_end'].date()}, "
            f"latest target end={row['latest_target_end'].date()}, "
            f"eligible={row['eligible']}, fastest20%={row['truth_count']}, "
            f"baseline={row['baseline_hits']}/{row['predicted_k']}, "
            f"model={row['model_hits']}/{row['predicted_k']}"
        )
    print(f"Mean hits: baseline={baseline_mean:.2f}, model={model_mean:.2f}")
    print(
        f"Final refit: {len(final_examples)} examples ({len(final_origs)} weekly origins), "
        f"latest target end={FINAL_ORIGIN.date()}"
    )
    print(
        f"Final forecast: as_of={FINAL_ORIGIN.date()}, eligible={final_eligible}, "
        f"top={TOP_N} -> {out_path}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", type=Path, default=DEFAULT_HANDOFF)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.handoff, args.out)


if __name__ == "__main__":
    main()
