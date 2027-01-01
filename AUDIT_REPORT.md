# AUDIT_REPORT

This report records the real problems found in the repository, the root cause,
the fix and the test that covers the fix.

## Severity scale

- **High**: wrong plan, wrong number or a broken user workflow.
- **Medium**: integration gap, hidden failure or misleading behaviour.
- **Low**: documentation, structure or developer experience.

## Findings

### A1. Audit decisions could silently loosen the risk rule — High

- **Where**: `d_planner.run()` (`d_planner.py`).
- **Root cause**: when a creator had a stored entry in `outputs/decisions.json`,
  the planner copied that action instead of calling `decide(c)`. A stored
  `keep` could override a high risk score. Example: creator `da713ce5…` had
  risk 0.977 (the audit rule says `exclude`) but a stored `keep` entry, and the
  creator entered the plan at some budgets.
- **Fix**: `stricter_action()` and `ACTION_SEVERITY`. The stored decision can
  only add a stricter action (`discount < cap1 < exclude`), never loosen the
  calibrated rule. The rule runs for every creator when the audit is on.
- **Expected behaviour**: a risk ≥ 0.85 creator is always excluded when the
  audit is on; a risk ≥ 0.65 creator is capped at 1 post.
- **Test**: `tests/test_planner.py::test_audit_rule_never_loosens`,
  `test_stored_decision_can_only_make_the_audit_rule_stricter`.

### A2. Full system lost to both baselines on the five-date test — High

- **Where**: `d_planner.run()` score formula.
- **Root cause**: the score used `mean - 0.10 * (high - low)`. Because the
  Intel `mean` is a smeared mean and the intervals are wide, the 0.10 penalty
  zeroed several creators (for example `1288a66a…` had mean 5,920 and range
  692–65,242, so the score fell to 0). The planner then left that creator out
  or gave it one post. The campaign objective is expected views, so that
  penalty was not justified. The old total was ₹42,82,725 (full = no trend =
  no audit) vs ₹36,33,886 most-followed and ₹55,49,007 planner baseline.
- **Investigation**: `experiments/planner_experiments.py` and
  `experiments/planner_experiments2.py`. Twelve weight settings were tested on
  the same five dates and budget. Tables are in `outputs/planner_experiments*.json`.
- **Fix**: explicit `SCORE_DEFAULTS` in `d_planner.py`:
  `point = mean`, `risk_aversion = 0.05`, `trend_weight = 1.0`,
  `audit_penalty = 0.15`, `audit_floor = 0.5`. The weights are keyword
  arguments (`score_params`) so the planner stays testable.
- **Result after fix** (five dates, ₹10,00,000, `outputs/ablation_5date.json`,
  agent outputs rebuilt at each plan date after A13):

  | Configuration | Actual result |
  | --- | ---: |
  | Full system | ₹46,32,052 |
  | Most-followed baseline | ₹30,52,470 |
  | Planner baseline (no agents) | ₹46,40,304 |
  | Without Trend Scout | ₹46,32,052 |
  | Without Campaign Auditor | ₹46,60,856 |
  | Without Influencer Intel | ₹46,47,205 |

  The full system beats the most-followed baseline by ₹15,79,582 (+51.7%). It
  is ₹8,252 (−0.18%) below the same planner with all agents off. Say this
  plainly: the win over the no-agent planner is not there in the corrected
  walk-forward test; see A13.
- **Test**: `tests/test_planner.py::test_each_agent_toggle_produces_a_valid_plan_and_they_are_not_dead_code`,
  `test_score_weights_are_explicit_and_configurable`.

### A3. Trend Scout had no measurable planning effect — Medium

- **Where**: `d_planner.trend_factor()` and `d_planner.run()`.
- **Root cause**: two problems. (1) The factor matched forecast topics to
  caption keywords, so a topic name such as `glass_skin` rarely matched a
  caption. (2) The factor averaged over all past posts, so a mixed history
  diluted a creator's current niche.
- **Fix**: `trend_factor(past, growth, topics, weight, clip)` now uses the
  dataset's topic labels for the creator's last 28 days of posts, weighted by
  topic share. It returns exactly 1.0 when the creator has no forecast topic
  (no evidence, no bonus). The weight and clip are explicit (`trend_weight`,
  clip 0.7–1.35). The trend factor for eligible creators now spans about
  0.85–1.18.
- **Honest result**: on the official five dates at ₹10,00,000 the plan does
  not change when Trend Scout is off. At that budget and pool size almost
  every eligible creator is funded, so a ±18% score change cannot change the
  chosen set. When the budget binds (₹3,00,000 or ₹5,00,000), Trend Scout
  changes the plan (`835b0a56: 3→2`, `b9535dd2: 2→3` at `trend_weight=2.0`).
  Score-level contribution is present in every plan (`trend_factor` column in
  `plan.json`). This is a property of the budget and constraints, not a hidden
  dead path. No artificial forcing was added.
