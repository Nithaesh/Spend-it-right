# Spend It Right — Technical Report

## 1. Problem and architecture

Spend It Right answers three questions for a brand manager: which creators to
back, how much to give each, and what result to expect. The brief is a daily-use
sunscreen brand with ₹10,00,000 to reach first-time buyers.

Three agents feed one deterministic planner:

- **Trend Scout** forecasts four-week growth for 72 fixed topics.
- **Influencer Intel** predicts each next post relative to the creator's usual
  result, with an 80% interval.
- **Campaign Auditor** scores planted-style anomalies (spike, gap, replacement)
  and brief fit, then rules exclude, cap or discount risky creators.

The LLM handles brief parsing, disagreement wording and manager questions. It
never produces numbers: every number comes from model predictions, stored data
or the planner, and LLM reasons pass a numeric guardrail.

Flow: brief → three agent artefacts → eligible pool (fit ≥ 0.50 and ≥ 3 posts in
28 days) → creator score → PuLP solve → validation → enrichment → optional LLM
review → plan. Details are in ARCHITECTURE.md.

## 2. Dataset and provenance

- Source: public Bluesky AppView XRPC (`api.bsky.app`). The older YouTube
  collector in `DATA/collect.py` did not produce the final data.
- 1,073 creators, 159,804 posts, 451 days (2025-10-03 to 2026-12-28).
- 72 qualifying topics (minimum 50), selected before the final-test period.
- Splits: train 95,618, tuning 19,392, final-test known 20,092, unseen 1,967;
  89 unseen creators (seed 42).
- Engagement is the public like count exported in the `result` column as
  "views". Creator IDs are salted hashes. See DATA_NOTE.md.
- Leakage guards: 7 days between `as_of` and any usable post; the final test is
  never used for training or calibration.

## 3. Models

**Trend Scout**: 8 weekly counts, ratio, acceleration, volatility and active
weeks; 0.65 LightGBM L1 + 0.35 Ridge, walk-forward retrained at each plan date.

**Influencer Intel**: 28 historical features without identity or followers;
LightGBM L1 and quantile models, CQR tuned on the tuning slice, Duan smearing,
cold-start margin for short histories.

**Campaign Auditor**: 55 features across spike (28), gap (16) and replacement
(11); per-fault calibrated blends; noisy-OR risk; reason sentences from the
top evidence. Brief fit is 75% keyword match + 25% TF-IDF cosine minus avoid
penalty.

## 4. Agent integration and disagreement resolution

Each creator's expected views score is:

```
base = mean − 0.05 × (high − low)
score = base × trend factor × max(0.5, 1 − 0.15 × audit risk)
```

- **Trend Scout**: the factor is the growth weighted by the creator's topic mix
  in the last 28 days, clipped to 0.70–1.35, with weight 1.0. A creator with
  no forecast topic gets exactly 1.0 (no evidence, no bonus).
- **Influencer Intel**: `mean, low, high` per post; the planner uses the mean
  minus an uncertainty penalty. Expected totals are per-post values × posts.
- **Campaign Auditor**: risk ≥ 0.85 excludes; risk ≥ 0.65 caps at one post;
  stored decisions can only make the rule stricter, never looser. A missing or
  unusable audit does not pass: the rule still applies when the audit is on.
- **Disagreements**: `find_disagreements` records audit-versus-trend and
  similar-mean-different-range cases, with the settled action. The ledger
  compares actual views with and without the audit decisions. The optional LLM
  review may rewrite a reason only if every number is grounded.

**Walk-forward evaluation.** At each weekly plan date `d`, `walkforward.py`
rebuilds all three agent outputs from pre-plan data only: Trend retrains on
posts before `d`; Intel predicts with the 7-day guard from the stored
`ML/models.pkl`; the Auditor scores features from posts published on or before
`d − 7 days` with the stored `AUDIT/models.pkl`. Both bundles were trained
before the test start, so a plan date never changes a fitted model. No forecast
is reused from an earlier date.

## 5. Evaluation results and baselines

Method: the five weekly plan dates 2026-10-02 to 2026-10-30, ₹10,00,000,
identical eligible pool for all baselines, actual 28-day results, agent outputs
rebuilt at each date. Source: `outputs/ablation_5date.json`.

