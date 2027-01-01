# PROGRESS

Updated: 2027-01-01

## Done

- Repository audit; real causes found and written in AUDIT_REPORT.md.
- Planner integration fixes:
  - stored audit decisions can only make the risk rule stricter (A1);
  - risk aversion changed from 0.10 to 0.05 after controlled experiments (A2);
  - Trend Scout factor uses the topic mix of the last 28 days and is explicit (A3);
  - brief fit uses the auditor vectorizer and the 7-day guard, so the live app
    matches the benchmark (A4);
  - `score_params` makes every weight configurable and testable.
- LLM service fixes: brief preserved on budget change (A5), empty-name matching
  bug (A6), explicit fallback (A7), validated brief (A8).
- Frontend sends the brief with Q&A; typecheck, lint and production build pass.
- Contracts (`contracts.py`), `check.py` uses them.
- Tests: `tests/` package (contracts, planner, LLM, ML artefacts, integration)
  and extended `backend/tests/test_api.py`; collection fixed.
- Docs: README, DATA_NOTE, ARCHITECTURE, AUDIT_REPORT, IMPLEMENTATION_PLAN,
  MODEL_CARD, REQUIREMENT_TRACEABILITY, REPORT, DEMO_SCRIPT, PROGRESS.
- Report exported to PDF: `REPORT.pdf` (from `REPORT.md` via `scripts/make_report_pdf.py`).
- LLM baseline on 200 final posts (`experiments/llm_baseline.py`, `outputs/llm_baseline.json`):
  two frozen prompts. Usual 0.8299, Intel 0.8105 (coverage 82.5%), prompt A
  0.8946 (58.0%), prompt B 0.9344 (74.5%). Larger models failed on this key
  (404/429/timeout) and are recorded as failed calls, not results.
- Q&A topic exclusion and risk tolerance (`risk_aversion` 0.15 / 0.05 / 0.00), with tests.
- Q&A answers rewritten as plain sentences; last topic never removed; unreadable
  LLM replies fall back to the rule answer.
- Typography: Geist Mono (`--font-geist-mono`) powers `font-mono`, eyebrow
  labels and chart ticks; Geist body; Bricolage Grotesque display.
- 9-date evaluation (`outputs/ablation_9date.json`, `outputs/trend_9date.json`).
- Docker files plus root and frontend `.dockerignore` files.
- Browser smoke test (`scripts/browser_smoke.mjs`): 16/16 passed on live servers.
- Demo video (`scripts/record_demo.mjs` -> `DEMO.mp4`).
- **Walk-forward fix (A13)**: `walkforward.py` rebuilds the Trend, Intel and
  Auditor outputs at every plan date from pre-plan data only.
  `d_planner.backtest_dates` uses it by default; `artifact_fn=lambda d: {}`
  still gives the old static-snapshot test. New `experiments/walkforward_eval.py`.
- Superseded static-snapshot results kept as
  `outputs/ablation_5date_static_snapshot.json` and
  `outputs/ablation_9date_static_snapshot.json`.
- Corrected walk-forward totals (₹10,00,000):
  - 5 dates: full 46,32,052; most-followed 30,52,470 (+51.7%); planner
    baseline 46,40,304 (full −0.18%); no audit 46,60,856; no intel 46,47,205.
  - 9 dates: full 70,21,169; most-followed 44,42,742 (+58.0%); planner
    baseline 70,25,752 (full −0.07%); no audit 70,56,369; no intel 70,33,380.
- Scoreboard cache key now covers the backtest code; `outputs/scoreboards_cache.json`
  rebuilt with the walk-forward rows.
- Landing page, `/analytics`, agent grid and FAQ corrected: the old "+17.9%"
  and "42,82,725" text was stale; now +51.7% vs most-followed, and the no-agent
  planner baseline is shown. FAQ now says Bluesky, not YouTube.

## Remaining / not done

- Retrain or improve Influencer Intel, Trend Scout and Campaign Auditor models.
  Existing metrics are preserved and documented, not improved.
- Docker compose stack is untested here (no Docker daemon).
- LLM baseline uses two prompts with one model; larger models failed on this key
  (HTTP 404/429/timeout on 2027-01-01).

## Blockers

- The extra agents do not add return over the same planner with all agents off:
  −0.18% on 5 dates and −0.07% on 9 dates. The clear win is over most-followed
  (+51.7% / +58.0%). Do not claim a planner win over the no-agent baseline.
- The earlier +0.65% / +0.23% result came from a stale 2026-10-02 snapshot and
  is superseded.
- At ₹10,00,000 the eligible pool is almost fully funded, so Trend Scout cannot
  change the chosen set without artificial forcing.
- `result` is the public like count exported as "views". Renaming it would break
  every saved artefact; the caveat is documented.
- 342 posts are dated on/after the collection date; they are outside the
  final-test boundary and unused, but the metadata timestamps still disagree.
