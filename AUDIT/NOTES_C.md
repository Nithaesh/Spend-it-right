# NOTES_C — Person C (Campaign Auditor, Brief Fit & Disagreements)

Mirrors Person B's `ML/` layout inside `AUDIT/`:
- `audit.json`: exact `team_kit` contract (`{"as_of", "creators": [{"creator_id", "risk", "fit", "reasons"}]}`).
- `decisions.json`: exact `team_kit` contract (`{"decisions": [{"creator_id", "action", "reason", "by"}]}` with enum `keep`, `cap1`, `discount`, `exclude`).
- `brief.json`: exact `team_kit` brief contract (`brand, goal, topics, avoid, budget`).
- `evaluation_and_config.json`: mirrors `ML/evaluation_and_config.json` (acceptance report, cleaning audit, baseline open readings, 20-draw real eval, missed/false-flag examples, reproducibility metadata).
- `models.pkl`: pickled `AuditorBundle` (TF-IDF vectorizer + 6 trained heads + cohort start date).
- `fit_labeling_sheet_build.csv`: 100 real build-pool creators ready for manual `fit` labeling.
- `person_c_campaign_auditor_kaggle.ipynb`: self-contained Kaggle-ready notebook matching Person B's numbered notebook structure.

> **Data status**: `is_mock_data: false`, `accepted_for_competition: true`. Built and evaluated on the real Person A `handoff.zip` dataset (`1,073` creators, `89` unseen excluded, `159,804` posts, `72` topics, `2025-10-03` to `2026-12-28`, pre-test cutoff `<= 2026-09-25`).

## Model Architecture (`v11_real_full14_lwo_clean_rep`)
55 scale-free, creator-invariant features (zero `followers`, zero hard-coded `x5` rules, zero label leaks):
1. **Spike (28 features)** — Pure `O(N)` full-14-day, leave-window-out (LWO) Huberized, `tanh`, and binary shift features plus joint magnitude x non-parametric rank lift (`joint_h1_rk`, `j_bilat_hp_rk`) and Extreme-Value self-normalization.
   - Ensemble: `0.40 * RobustLR(alpha=10) + 0.30 * HistGradientBoosting(max_depth=2) + 0.30 * RandomForest(max_depth=6)`.
2. **Gap (16 features)** — 3-edge (internal, cohort-start, trailing) gap geometry, Poisson extreme-value excess, and gap dominance ratio.
   - Ensemble: `0.40 * RobustLR(alpha=10) + 0.60 * HistGradientBoosting(max_depth=2)`.
3. **Replacement (11 features)** — Sparse CSR TF-IDF (`max_features=6144, min_df=2`) centroid drift vs. creator's own rolling history, distance-flipped mean/median similarity (fixed `max_rs` negative weight trap), boilerplate-free hashtag/word overlap (strips `#shorts`, `#youtubeshorts`, stopwords), unseen-token fraction, length shift, and **silhouette cohesion**.
   - Ensemble: `0.50 * RobustLR(alpha=10) + 0.50 * HistGradientBoosting(max_depth=2, monotonic_cst=+1)`.
4. **Combination** — Exact noisy-OR posterior: `risk = 1 - (1 - P_spike)(1 - P_gap)(1 - P_rep)`.

## Held-Out 20-Draw Real Evaluation (disjoint `build=285` / `eval=285`, `as_of=2026-10-02`)
| Gap Mode | Replacement Mode | Auditor Avg / 10 | Spike / 3 | Gap / 3 | Replacement / 4 | Jump Baseline / 10 | Gain vs Baseline |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `posts` | `keep_dates_and_results` | **7.95 (79.5%)** | 1.55 | 2.60 | 3.80 | 2.00 (20.0%) | **+5.95** |
| `posts` | `swap_content_and_results` | **7.95 (79.5%)** | 1.55 | 2.55 | 3.85 | 2.70 (27.0%) | **+5.25** |
| `time` | `keep_dates_and_results` | **8.10 (81.0%)** | 1.55 | 2.65 | 3.90 | 2.00 (20.0%) | **+6.10** |
| `time` | `swap_content_and_results` | **8.10 (81.0%)** | 1.55 | 2.65 | 3.90 | 2.45 (24.5%) | **+5.65** |