| Date | Full | Most-followed | Planner baseline | No trend | No audit | No intel |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-10-02 | 25,82,790 | 21,00,254 | 25,82,790 | 25,82,790 | 25,82,790 | 25,82,790 |
| 2026-10-09 | 8,07,515 | 4,45,847 | 8,18,194 | 8,07,515 | 8,25,665 | 8,18,251 |
| 2026-10-16 | 3,23,692 | 1,00,631 | 3,10,221 | 3,23,692 | 3,28,091 | 3,23,692 |
| 2026-10-23 | 3,30,359 | 98,531 | 3,36,426 | 3,30,359 | 3,36,426 | 3,30,359 |
| 2026-10-30 | 5,87,696 | 3,07,207 | 5,92,673 | 5,87,696 | 5,87,884 | 5,92,113 |
| **Total** | **46,32,052** | **30,52,470** | **46,40,304** | **46,32,052** | **46,60,856** | **46,47,205** |

Pair configurations: trend+intel 46,60,856; trend+audit 46,47,205;
intel+audit 46,32,052.

The full system beats the most-followed pick by ₹15,79,582 (+51.7%). The full
system is ₹8,252 (−0.18%) below the same planner with all three agents off
("planner baseline"). It is higher than the planner baseline on 1 date, equal
on 1 date and lower on 3 dates. The audit-off plan is ₹28,804 higher than the
full plan and the Intel-off plan is ₹15,153 higher, so the extra agents do not
add return at this budget and sample. Say this plainly: the only clear win is
over the most-followed baseline.

**Extended evaluation (9 weekly dates).** The official test date list ends on
2026-10-30, so we also ran the same walk-forward ablation for the next 4
weekly dates (2026-11-06 to 2026-11-27). Every 28-day outcome window ends by
2026-12-25, inside the collected data (2026-12-27). Agent outputs are rebuilt
at each date as above. Source: `outputs/ablation_9date.json`.

| Configuration | 9-date total |
| --- | ---: |
| Full | 70,21,169 |
| Most-followed | 44,42,742 |
| Planner baseline | 70,25,752 |
| No trend | 70,21,169 |
| No audit | 70,56,369 |
| No intel | 70,33,380 |
| Trend + Intel | 70,56,369 |
| Trend + Audit | 70,33,380 |
| Intel + Audit | 70,21,169 |

On the 9 dates the full plan beats most-followed by ₹25,78,427 (+58.0%) and is
₹4,583 (−0.07%) below the planner baseline. It is higher on 3 dates, equal on 1
and lower on 5. The audit-off plan is ₹35,200 higher and the Intel-off plan is
₹12,211 higher; the trend ablation is unchanged. The auditor's case rests on
fault screening, not on this return metric.

**Superseded static-snapshot result.** An earlier run reused the 2026-10-02
agent artefacts for every later date. It gave full 55,85,046 vs planner
baseline 55,49,007 (+0.65%) on 5 dates and 71,99,656 vs 71,83,365 (+0.23%) on 9
dates (`outputs/ablation_5date_static_snapshot.json`,
`outputs/ablation_9date_static_snapshot.json`). That lead came from stale
forecasts. For example, the 2026-10-09 full plan scored 11,17,391 with the
stale snapshot and 8,07,515 with fresh agent outputs. The per-date walk-forward
numbers above replace it everywhere: scoreboards, `/analytics`, the landing
page and this report.

Agent scoreboards:

- **Trend**: 4.6 / 10 top-10 hits vs 1.0 previous-growth and 2.0 random on the
  official 5 dates. On the 9-date extension it stays consistent: 4.56 / 10 vs
  1.11 previous-growth and 1.99 random (`outputs/trend_9date.json`).
- **Intel**: final-test MAE 0.8820 vs 0.9228; coverage 80.10% vs 78.81%; width
  2.737 vs 2.775. Creator bootstrap improvement 0.0408, 95% CI 0.0303–0.0509.
  Unseen all-history: 0.9773 MAE, clear win. Unseen latest-3-posts: 1.0293 MAE,
  CI −0.031 to 0.063, not a clear win.
- **Auditor**: 7.95–8.10 of 10 planted faults caught across four scenarios vs
  2.0–2.70 for the jump baseline; clean pool median risk 0.058.
- **LLM baseline** (200 final-test posts, seed 42, Gemini 2.5 Flash; two frozen
  prompts in `experiments/llm_baseline.py`, `outputs/llm_baseline.json`):

  | Predictor | MAE | 80% coverage |
  | --- | ---: | ---: |
  | Usual-result baseline | 0.8299 | — |
  | Intel (planning model) | 0.8105 | 82.5% |
  | LLM prompt A_base | 0.8946 | 58.0% |
  | LLM prompt B_analyst | 0.9344 | 74.5% |

  Intel beats the usual baseline and both LLM prompts on the same 200 posts.
  Prompt B uses fuller analyst wording: its range covers more often (74.5% vs
  58.0%) but its point error is higher. Cost $0.0123 for A and $0.0138 for B,
  0 fallbacks for both. The LLM saw the topic, last 10 results, recent captions
  and activity; it did not see the target post caption.