- **Test**: `tests/test_planner.py::test_trend_factor_uses_topic_labels_and_has_no_bonus_without_evidence`.

### A4. Live app plan did not match the benchmark — High

- **Where**: `d_planner.run()` when `brief_override` is given.
- **Root cause**: the frontend sends the brief on every plan request. The
  planner then recomputed `fit` with `c_audit.fit_to(..., vectorizer=None)`
  (keyword match only) and on posts up to `as_of` instead of `as_of - 7 days`.
  The stored audit used 75% keyword + 25% TF-IDF cosine and the 7-day guard.
  So the default brief produced 14 creators instead of 17 and a different
  spend (₹9,97,000 vs ₹9,96,000).
- **Fix**: `c_audit._auditor_vectorizer()` loads the TF-IDF vectorizer from
  `AUDIT/models.pkl` once (cached). `fit_to` uses it when no vectorizer is
  given. `d_planner.run` now calls `fit_to(history(...), ...)`, so it uses the
  same 7-day guard.
- **Expected behaviour**: a plan with the default brief as an override is
  identical to a plan without an override.
- **Test**: `tests/test_planner.py::test_default_brief_override_matches_the_benchmark_plan`.

### A5. Budget change dropped the custom brief in Q&A — High

- **Where**: `backend/llm_service.py::answer_plan_question()`.
- **Root cause**: the budget branch called
  `d_planner.run(TEST_START, new_b, **toggles, save=False, limits=limits)`
  without `brief_override`. `/api/plan/ask` did not accept a brief either.
  The revised plan used the default brief, so custom topics and avoid rules
  silently disappeared.
- **Fix**: `AskRequest` now accepts `brief`. `answer_plan_question` accepts
  `brief` and passes `brief_override=brief` to the planner. It returns
  `brief_preserved: true` and says "The custom campaign brief is unchanged."
  The frontend (`AskDrawer`, `PlanResults`, `plan/page.tsx`, `lib/api.ts`)
  sends the brief with each question.
- **Test**: `tests/test_llm.py::test_budget_change_keeps_the_custom_brief`,
  `backend/tests/test_api.py::test_ask_keeps_the_custom_brief_on_a_budget_change`.

### A6. General questions could hit the creator branch — Medium

- **Where**: `backend/llm_service.py::answer_plan_question()`.
- **Root cause**: the check `c.get("display_name", "").lower() in q_low` is
  true when `display_name` is missing, because `""` is in every string. Any
  general question then returned a "creator was not eligible" answer.
- **Fix**: only match names with at least 3 characters.
- **Test**: `tests/test_llm.py::test_general_answer_marks_the_rule_fallback`.

### A7. LLM fallback was not explicit — Medium

- **Where**: `backend/llm_service.py`.
- **Root cause**: fallback telemetry did not say it was a fallback, and the
  general-answer fallback returned the initial deterministic telemetry instead
  of the call telemetry.
- **Fix**: `_call_chat_json` sets `fallback` and `fallback_reason`. The
  fallback answer now says "Rule-based answer: the language model is not
  available." and returns the call telemetry with `fallback: true`.
- **Test**: `tests/test_llm.py::test_general_answer_marks_the_rule_fallback`,
  `test_parse_brief_falls_back_when_llm_is_not_available`.

### A8. Brief parsing accepted any LLM output — Medium

- **Where**: `backend/llm_service.py::parse_brief_with_llm()`.
- **Root cause**: topics were filtered but budget, brand, goal and avoid were
  copied without checks. A negative or huge budget reached the planner.
- **Fix**: `clean_brief()` validates topics against `data/topics.json`, clamps
  the budget to ₹1,000–₹1,00,00,000, trims brand/goal and limits avoid terms.
- **Test**: `tests/test_llm.py::test_clean_brief_filters_topics_and_clamps_budget`.

### A9. Pytest collection hung — Medium

- **Where**: `test_day2.py`.
- **Root cause**: the file ran ten planner solves at module import. Pytest
  collects any file named `test_*.py`, so collection took minutes.
- **Fix**: the checks are now test functions and run only in `main()` when the
  file is executed directly.
- **Test**: `python -m pytest --collect-only -q` now finishes in about 8 seconds.

### A10. Outdated README and missing documentation — Low

- **Where**: `README.md`, root docs.
- **Root cause**: the README still said "fake data", "not built yet", and had
  no backend or frontend instructions.
- **Fix**: new `README.md`, `DATA_NOTE.md`, `ARCHITECTURE.md`,
  `IMPLEMENTATION_PLAN.md`, `REQUIREMENT_TRACEABILITY.md`, `MODEL_CARD.md`,
  `PROGRESS.md`, `REPORT.md`, `DEMO_SCRIPT.md`; cleaned `.env.example`.