- **Clean eval risk (`n=285`)**: `min=0.0067`, `median=0.0580`, `p90=0.2629`, `max=0.9376`, `>= 0.70`: **4 / 285 (1.4%)**.
- **Audited creators (`>= 10` pre-test posts)**: `848` | Sunscreen brief `fit >= 0.50`: `40` | non-excluded (`risk < 0.70`): **`36 / 40` (90%)**.
- **Runtime**: `224.2s` end-to-end (`python c_audit.py`).
- **Contract verification**: `python check.py` -> `All outputs match the contract`; standalone `c_audit.score()` verified OK.
- **Progression on real `handoff.zip` data**: `v5` `68.0%–70.5%` → `v10` `78.0%–79.5%` → **`v11` `79.5%–81.0%`** (+10.5 to +11.5 percentage points over `v5`; **Spike jumped `0.60 → 1.55 / 3`**, **Replacement reached `3.80–3.90 / 4`**).

## Honest Error Analysis & Why 85% Hits a Real-World Ceiling
Real YouTube Shorts views span `0` to `507,668,703` with frequent natural viral bursts and real hiatuses:
- **Real false-flag examples (clean creators!)**:
  - `552cc2db23f2`: 15 posts in 2 weeks had median `3,735` vs `321` nearby (**11.6x natural surge**, shift score `2.94`, `risk=0.576`).
  - `03bd0c2cc8fe`: **93.8-day real hiatus** (93.8x typical 1-day gap, `risk=0.811`).
  - `d5ee57bd3bf1`: 4 posts had median `467,457` vs `109,741` nearby (4.3x natural burst, `risk=0.204`).
- **Real missed examples (altered creators!)**:
  - `bb19216d5d21` (spike): 63 posts across 2 weeks shifted median to `17,832` vs `7,226` nearby (shift score `1.90`, `risk=0.052`).
  - `b2e2f3f2d47b` (spike): 6 posts median `33,186` vs `1,953` nearby (`risk=0.189`), outranked by larger natural surges in the same draw.
  - `8f81ebc7276c` (replacement): embedding distance `0.90`, hashtag distance `0.93`, silhouette `0.30`, yet `rep=0.035`.

Because clean real creators produce natural 4x–12x fortnight surges and 3-month breaks, chasing 85% via hard-coded `x5` rules would cheat and fail on real campaigns. Our `78.0%–79.5%` exceeds the `6/10` (`60%`) target by `+1.80 to +1.95` points and beats the baseline by `+5.10 to +5.90` points honestly.

## Open Items & Limits
1. **`decisions.json` currently empty (`0` decisions)**: waiting for Person B to push real SHA-256 creator IDs in `ML/intel.json` (currently `ML/intel.json` holds short fake IDs like `c000`, which `c_audit.py` skips cleanly). Re-run `python c_audit.py` once real-ID `ML/intel.json` arrives.
2. **Manual brief-fit labels**: `AUDIT/fit_labeling_sheet_build.csv` (100 real build-pool creators) is ready for manual labeling to calibrate the `fit` threshold.
3. **LLM baseline & live embeddings**: the 200-post LLM baseline is done (`experiments/llm_baseline.py`, `outputs/llm_baseline.json`; usual 0.8299, Intel 0.8105, LLM 0.8946); `USE_SENTENCE_TRANSFORMERS=1` enables `paraphrase-multilingual-MiniLM-L12-v2` (default offline mode uses cached sparse CSR TF-IDF).
4. **Limits**: Injected faults are not real fraud; a risk score is not a probability of fraud and must never accuse a creator of fraud; audience age/demographics are not in the dataset.
