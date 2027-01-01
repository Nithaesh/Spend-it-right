# ARCHITECTURE

## Flow

```
Brand manager (Next.js: /plan)
  -> POST /api/plan/generate  { budget, brief, toggles, limits }
      -> d_planner.run(as_of, ...)
          reads outputs/trend.json      (Trend Scout)
          reads outputs/intel.json      (Influencer Intel)
          reads outputs/audit.json + decisions.json (Campaign Auditor)
          reads data/posts.csv, data/creators.csv, data/topics.json (history only)
          builds eligible pool: fit >= 0.50 and >= 3 posts in the last 28 days
          scores each creator: creator_score() -> trend_factor, audit risk rule, Intel estimate
          solves PuLP knapsack: budget, min 4 creators, max 2 mega, max 3 posts,
                                max 35% share per creator, cap1 for medium risk
          validates all hard rules (d_planner.validate)
          writes outputs/plan.json (when save=True)
      -> _enrich_plan() adds display names and niches
      -> llm_service.resolve_disagreements_with_llm() (optional, number guardrail)
      -> d_planner.disagreement_ledger()
  <- { plan, decisions, ledger, llm_telemetry }
```

## Agents

### Trend Scout (`a_trend.py`)

- Features: 8 weekly topic post counts, last-4 vs prior-4 ratio, acceleration,
  volatility, number of active weeks.
- Model: 0.65 × LightGBM L1 + 0.35 × Ridge, trained walk-forward on all origins
  at least 56 days before `as_of`.
- Output: rank, `past_posts`, `predicted_posts`, `growth` for topics with at
  least 10 posts in the prior 8 weeks.
- Uncertainty: the current output has no per-topic interval. This is a known gap.
- Evaluation: 5 weekly dates (plus a 9-date extension), top-10 precision against the
  true top-20% growth topics. The forecast retrains at each plan date.

### Influencer Intel (`b_intel.py`, `ML/train_intel.py`, `ML/models.pkl`)

- 28 leakage-free historical features per post (ratios to the creator's usual
  result, volatility, gaps, recency, activity, calendar terms, trend).
- Model: LightGBM L1 point model and two quantile models, CQR calibration on the
  tuning slice only, Duan smearing for the mean, cold-start margin for ≤ 12 posts.
- Output: `usual, low, mid, high, mean` per creator (per-post estimate).
- No creator identity and no follower count are features.

### Campaign Auditor (`c_audit.py`, `AUDIT/models.pkl`)

- Features: 28 spike, 16 gap, 11 replacement features (55 total).
- Model: calibrated blend per fault; noisy-OR combines the three probabilities.
- Output: `risk` (0–1), `reasons` (top evidence sentences), `fit` (brief fit).
- `fit_to` uses 75% caption keyword match + 25% TF-IDF cosine, minus an avoid-term
  penalty. It uses the same vectorizer and 7-day leakage guard as `audit.json`.
- Decisions: `decide(c)` maps risk to `exclude` (≥ 0.85), `cap1` (≥ 0.65) or
  `keep`. `c_audit.build_decisions` adds `discount` for conflicts. The planner
  takes the stricter of the stored decision and the risk rule.

## Planner (`d_planner.py`)

Score for one creator:

```
base  = mean - risk_aversion * (high - low)      # Intel, or usual median if Intel is off
score = base * trend_factor                      # Trend Scout, or 1.0 if off
score = score * max(floor, 1 - penalty * risk)   # Auditor, or 1.0 if off
```

Defaults: `risk_aversion=0.05`, `trend_weight=1.0`, `audit_penalty=0.15`,
`audit_floor=0.5`. The weights live in `SCORE_DEFAULTS` and can be passed with
`score_params`.

The PuLP objective maximises `sum(publish_chance[k] * score * x[i,k])`.

Constraints: spend ≤ budget; ≥ 4 distinct creators; ≤ 2 creators with 1M+
followers; ≤ 3 posts per creator; ≤ 35% of budget per creator; posts are
prefix-ordered; `cap1` allows at most one post.

Outputs: plan, likely range (seeded Monte Carlo, 5000 runs), rejected list with
re-solved reasons, disagreements, flip points, what-would-change triggers.

## LLM service (`backend/llm_service.py`)

- One OpenAI-compatible chat client (`_call_chat_json`) with JSON cache in
  `AUDIT/llm_cache.json`, token/cost/latency telemetry and explicit fallback flags.
