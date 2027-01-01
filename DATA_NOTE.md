# DATA_NOTE

## 1. Data sources

The dataset used by ML, AUDIT and TREND comes from the **public Bluesky AppView**
(`https://api.bsky.app/xrpc/`). The collector is `DATA/collect_bluesky_handoff.py`.
It is recorded in `ML/evaluation_and_config.json` as
`"data_source": "Bluesky public AppView (api.bsky.app xrpc) handoff"`.

`DATA/collect.py`, `DATA/manage_ids.py`, `DATA/privacy.py` and `DATA/tests/`
are an earlier **YouTube Data API v3** collection design. They were kept as the
collection contract tests but they did **not** produce the final `data/` files.
This explains the YouTube references in older docs.

The source conflict is resolved as follows: **Bluesky is the provenance of the
data in `data/`**. The YouTube code is a separate, unused pipeline.

## 2. Original references

- Bluesky public AppView XRPC: `https://api.bsky.app/xrpc/` (unauthenticated).
- Raw responses were cached under `DATA/private/bsky_cache/` during collection.
- `data/lookup.csv` maps `creator_id` to the public channel or display name for
  UI labels only. It is not used as a model feature.

## 3. Collection method

1. Search stages collect candidate creators and profiles (`--stage search`, `--stage profiles`).
2. `--stage feeds` collects public posts per creator.
3. `--stage build` builds `DATA/data/posts.parquet` and the private review file.
4. `DATA/prepare.py` applies the review rule, hashes handles/DIDs, assigns topic
   labels, the unseen holdout and the chronological splits.
5. `DATA/metadata.json` records the counts and boundaries.

Review rule (from `DATA/metadata.json`): keep explicit `keep`; for blank
`keep_remove`, keep only `suggested=keep`; drop blank `suggested=unsure/remove`.
Kept: 1,332 of 1,825 rows; dropped: 493.

## 4. Licences and restrictions

- The posts are public Bluesky posts. There is no separate research licence.
  Use must respect the Bluesky terms of service and public expectations.
- Creator IDs are salted SHA-256 hashes (`DATA/privacy.py`). Raw handles and DIDs
  are never written to `data/`.
- Do not attempt to re-identify creators. Do not republish raw post text with
  creator identity.
- The competition brief is synthetic (`data/brief.json`). No real brand data is used.

## 5. Size

| Item | Count |
| --- | ---: |
| Creators | 1,073 |
| Creators with posts | 1,073 (review kept 1,332 with 1,073 in the handoff; 259 kept without posts) |
| Posts | 159,804 |
| Median posts per creator | 78 |
| History span | 451 days |
| Posts dated on/after the collection date | 342 |
| Unseen-holdout creators | 89 (10% of 888 eligible, seed 42) |
| Qualifying topics | 72 (minimum required: 50) |

## 6. Date coverage

- First post: 2025-10-03 07:11:55 UTC
- Last post: 2026-12-28 16:00:11 UTC
- Collection date: 2026-12-27
- Snapshot time: 2026-12-28T15:02:00 UTC
- `final_test_end_exclusive`: 2026-11-27 (the boundary used by the ML split)
- 342 posts are dated on/after 2026-12-27. They sit after the final-test boundary
  and are never used for training or final evaluation. The 7-day guard in
  `common.history()` also blocks any post newer than `as_of - 7 days`.

Known metadata inconsistency: `collection_date` is 2026-12-27, but
`snapshot_time_utc` is 2026-12-28 and 342 posts are dated 2026-12-27/28.
The split boundaries are unchanged, so this does not leak data.

## 7. Price-band distribution

Rate card (`common.py`): <10k → ₹5,000; 10k–50k → ₹12,000; 50k–250k → ₹40,000;
250k–1M → ₹120,000; 1M+ → ₹300,000.

| Band | Creators |
| --- | ---: |
| under 10k | 519 |
| 10k–50k | 120 |
| 50k–250k | 162 |
| 250k–1M | 136 |
| 1M+ | 136 |

Followers: min 0, median 13,400, max 28,600,000.

## 8. Missing data and cleaning

- Empty captions: 0
- Duplicate `post_id`: 0
- Negative `result`: 0 (194 posts have `result = 0`)
- Topic label `unknown`: 74.1% of posts; 72 named topics remain
- `followers = 0` exists for some creators; the rate card prices them at ₹5,000.
- `ML/evaluation_and_config.json` reports `cleaning_audit.clean_rows = 159804`
  and `removed_after_collection_date = 342`. The 342 rows are flagged for the
  split guard, not deleted from `data/posts.csv`.

## 9. Topic selection

- 72 topics qualify on posts in the window 2026-06-12 to 2026-08-07 (56 days
  before the first tuning date), minimum 10 posts per topic.
- `selection_uses_final_test = false`. Topic definitions are fixed before the
  final-test period.
- The growth target is `(next4 + 5) / (last4 + 5)`, where weeks are 28-day windows.

## 10. Result column meaning (known gap)

The Bluesky collector docstring says the engagement field `views` is the public
**like count** on each post. In `data/posts.csv` this value is stored in the
column `result`, because the competition contract calls it "result".
The UI labels it "views" or "results". Treat it as the competition engagement
metric (public like count), not video views.

## 11. Splits

| Split | Rows | Creators |
| --- | ---: | ---: |
| train | 95,618 | 870 |
| tuning | 19,392 | 725 |
| final_test_known | 20,092 | 731 |
| final_test_unseen | 1,967 | 73 |
| unseen_history | 10,157 | 85 |
| outside | 12,578 | 760 |

- Train < 2026-08-07; tuning 2026-08-07 to 2026-10-02; final test 2026-10-02
  to 2026-11-27.
- Unseen creators: 89 selected with seed 42; never used to train the Intel model
  or the Auditor build pool.

## 12. Ethical notes

- Only public posts and public profile follower counts are used.
- Features never use creator identity. Follower count is used for pricing only.
- No real creator is labelled fraudulent. Planted anomalies exist only in memory
  during the Auditor evaluation.
- The app is a decision aid. It does not contact creators or make payments.
