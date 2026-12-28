# NOTES_C — Person C (Campaign Auditor, Brief Fit & Disagreements)

Mirrors Person B's `ML/` layout inside `AUDIT/`:
- `audit.json`: exact `team_kit` contract (`{"as_of", "creators": [{"creator_id", "risk", "fit", "reasons"}]}`).
- `decisions.json`: exact `team_kit` contract (`{"decisions": [{"creator_id", "action", "reason", "by"}]}` with enum `keep`, `cap1`, `discount`, `exclude`).
- `brief.json`: exact `team_kit` brief contract (`brand, goal, topics, avoid, budget`).
- `evaluation_and_config.json`: mirrors `ML/evaluation_and_config.json` (acceptance report, cleaning audit, baseline open readings, validation ablations, 20-draw eval, missed/false-flag examples, reproducibility metadata).
- `models.pkl`: pickled `AuditorBundle` (embedder + build-pool raw distributions + monotonic ECDF calibrator).
- `fit_labeling_sheet_build.csv`: build-pool creators ready for manual `fit` labeling.
- `person_c_campaign_auditor_kaggle.ipynb`: self-contained Kaggle-ready notebook matching Person B's numbered notebook structure.

> **Important**: `is_mock_data: true`. All current scores are on `team_kit` fake data (150 creators, 9,081 posts) — pipeline verification only, never competition results.

## Key Design Decisions
1. **Monotonic ECDF Risk Calibration**: `max(p_spike, p_gap, p_rep)` on 3 uniform percentiles has clean mean ~0.75–0.81, which would cause Person D's `d_planner.py` (`if risk >= 0.7: exclude`) to exclude most clean creators. Passing `max()` through the empirical CDF of unaltered build-pool creators preserves the exact top-10 ranking while calibrating clean creators to Uniform(0, 1) (median ~0.50).
2. **Real `ML/intel.json` Integration**: Disagreement resolution automatically reads Person B's `ML/intel.json` (from branch `B`) when present, falling back to `outputs/intel.json` or `sample_outputs/intel.json`.
3. **Strict Guardrails**: Never uses `followers`, never reads final-test posts (`>= TEST_START`) before freeze, keeps `unseen == 1` out of build/eval, never accuses creators of fraud, and validates every generated number against evidence JSON.