## 6. Error analysis, limitations, cost and reproduction

- The full system does not beat the same planner with all agents off on actual
  views: −0.18% on 5 dates and −0.07% on 9 dates. Its clear win is over the
  most-followed baseline (+51.7% and +58.0%).
- The earlier +0.65% / +0.23% lead came from one static 2026-10-02 agent
  snapshot reused on later dates. Fresh per-date outputs remove it.
- Trend Scout does not change the plan at ₹10,00,000 because almost every
  eligible creator is funded; it changes post counts at binding budgets
  (₹3,00,000 and ₹5,00,000) and changes every creator score (±18%).
- The auditor removal test with 20% injected faults saved only ₹102 in actual
  views; the injected creators were mostly not selected anyway.
- Intel over-rates or under-rates high-variance creators. The five-date test is
  driven by that variance.
- The walk-forward test rebuilds agent outputs at each date, but the three
  fitted models are the same stored bundles for every date (trained before
  2026-10-02). No model is refit during the test.
- The LLM baseline uses two prompts with one model (Gemini 2.5 Flash). Both
  lose to Intel and the usual baseline. On 2027-01-01 larger models were tried
  with the same key and failed: `gemini-2.5-pro` gave HTTP 404,
  `gemini-pro-latest` and `gemini-3.1-pro-preview` gave HTTP 429, and
  `gemini-3.5-flash` timed out at 20 s. Those are failed calls, not results.
  The 200-post sample is small.
- LLM cost: Gemini 2.5 Flash; the client records input/output tokens, USD cost
  and latency per call. The cost formula is $0.15 per 1M input and $0.60 per 1M
  output tokens, stored in `AUDIT/llm_cache.json`. Without a key the rule
  fallback costs nothing.
- Docker Compose is not built here because no Docker daemon is available.
- Reproduce: `python run_all.py`, `python check.py`,
  `python experiments/walkforward_eval.py 9` (writes the 5-date and 9-date
  walk-forward files), `python experiments/planner_experiments.py`,
  `python experiments/llm_baseline.py`,
  `python -m pytest tests backend/tests -q`,
  `cd frontend && npm run build`, `node scripts/browser_smoke.mjs`. The old
  static-snapshot test still runs with
  `d_planner.backtest_dates(9, artifact_fn=lambda d: {})`.

## 7. Self-evaluation (competition weights)

| Criterion | Weight | First | Static run | Now | Why |
| --- | ---: | ---: | ---: | ---: | --- |
| Prediction quality | 30% | 7.5 | 8.2 | 8.2 | Intel beats the usual baseline and both 200-post LLM prompts; unseen 3-post is still not a clear win; models were not retrained |
| Spending plan | 20% | 5.5 | 7.0 | 6.8 | Beats most-followed by 51.7% (5 dates) and 58.0% (9 dates); −0.18% and −0.07% vs the same planner with all agents off; all hard rules met |
| Agents working together | 15% | 5.0 | 7.0 | 6.0 | Contracts, stricter audit rule, topic-mix trend factor, per-date walk-forward ablation; fresh agents show no return gain at ₹10L; auditor catches 7.95–8.10/10 planted faults |
| Brand-manager usefulness | 15% | 7.5 | 8.6 | 8.6 | Four pages, explanations, stress test, brief-preserving Q&A with readable answers, corrected landing/FAQ numbers and data-source wording |
| Method and honesty | 10% | 7.5 | 9.2 | 9.5 | Per-date recomputation replaced the stale snapshot; the negative result and the superseded numbers are reported; limitations stated |
| Engineering | 10% | 6.0 | 8.9 | 9.0 | Tests, contracts, docs, PDF, Docker files, 16-check browser smoke test, demo video, walk-forward module, cache key covers code inputs |
| **Weighted total** | 100% | **6.6** | **8.0** | **7.9** | |

The weighted total is computed from the rows (8.2×0.30 + 6.8×0.20 + 6.0×0.15
+ 8.6×0.15 + 9.5×0.10 + 9.0×0.10 = 7.9). It is lower than the earlier 8.0
because the corrected walk-forward test removes the small planner win. Nothing
here justifies 9.5. Still missing: retrained or improved Intel/Trend/Auditor
models, a built Docker stack, and an LLM baseline with larger models.