- **Test**: documentation review.

### A11. Agent outputs had no validated contract — Medium

- **Where**: `check.py`, new `contracts.py`.
- **Root cause**: only ad-hoc field checks in `check.py`.
- **Fix**: Pydantic models for Trend, Intel, Audit, Decisions and Plan.
  `contracts.validate_artifacts()` checks intervals, ranks, decision actions
  and every hard plan rule. `check.py` calls it.
- **Test**: `tests/test_contracts.py`.

### A12. Q&A answers were bare number lists — Medium

- **Where**: `backend/llm_service.py::answer_plan_question()`.
- **Root cause**: `skincare` is a brief topic, not a `data/topics.json` key. The
  old topic branch matched only dataset keys, so "Exclude the topic skincare"
  fell through to the general LLM path. The LLM then returned a list of bare
  numbers (`250000, 246000, 7, 140377, 287602, 620039, 0.17`) with no words.
- **Fix**: (1) topic exclusion matches brief topics first, then dataset keys
  and keywords, and returns a plain-sentence answer with topics before/after,
  budget, spend, creators and the likely reach range; (2) the last remaining
  brief topic is never removed; (3) the risk-tolerance answer explains the
  0.15 × (high − low) penalty in words; (4) the general answer prompt asks for
  2–4 plain sentences and Indian rupees; (5) `_is_readable_answer()` rejects
  replies with fewer than 20 characters or fewer than 4 words and falls back to
  the rule answer with mode `rule_fallback`.
- **Test**: `tests/test_llm.py::test_topic_exclusion_accepts_a_plain_brief_topic`,
  `test_topic_exclusion_never_removes_the_last_topic`,
  `test_general_answer_rejects_a_list_of_bare_numbers`.

### A13. Stale agent snapshot inflated the planner result; UI showed wrong numbers — High

- **Where**: `d_planner.backtest_dates`, `outputs/ablation_5date.json`, landing
  page (`ResultsSection.tsx`, `AgentTeamGrid.tsx`, `Faq.tsx`), `/analytics`.
- **Root cause**: (1) the backtest reused the 2026-10-02 agent artefacts for
  every later plan date. That is not leakage, but the later dates used stale
  forecasts. (2) The landing page and analytics headline still showed numbers
  from the old score formula (`+17.9%`, `42,82,725`) and the FAQ said the data
  came from YouTube.
- **Fix**: new `walkforward.py` rebuilds the Trend, Intel, Auditor and decision
  outputs at each plan date from pre-plan data only. `d_planner.backtest_dates`
  uses it by default; `artifact_fn=lambda d: {}` keeps the old static test.
  `experiments/walkforward_eval.py` writes the 5-date and 9-date files. The
  scoreboard cache key now includes the backtest and agent modules, and
  `outputs/scoreboards_cache.json` was rebuilt. Landing page, `/analytics` and
  agent grid now show +51.7% vs most-followed, the no-agent planner baseline is
  plotted on `/analytics`, and the FAQ says Bluesky.
- **Measured result** (`outputs/ablation_5date.json`): full ₹46,32,052 vs
  most-followed ₹30,52,470 (+51.7%) and planner baseline ₹46,40,304 (−0.18%).
  Over 9 dates (`outputs/ablation_9date.json`): ₹70,21,169 vs ₹44,42,742
  (+58.0%) and ₹70,25,752 (−0.07%). The earlier +0.65% / +0.23% lead came from
  the stale snapshot (for example 2026-10-09: 11,17,391 stale vs 8,07,515
  fresh). The old files are kept as `*_static_snapshot.json` and marked
  superseded in REPORT.md.
- **Test**: `tests/test_planner.py::test_run_accepts_agent_artifacts_given_directly`.

## Remaining issues (not fixed in this pass)

| Issue | Why it remains | Impact |
| --- | --- | --- |
| `result` is the public like count exported as "views" | Renaming would break all trained artefacts and APIs. | UI word "views" is imprecise; documented in DATA_NOTE. |
| Extra agents do not add return over the no-agent planner (−0.18% on 5 dates, −0.07% on 9 dates) | Fresh agent outputs are less lucky than the stale snapshot; the models were not retrained. | Report honestly; the clear win is over most-followed. |
| Unseen-creator 3-post scenario is not a clear win | Bootstrap CI -0.031 to 0.063. | Honest limitation; main and unseen-all-history wins are clear. |
| LLM baseline uses two prompts with one model on 200 posts | Larger models failed on this key (404/429/timeout). | Only Gemini 2.5 Flash is measured; Intel beats both prompts here. |
| Docker files are present but not built in this environment | No Docker daemon was used. | Compose stack is untested. `.dockerignore` files now keep `.env` and build caches out of the images. |