- Brief parsing: LLM JSON → `clean_brief` validation; rule parser as fallback.
- Disagreement review: only for flagged conflicts, numbers must pass
  `c_audit.validate_numbers` (guardrail rejection is counted).
- Q&A: deterministic first, LLM second, rule fallback last. Deterministic
  commands: budget change (keeps the same brief), creator lookup by ID or name,
  topic exclusion (brief topics first, then dataset keys; `Exclude the topic
  skincare` removes the brief topic and re-solves with a plain-sentence summary
  of topics before/after, budget, spend, creators and reach range; the last
  topic is never removed), risk tolerance (`Set risk tolerance to
  low|medium|high` -> `risk_aversion` 0.15 / 0.05 / 0.00 and re-solves, with
  the penalty explained in words). General LLM answers must be readable prose
  (`_is_readable_answer` rejects bare number lists and falls back to the rule
  answer with mode `rule_fallback`). The original brief is never changed in
  place.

## Walk-forward evaluation (`walkforward.py`)

`d_planner.backtest_dates` rebuilds all three agent outputs at each weekly plan
date `d` from pre-plan data only: Trend retrains on posts before `d`; Intel
predicts with the 7-day guard from `ML/models.pkl`; the Auditor scores features
from posts on or before `d - 7 days` with `AUDIT/models.pkl`; decisions come from
`c_audit.build_decisions` on those fresh outputs. Both bundles were trained
before `TEST_START`, so a date never changes a fitted model. Passing
`artifact_fn=lambda d: {}` reproduces the old static-snapshot test.

## Data and leakage guards

- `common.history(posts, as_of)` returns posts published at most `as_of - 7 days`.
- Scores use only agent artefacts and pre-plan history. Only `actual_28d_result`
  reads the future, and only for evaluation.
- Final-test rows are never used for training or calibration.
- Scoreboard cache key: `backend/main.py::_SCOREBOARD_SOURCES` includes the data,
  artefacts and the backtest code (`d_planner.py`, `walkforward.py`, agent
  modules), so a code change invalidates `outputs/scoreboards_cache.json`.

## Backend (`backend/main.py`)

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Data counts, as-of date, LLM status |
| `GET /api/brief/default` | Default brief, topic list, trend topics |
| `POST /api/brief/parse` | Parse plain language into a validated brief |
| `POST /api/plan/generate` | Run the planner and enrich the response |
| `POST /api/plan/stress-test` | Before/after plan with a planted fault |
| `POST /api/plan/ask` | Manager Q&A and budget update with brief preservation |
| `POST /api/plan/approve` | Mark a plan approved and save `outputs/plan.json` |
| `GET /api/analytics/scoreboards` | Cached walk-forward scoreboards (per-date agent outputs) |

## Frontend (`frontend/`)

- Next.js App Router, four static pages: `/`, `/plan`, `/analytics`, `/stress-test`.
- Design system in `app/globals.css` (dark ledger palette, tokens, MoneyBar).
- `/plan` is manual: no request on load; the user presses "Plan campaign".
- `/analytics` reads `/api/analytics/scoreboards` and shows the four scoreboards.
- `/stress-test` reads the last plan from sessionStorage and compares before/after.
- All pages support reduced motion.

## Operations

- `Dockerfile.backend`, `frontend/Dockerfile`, `docker-compose.yml`: two-service
  local stack (uvicorn on :8000, `next start` on :3000). Root and frontend
  `.dockerignore` files keep `.env`, `node_modules`, `.next` and caches out of
  the image build context.
- `scripts/browser_smoke.mjs`: 16 headless Chrome checks (four pages, plan
  generation, budget Q&A, analytics tables, 390px overflow, page errors).
- `scripts/record_demo.mjs`: live screenshots with caption bar -> `DEMO.mp4`.
- `scripts/make_report_pdf.py`: `REPORT.md` -> `REPORT.html` -> `REPORT.pdf`.
- `experiments/llm_baseline.py`: 200-post LLM baseline vs Intel vs usual, with
  two frozen prompts (A_base and B_analyst).
- `experiments/walkforward_eval.py`: per-date walk-forward ablation for 5 or 9
  dates (`outputs/walkforward_9date.json`, `outputs/ablation_5date.json`,
  `outputs/ablation_9date.json`).
- `experiments/extended_eval.py`: same 9-date run plus the Trend Scout 9-date
  scoreboard (`outputs/trend_9date.json`).
