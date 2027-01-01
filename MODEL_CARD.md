# MODEL_CARD

All facts below come from the stored evaluation files. No number is invented.

## 1. Trend Scout (`a_trend.py`)

- **Task**: forecast topic growth over the next 4 weeks for 72 fixed topics.
- **Target**: `(next4 + 5) / (last4 + 5)`.
- **Features**: 8 weekly counts, last-4 vs prior-4 ratio, acceleration,
  volatility, number of non-zero weeks.
- **Model**: 0.65 × LightGBM L1 (`n_estimators=120`, `lr=0.05`, `num_leaves=15`)
  + 0.35 × Ridge (`alpha=15`, standardised), trained walk-forward on origins at
  least 56 days before `as_of`. Falls back to `last4_ratio` when fewer than 20
  training rows exist.
- **Validation**: five official weekly plan dates (2026-10-02 to 2026-10-30),
  plus a 9-date extension to 2026-11-27 (`outputs/trend_9date.json`). The model
  is retrained at each plan date inside `a_trend.forecast`.
- **Result**: 4.6 / 10 top-10 hits (5, 4, 6, 4, 4) vs 1.0 previous-growth
  baseline (0, 2, 2, 1, 0) and 2.0 random expectation on the official dates.
  On the 9-date extension: 4.56 vs 1.11 previous-growth and 1.99 random.
- **Known limits**: no per-topic prediction interval; single seed; topic mix can
  be noisy; forecast is produced once at `as_of`.

## 2. Influencer Intel (`b_intel.py`, `ML/train_intel.py`)

- **Task**: predict a creator's next post result relative to their usual result
  (median of the last 10 posts), with an 80% interval.
- **Features**: 28 historical features (ratios over 3/5/10/30/60 posts, spread,
  zero fraction, gaps, recency, activity, calendar terms, 10 vs previous 10).
  No creator ID, no follower count.
- **Models**: LightGBM L1 mean model, LightGBM quantile models for the lower and
  upper bounds, CQR calibration on the tuning slice (2026-08-07 to 2026-10-02),
  Duan smearing for the mean, cold-start margin for ≤ 12 prior posts. Variants:
  main (history + topic + caption TF-IDF/SVD), planning (no captions).
- **Splits**: train before 2026-08-07 (95,618 rows); tuning 19,392; final test
  20,092 known + 1,967 unseen; unseen holdout 89 creators, seed 42.
- **Final-test results**:

  | Model | MAE | Coverage | Mean width |
  | --- | ---: | ---: | ---: |
  | Baseline | 0.9228 | 78.81% | 2.775 |
  | Main | 0.8820 | 80.10% | 2.737 |
  | Planning (no captions) | 0.8884 | 79.82% | 2.762 |
  | Unseen, all history | 0.9773 | 82.63% | 3.052 |
  | Unseen, latest 3 posts | 1.0293 | 77.89% | 3.007 |

- **Bootstrap (1,000 creator resamples)**: main MAE improvement 0.0408
  (95% CI 0.0303–0.0509, clear win); unseen all-history 0.0435 (0.0098–0.0790,
  clear win); unseen 3-post 0.0209 (−0.0308–0.0625, not a clear win).
- **LLM baseline** (200 final-test posts, seed 42, two frozen prompts in
  `experiments/llm_baseline.py`, Gemini 2.5 Flash, `outputs/llm_baseline.json`):

  | Predictor | MAE (log ratio) | 80% coverage |
  | --- | ---: | ---: |
  | Usual-result baseline | 0.8299 | — |
  | Intel (planning model) | 0.8105 | 82.5% |
  | LLM prompt A_base | 0.8946 | 58.0% |
  | LLM prompt B_analyst | 0.9344 | 74.5% |

  The LLM saw the topic, last 10 results, recent captions and activity (no
  target caption). Cost $0.0123 for A and $0.0138 for B, 0 fallbacks for both.
  Intel beats the usual baseline and both LLM prompts on the same 200 posts.
  Prompt B has wider ranges (better coverage, higher point error).
