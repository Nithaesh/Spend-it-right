# IMPLEMENTATION_PLAN

Status key: done / partial / not done.

| Stage | Task | Status | Evidence |
| --- | --- | --- | --- |
| 1 Audit | Read backend, agents, planner, LLM, frontend, data | done | AUDIT_REPORT.md |
| 1 Audit | Trace the production flow | done | ARCHITECTURE.md |
| 2 Critical | Fix audit decision override (stored `keep` overrode risk rule) | done | d_planner.stricter_action, tests |
| 2 Critical | Fix planner score that lost to both baselines | done | SCORE_DEFAULTS, ablation_5date.json |
| 2 Critical | Fix brief-fit inconsistency between live app and benchmark | done | c_audit._auditor_vectorizer, test |
| 2 Critical | Preserve custom brief on budget change | done | llm_service, AskRequest, AskDrawer, tests |
| 2 Critical | Make Trend Scout contribution explicit and evidence-based | done | trend_factor, tests |
| 2 Critical | Add validated agent/plan contracts | done | contracts.py, check.py, tests |
| 2 Critical | Explicit LLM fallback and brief validation | done | llm_service, tests |
| 2 Critical | Run 7-configuration five-date ablation | done | outputs/ablation_5date.json |
| 3 ML | Audit Intel features and evaluate alternatives | partial | Existing evaluation read; no retraining in this pass |
| 3 ML | Improve Intel model | not done | Needs full retrain and new risk of overfit |
| 3 ML | Trend Scout improvement experiments | not done | Baseline result preserved (4.6 vs 1.0 vs 2.0) |
| 3 ML | Auditor improvement experiments | not done | Baseline result preserved (7.95–8.10 vs 2.0–2.7) |
| 3 ML | LLM baseline on 200 final posts | done | `experiments/llm_baseline.py`, `outputs/llm_baseline.json` (Intel 0.8105, prompt A 0.8946, prompt B scored in `prompt_variants`) |
| 3 ML | Larger planner evaluation | done | `experiments/walkforward_eval.py`, `experiments/extended_eval.py`, `outputs/ablation_9date.json` (9 weekly dates) |
| 3 ML | Rebuild agent outputs at each plan date (walk-forward fix) | done | `walkforward.py`, `d_planner.backtest_dates`, `tests/test_planner.py` |
| 4 Integration | Full pipeline test | done | tests/test_integration.py |
| 4 Integration | Planted fault changes the plan | done | test_planted_fault_removes_the_flagged_creator_from_the_plan |
| 4 Integration | Budget change keeps brief | done | tests/test_llm.py, backend/tests/test_api.py |
| 4 Integration | Topic exclusion and risk tolerance in Q&A | done | llm_service, tests/test_llm.py |
| 5 Engineering | Fix pytest collection | done | test_day2.py |
| 5 Engineering | Add contracts/tests (backend, ML artifact, integration, LLM) | done | tests/, backend/tests/ |
| 5 Engineering | Regenerate scoreboard cache | done | outputs/scoreboards_cache.json |
| 5 Engineering | README, DATA_NOTE, MODEL_CARD, docs | done | root markdown files |
| 5 Engineering | Docker / deployment config | done | Dockerfile.backend, frontend/Dockerfile, docker-compose.yml, `.dockerignore` files (not built here) |
| 5 Engineering | Browser smoke test | done | scripts/browser_smoke.mjs (16/16 passed) |
| 6 Frontend | Keep Ledger redesign on all 4 pages | done | Earlier verified screenshots |
| 6 Frontend | Typography: Geist Mono for data/mono labels, Geist body, Bricolage display | done | `frontend/app/layout.tsx`, `globals.css`, chart ticks |
| 6 Frontend | Send brief with Ask questions | done | PlanResults/AskDrawer/api.ts |
| 6 Frontend | Typecheck, lint, production build | done | tsc 0, eslint 0, next build 0 |
| 7 Deliverables | Report (PDF) | done | REPORT.md, REPORT.pdf |
| 7 Deliverables | Two-minute demo script | done | DEMO_SCRIPT.md |
| 7 Deliverables | Demo video | done | DEMO.mp4 (silent walkthrough, live screenshots + captions) |
| 7 Deliverables | Final self-evaluation | done | REPORT.md section 7 |

## Commands to reproduce

```bash
python run_all.py
python check.py
python reproduce.py
python experiments/planner_experiments.py
python experiments/planner_experiments2.py
python experiments/llm_baseline.py
python experiments/walkforward_eval.py 9
python experiments/extended_eval.py
python -m pytest tests backend/tests -q
cd frontend && npx tsc --noEmit && npx eslint . && npm run build
node scripts/browser_smoke.mjs
node scripts/record_demo.mjs
python scripts/make_report_pdf.py
```
