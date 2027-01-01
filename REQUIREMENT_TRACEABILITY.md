# REQUIREMENT_TRACEABILITY

Status: Met / Partial / Not met. Evidence points to a file or a test.

| # | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Three agents execute in the real workflow | Met | `d_planner.run` reads trend, intel, audit; `tests/test_integration.py` |
| 2 | Structured output contracts | Met | `contracts.py`, `tests/test_contracts.py` |
| 3 | Trend Scout influences decisions through a measurable channel | Partial | `trend_factor` uses topic mix; score changes ±18%; plan unchanged at ₹10L because almost all eligible creators are funded; changes plan at binding budgets (AUDIT_REPORT A3) |
| 4 | Auditor influences decisions | Met | Risk rule + stricter decisions; planted fault removes creator from plan; walk-forward: no_audit ₹46,60,856 vs full ₹46,32,052 (5 dates), ₹70,56,369 vs ₹70,21,169 (9 dates) |
| 5 | Intel influences decisions | Met | Walk-forward no_intel ₹46,47,205 vs full ₹46,32,052 (5 dates); interval penalty explicit |
| 6 | Genuine disagreement resolution and audit trail | Partial | `c_audit.build_decisions`, `find_disagreements`, `disagreement_ledger`; LLM review with number guardrail; no separate rejected-alternative store per decision beyond `rejected` reasons |
| 7 | Seven-configuration ablation on the five dates | Met | `outputs/ablation_5date.json`, REPORT.md table |
| 8 | No artificial forcing when evidence is absent | Met | `trend_factor` returns 1.0 without evidence; audit rule is threshold-based |
| 9 | Intel MAE / coverage / width reported with baselines | Met | `ML/evaluation_and_config.json`, MODEL_CARD.md |
| 10 | Unseen-creator evaluation reported | Met | Unseen all-history clear win; 3-post scenario not clear (reported) |
| 11 | LLM baseline on final posts | Met | `experiments/llm_baseline.py`, `outputs/llm_baseline.json`: 200 posts, two frozen prompts (A_base, B_analyst), Gemini 2.5 Flash. Usual 0.8299, Intel 0.8105, prompt A 0.8946; prompt B results in `prompt_variants` |
| 12 | Auditor planted-anomaly experiment (50 creators, 10 altered, 20 draws) | Met | `AUDIT/evaluation_and_config.json` final_eval_20_draws (four scenarios, 20 draws each) |
| 13 | Planner constraints validated automatically | Met | `d_planner.validate`, `contracts.PlanOutput`, `tests/test_planner.py` |
| 14 | All five plan dates, same pool, both baselines, agent outputs rebuilt per date | Met | `walkforward.py`, `d_planner.backtest_5_dates`, `outputs/ablation_5date.json`; extended to 9 dates in `outputs/ablation_9date.json`; superseded static snapshot kept as `*_static_snapshot.json` |
| 15 | Outperform both baselines with strong evidence | Partial | Beats most-followed by +51.7% (5 dates) and +58.0% (9 dates). Does not beat the same planner with all agents off: −0.18% (5 dates) and −0.07% (9 dates, higher on 3 of 9). Reported plainly |
| 16 | LLM brief parsing validated | Met | `clean_brief`, `tests/test_llm.py` |
| 17 | LLM disagreement resolution grounded in evidence | Met | `resolve_disagreements_with_llm`, `validate_numbers`, guardrail counter |
| 18 | Manager Q&A (creators, budgets, risk) | Met | Budget change, creator lookup, topic exclusion, risk tolerance (low/medium/high), general LLM fallback; `tests/test_llm.py` |
| 19 | Budget change preserves custom brief | Met | `answer_plan_question(brief=...)`, API test |
| 20 | LLM numerical grounding, cost and fallback telemetry | Met | `_call_chat_json` tokens/cost/latency, `fallback` flags |
| 21 | Dataset provenance documented | Met | DATA_NOTE.md (Bluesky vs YouTube resolved, like-count caveat) |
| 22 | Future-data leakage guards | Met | `common.history`, 7-day guard, `tests/test_contracts.py` |
| 23 | Reproducible commands and seeds | Met | README.md, IMPLEMENTATION_PLAN.md; seeds stored in evaluation JSONs |
| 24 | Original data protected | Met | `data/` not edited; `make_mock_data.py` unused in evaluation |
| 25 | Backend tests (health, create, parse, planner, invalid input, budget update, brief) | Met | `backend/tests/test_api.py`, `tests/test_llm.py`, `tests/test_planner.py` |
| 26 | ML tests (schema, intervals, unseen inference, artefacts) | Met | `tests/test_ml_artifacts.py` |
| 27 | Integration tests (pipeline, fault, budget, ledger) | Met | `tests/test_integration.py` |
| 28 | Frontend tests (navigation, forms, loading, errors, charts, responsive) | Partial | `scripts/browser_smoke.mjs` 16/16 passed (four pages, plan generate, budget Q&A, analytics tables, 390px overflow, exceptions); automated error-state tests missing |
| 29 | Frontend in the Ledger theme on all 4 pages | Met | Earlier verified screenshots in `screenshots/`; Geist Mono for mono data marks, eyebrow labels and chart ticks (`frontend/app/layout.tsx`, `globals.css`) |
| 30 | Explicit agent views (Trend, Intel, Auditor) | Partial | Plan rows show trend factor, risk reasons, Intel interval; `/analytics` shows scoreboards; no separate per-agent dashboard page |
| 31 | Budget stress test with before/after | Met | `/stress-test` page, `/api/plan/stress-test` |
| 32 | Production readiness (env, CORS, timeout, error handling) | Partial | `.env.example`, CORS, request timeouts, fallbacks, scoreboard cache covering code inputs, Docker files (`docker-compose.yml`) and `.dockerignore` files that keep `.env` and caches out of images; no logging config, compose not built here |
| 33 | Six-page PDF report | Met | REPORT.md, REPORT.pdf |
| 34 | Two-minute demo video | Met | `DEMO.mp4` (53 s silent walkthrough from live screenshots; `scripts/record_demo.mjs`), `DEMO_SCRIPT.md` |
| 35 | Honest final self-evaluation | Met | REPORT.md section 7 (weighted 7.9/10; the corrected walk-forward test lowered it from 8.0) |