## 8. Honest competition readiness

The prototype is usable end to end, and the evidence now uses a correct
walk-forward test: each plan date gets fresh agent outputs from older data
only. The weakest parts are: the extra agents show no return gain over the same
planner without agents (−0.18% on 5 dates, −0.07% on 9 dates), the
non-decisive trend ablation at the official budget, and the slowly winning
unseen 3-post Intel case. The deliverables (report, PDF, demo video, browser
test, Docker files, two-prompt LLM baseline, 5-date and 9-date walk-forward
tables) are present.

## 9. Appendix: API, files and checks

### API endpoints (`backend/main.py`)

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Data counts, as-of date, mock flag, LLM status |
| `GET /api/brief/default` | Default brief, valid topics, trend topics |
| `POST /api/brief/parse` | Parse plain text into a validated brief |
| `POST /api/plan/generate` | Run the planner and enrich the response |
| `POST /api/plan/stress-test` | Before/after plan with a planted fault |
| `POST /api/plan/ask` | Manager Q&A (budget, creator, topic, risk, general) |
| `POST /api/plan/approve` | Mark a plan approved and save `outputs/plan.json` |
| `GET /api/analytics/scoreboards` | Cached walk-forward scoreboards |

### Manager Q&A commands

- Budget: `Cut the budget to 600000` -> re-solves with the same brief.
- Creator: `Why not c033?` or the creator display name.
- Topic: `Exclude the topic skincare` -> removes the brief topic (or a dataset
  topic key) and re-solves. The answer is plain prose with topics before and
  after, budget, spend, creators and reach range. The last brief topic is never
  removed.
- Risk: `Set risk tolerance to low|medium|high` -> changes `risk_aversion` to
  0.15, 0.05 or 0.00 and re-solves; the answer explains the uncertainty penalty
  in words.
- Anything else: LLM answer grounded in the plan summary, or a rule fallback.
  `_is_readable_answer()` rejects bare number lists and returns the rule answer
  with mode `rule_fallback`.

### File map

| Path | Content |
| --- | --- |
| `a_trend.py` | Trend Scout forecast and 5-date / 9-date backtest |
| `b_intel.py`, `ML/` | Influencer Intel inference, trained bundle, evaluation |
| `c_audit.py`, `AUDIT/` | Campaign Auditor, decisions, auditor evaluation |
| `d_planner.py` | Score, PuLP solver, validation, per-date walk-forward ablation, stress tests |
| `walkforward.py` | Per-date agent artefacts for the walk-forward test (no static snapshot) |
| `contracts.py`, `check.py` | Pydantic output contracts and hard-rule check |
| `backend/` | FastAPI app and LLM service |
| `frontend/` | Next.js app (4 pages, Ledger theme) |
| `outputs/` | Agent artefacts, walk-forward ablation, experiments, LLM baseline |
| `tests/`, `backend/tests/` | Project tests |
| `experiments/` | Walk-forward / extended evaluation, planner weights, two-prompt LLM baseline |
| `scripts/` | Browser smoke test, demo recorder, PDF builder |

### Verification checklist

- `python check.py` -> all outputs match the contract.
- `python experiments/walkforward_eval.py 9` ->
  `outputs/walkforward_9date.json`, `outputs/ablation_5date.json`,
  `outputs/ablation_9date.json`.
- `python -m pytest tests backend/tests -q` -> 41 passed.
- `python -m pytest data/tests -q` -> 68 passed.
- `cd frontend && npx tsc --noEmit && npx eslint . && npm run build` -> pass.
- `node scripts/browser_smoke.mjs` -> 16/16 browser checks passed.
- `REPORT.pdf` (6 pages), `DEMO.mp4` (silent walkthrough, 53 s),
  `outputs/llm_baseline.json` (200 posts, two prompts),
  `outputs/ablation_5date.json`, `outputs/ablation_9date.json`,
  `outputs/trend_9date.json`.

### Deliverable limits (unchanged)

- Intel, Trend and Auditor models were not retrained in this pass.
- The walk-forward test rebuilds agent outputs at each plan date from pre-plan
  data, but the three fitted models are the same stored bundles for every date.
- The trend ablation does not change the plan at ₹10,00,000.
- The 390px browser check verifies no horizontal overflow; it is not a visual
  design review.