- **Known limits**: the 3-post unseen scenario is not a clear win. The mean is
  smeared and much larger than the median, which matters for risk decisions.
  The LLM baseline uses two prompts with one model. Larger models were tried on
  2027-01-01 and failed on this key: `gemini-2.5-pro` HTTP 404,
  `gemini-pro-latest` and `gemini-3.1-pro-preview` HTTP 429, `gemini-3.5-flash`
  timed out at 20 s. Those are failed calls, not results.

## 3. Campaign Auditor (`c_audit.py`)

- **Task**: detect three planted anomaly types (spike, gap, replacement) and
  score brief fit.
- **Features**: 55 (28 spike, 16 gap, 11 replacement). TF-IDF cosine drift,
  hashtag/word distance, cohesion, gap ratios, robust shift scores.
- **Model**: per-fault calibrated blends (RobustScaler+LR, HGB depth 2,
  RandomForest depth 6 for spike), combined with noisy-OR.
- **Training**: build pool of 285 creators, planted faults only, 200 training
  draws; evaluation on a disjoint pool of 285 creators, 20 draws per scenario.
- **Result** (`AUDIT/evaluation_and_config.json`):

  | Scenario | Auditor (of 10) | Jump baseline (of 10) |
  | --- | ---: | ---: |
  | gap=posts, keep results | 7.95 | 2.00 |
  | gap=posts, swap content+results | 7.95 | 2.70 |
  | gap=time, keep results | 8.10 | 2.00 |
  | gap=time, swap content+results | 8.10 | 2.45 |

  By type (first scenario): spike 1.55/2, gap 2.60/3, replacement 3.80/5.
- **False positives**: clean pool risk has median 0.058, p90 0.263, only 4 of
  285 creators ≥ 0.70. A viral creator is not automatically flagged.
- **Known limits**: some clean creators with long natural gaps get high risk
  (for example `03bd0c2c…`, risk 0.81, capped to 1 post). Brief fit uses
  keyword + TF-IDF, not a trained classifier; manual fit labels are still pending.

## 4. Planner (`d_planner.py`)

- **Objective**: maximise expected views from the Intel point estimate minus a
  0.05 × interval penalty, times the Trend Scout factor, times the Auditor risk
  factor, weighted by delivery probability.
- **Constraints**: budget; ≥ 4 creators; ≤ 2 mega creators; ≤ 3 posts; ≤ 35%
  share; risk cap1; all validated by `validate()` and `contracts.PlanOutput`.
- **Evaluation** (₹10,00,000, 5 dates, agent outputs rebuilt at each plan date
  by `walkforward.py`, `outputs/ablation_5date.json`):

  | Configuration | Total actual |
  | --- | ---: |
  | Full | 46,32,052 |
  | Most-followed | 30,52,470 |
  | Planner baseline | 46,40,304 |
  | No trend | 46,32,052 |
  | No audit | 46,60,856 |
  | No intel | 46,47,205 |
  | Trend + Intel | 46,60,856 |
  | Trend + Audit | 46,47,205 |
  | Intel + Audit | 46,32,052 |

- **Extended evaluation** (₹10,00,000, 9 weekly dates, same per-date rebuild,
  `outputs/ablation_9date.json`): full 70,21,169; most-followed 44,42,742;
  planner baseline 70,25,752; no trend 70,21,169; no audit 70,56,369; no intel
  70,33,380. The full plan beats most-followed by 58.0% and is ₹4,583 (−0.07%)
  below the planner baseline. It is higher on 3 dates, equal on 1 and lower on 5.
- **Superseded static-snapshot run**: reusing the 2026-10-02 outputs for all
  dates gave full 55,85,046 vs baseline 55,49,007 (+0.65%) on 5 dates and
  71,99,656 vs 71,83,365 (+0.23%) on 9 dates. That lead came from stale
  forecasts and is kept only as `*_static_snapshot.json`.
- **Known limits**: the extra agents do not add return over the same planner
  with all agents off (−0.18% on 5 dates, −0.07% on 9 dates). The trend ablation
  is unchanged at this budget because almost every eligible creator is funded.
  Over 9 dates the audit-off plan is ₹35,200 higher and the Intel-off plan is
  ₹12,211 higher in actual views, so the auditor's case rests on fault
  screening, not on this return metric. The auditor removal test with 20%
  injected faults saved ₹102 in actual views (the injected creators mostly were
  not selected). These are small effects and should be reported as such.
