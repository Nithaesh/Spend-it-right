# Spend It Right

Spend It Right helps a brand manager choose creators and a budget split for a campaign.
Three agents feed one planner:

| Agent | File | Output | What it does |
| --- | --- | --- | --- |
| Trend Scout | `a_trend.py` | `outputs/trend.json` | Forecasts 4-week growth for 72 fixed topics (LightGBM L1 + Ridge). |
| Influencer Intel | `b_intel.py`, `ML/` | `outputs/intel.json` | Predicts a creator's next-post result vs their usual result, with an 80% interval (LightGBM + CQR + smearing). |
| Campaign Auditor | `c_audit.py`, `AUDIT/` | `outputs/audit.json`, `outputs/decisions.json` | Detects planted spikes, gaps and topic replacement; scores brief fit. |
| Planner | `d_planner.py` | `outputs/plan.json` | Solves a constrained PuLP model with budget, 4-creator minimum, 2-mega limit, 3-post cap and 35% share cap. |

The FastAPI backend (`backend/`) exposes the pipeline and the LLM service.
The Next.js frontend (`frontend/`) has four pages: `/`, `/plan`, `/analytics`, `/stress-test`.

## Quick start

```bash
# 1. Python dependencies (root + backend)
pip install -r requirements.txt
pip install -r backend/requirements.txt

# 2. Optional: LLM key
cp .env.example .env   # then set GEMINI_API_KEY

# 3. Start the backend (from the project root)
uvicorn backend.main:app --port 8000

# 4. Start the frontend
cd frontend
npm install
npm run dev            # http://localhost:3000
```

Plan generation calls the real planner and takes about 3–10 seconds.
The first `/analytics` load runs the walk-forward backtests (about 1–2 minutes);
later loads use `outputs/scoreboards_cache.json`.

## Reproduce the results

```bash
python run_all.py                  # rerun all agents + contract check
python check.py                    # output contract and hard-rule check
python reproduce.py                # full pipeline + backtests + day-2 checks + data tests
python experiments/planner_experiments.py   # planner weight experiments
python experiments/walkforward_eval.py 9    # 5-date and 9-date walk-forward ablation (agent outputs rebuilt per date)
python experiments/extended_eval.py         # same 9-date run plus the Trend Scout 9-date scoreboard
python experiments/llm_baseline.py          # LLM baseline on 200 final posts, two prompts (needs key)
python -m pytest tests backend/tests -q     # project tests
cd frontend && npm run build && cd ..        # production build
node scripts/browser_smoke.mjs              # 16-check headless browser test (servers on :8000/:3000)
node scripts/record_demo.mjs                # write DEMO.mp4 from the live app
python scripts/make_report_pdf.py           # REPORT.md -> REPORT.html -> REPORT.pdf
```

## Docker

```bash
docker compose up --build   # backend :8000, frontend :3000
```

`Dockerfile.backend`, `frontend/Dockerfile` and `docker-compose.yml` are
included. Root and frontend `.dockerignore` files keep `.env`, `node_modules`,
`.next` and caches out of the build context. The compose file passes
`GEMINI_API_KEY` through; without it the services use the rule fallbacks.

The official five-date spending-plan ablation is in `outputs/ablation_5date.json`.
The 9-date evaluation is in `outputs/ablation_9date.json` and
`outputs/trend_9date.json`. In these runs `walkforward.py` rebuilds all three
agent outputs at each plan date from older data only. The earlier static
snapshot (one 2026-10-02 set of outputs reused on later dates) is kept as
`outputs/ablation_5date_static_snapshot.json` and
`outputs/ablation_9date_static_snapshot.json`; it overstated the later dates.
Full method and evidence are in [REPORT.md](REPORT.md).
Data provenance is in [DATA_NOTE.md](DATA_NOTE.md).
The audit and fixes are in [AUDIT_REPORT.md](AUDIT_REPORT.md).
Model details are in [MODEL_CARD.md](MODEL_CARD.md).

## Input contract (`data/`)

- `creators.csv`: `creator_id`, `followers`, `unseen` (0 or 1)
- `posts.csv`: `post_id`, `creator_id`, `published_at`, `caption`, `result`, `topic`
- `topics.json`: `{topic: [keywords]}`
- `brief.json`: `brand`, `goal`, `topics`, `avoid`, `budget`
- `lookup.csv` (optional): `creator_id`, `channel_name` for UI labels only

Do not overwrite `data/`. `make_mock_data.py` writes fake data and is only for
an empty workspace; it is never used by the evaluation.

## Environment variables

| Name | Purpose |
| --- | --- |
| `GEMINI_API_KEY` or `LLM_API_KEY` | Live LLM for brief parsing, disagreement review and Q&A. Optional. |
| `LLM_MODEL`, `LLM_BASE_URL` | Endpoint override for an OpenAI-compatible model. |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend → backend URL. Default `http://localhost:8000`. |

Without an LLM key every service falls back to rules and sets
`telemetry.fallback = true` in the response.

## Honest status

- Trend Scout: 4.6 / 10 successful top-10 picks vs 1.0 for previous-growth and 2.0 random
  on the official 5 dates; 4.56 vs 1.11 and 1.99 on the 9-date extension.
- Influencer Intel: MAE 0.8820 vs 0.9228 baseline on the final test; 80.1% interval coverage.
  The unseen-creator 3-post scenario is not a clear win (bootstrap CI crosses zero).
- Campaign Auditor: 7.95–8.10 of 10 planted faults caught vs 2.0–2.7 for the jump baseline.
- LLM baseline (200 final posts, two frozen prompts, Gemini 2.5 Flash): Intel MAE 0.8105
  and usual baseline 0.8299 both beat prompt A 0.8946 and prompt B 0.9344.
  See `outputs/llm_baseline.json`.
- Planner (walk-forward, agent outputs rebuilt at each plan date): the full plan beats
  the most-followed pick by +51.7% on five dates (₹46.3L vs ₹30.5L) and +58.0% on nine
  dates (₹70.2L vs ₹44.4L). It does not beat the same planner with all three agents off:
  ₹46,32,052 vs ₹46,40,304 (−0.18%) on five dates and ₹70,21,169 vs ₹70,25,752 (−0.07%)
  on nine dates. See REPORT.md for the full tables.
- An earlier run reused the 2026-10-02 agent outputs for every later date and showed a
  small win over the planner baseline (+0.65% / +0.23%). Fresh per-date outputs remove
  that lead; the old numbers are kept only as `*_static_snapshot.json` files and are
  marked superseded.
- The dataset column named `result` is the public like count exported as "views" by the
  collector. See DATA_NOTE.md.
- The report is `REPORT.md` and `REPORT.pdf`. The demo script is `DEMO_SCRIPT.md`.
  The silent walkthrough video is `DEMO.mp4` (live screenshots with captions).
