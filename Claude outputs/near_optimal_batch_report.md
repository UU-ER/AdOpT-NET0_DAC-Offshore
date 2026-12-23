# Near-optimal re-pricing with batch ORACLE, one exploration per capture target (small NL model)

Readable version: [near_optimal_batch_explained.md](near_optimal_batch_explained.md). Learnings log: [near_optimal_batch_learnings.md](near_optimal_batch_learnings.md) (B1–B12).
All numbers: `dac_offshore/results/near_optimal_repricing/Run_1/analysis_batch.json`, made by `main_dac_offshore_repricing_analysis_batch.py`. ORACLE comparison numbers: `analysis.json` of the same run, i.e. the E7 exploration from branch `near-optimal-repricing`.
Costs in M€/yr (`var_npv` is one year of annualised cost), capacities in t CO₂/yr, tolerances in scaled units (fraction of each axis's range).

## 1. Summary

- **Batch ORACLE works on the small model, and all three one-target explorations converged.**
  - Q_min took 13 iterations and 83 solves; Q_mid and Q_max took 19 iterations and 107 solves each.
  - Each exploration took 4.7–6.6 min including model setup, with 4 worker processes.
- **Re-pricing errors.** 54 comparisons with direct re-optimisation:
  - 0 violations: no result flagged exact is outside [LB − δ, UB + δ], no UB is below the truth, and rule 3 was never wrong.
  - Where flagged exact, UB − direct ≤ **0.15 M€/yr**. That is the same order as ORACLE E7 (≤ 0.2), and it also holds for the 37 questions that were not queued.
- **Bounds 16–47× tighter than with ORACLE over a range of targets.**
  - δ = tol·range(C) is **2.6 / 7.7 / 7.0 M€/yr** at Q_min / Q_mid / Q_max, against 123 M€/yr for ORACLE E7 and 540 for the main ORACLE run.
  - The spec's resolution check δ ≤ ¼ (C_on − C*) = 8.6 / 12.9 / 13.6 M€/yr now **passes at all three targets**. It failed by 14–63× before.
- **None of ORACLE's numerical failures appear.**
  - There are no duals and no nearest-point solves.
  - The only numerical issue was support values slightly below known inner points: up to 3e-4 scaled, 7–16 per run. Raising them to the best inner point fixes it (B4).
- **The sampled stopping test is optimistic.**
  - Batch stopped when the largest gap over 1000 sampled directions was below 0.05 (final 0.034–0.039).
  - The certified worst-case l∞ distance, from ORACLE's max-min problem on the final approximation, is **0.051 / 0.090 / 0.086**, i.e. up to 1.8× tol (B6).
  - All δ in this report use the certified value.
- **Speed-up from parallel solving: 3.2–3.4×.**
  - Batch wall time was 101 / 163 / 148 s against 333 / 562 / 471 s of summed solve time.
  - Sampling the 1000 gap directions adds about 5 s per iteration. That overhead does not grow with model size.
- **Spec claims tested again.**
  - ξ_first from the inner edge is 1.0987; bisection gives 1.0984–1.0992.
  - κ* from the region is 0.32; direct runs put it in (0.2, 0.4).
  - ξ < 1 at Q_min is correctly flagged conservative below ξ ≈ 0.32, because d_offmax is outside the small region.

## 2. What was implemented

Branch `near-optimal-batch` (from `near-optimal-repricing` at `1643c82f`). pyoNearOpt: `near_optimal_tools` on branch `package_version`, commit `fdfc614` (2026-12-13), with `pypop7` installed for `batch_oracle`.

| Commit | Content |
|---|---|
| `1643c82f` | (on `near-optimal-repricing`) working state before this work: old reports, explainer, helper modules |
| `a62a365f` | package_version API, `--cap target`, batch ORACLE with worker pool, question queue, support-value floor, analysis script, tests; old reports removed |
| `25395e0b` | reports and figures |
| `f668f7d4`, `faa6afd2` | wrapper refactored; helpers and ORACLE safeguards in `adopt_net0/wrappers/near_optimal_utilities.py` |
| later | DAC near-optimal tools moved into the package `dac_offshore/near_optimal/`; main script reduced to the command line |

**Files** (paths after the cleanup; the package `dac_offshore/near_optimal/` holds `costs`, `caps`, `variables`, `model_setup`, `checks`, `methods`, `workers`, `exploration` and `repricing`, see its `__init__.py`):
- `adopt_net0/wrappers/near_optimal.py`
  - New pyoNearOpt API: `approximation(use_bigM=…, lp_solver=…)`.
  - The explorer now also works on an unsolved model (`y_optimum` is NaN), which the worker processes need.
  - New `floor_support_values`: support values are raised to max d·z of the known points, and every correction is saved as `support_corrections`.
- `dac_offshore/near_optimal/caps.py`: `FlatCostCap` (C ≤ C_ref + (1 + ε)·ΔC*(q), same interface as `RisingCostCap`) and `cost_cap_from_dict`.
- `dac_offshore/near_optimal/workers.py` (new): `SupportPool`.
  - k spawn processes, each building its own model and `NearOptimalExplorer` with the same region (positive emission limit, Q ≥ q, cap).
  - `batch_support_function` solves k directions in parallel and records the points in the main explorer.
- `dac_offshore/near_optimal/repricing.py`: re-pricing without a Q axis (Q ≥ q holds for every design of a one-target exploration).
- `main_dac_offshore_explore_near_optimal.py` (command line; the code is in `dac_offshore/near_optimal/exploration.py` and `methods.py`):
  - `--cap target --q_mt`: flat cap, 5 axes (NPV, S_on, S_off, K_pipe, Cu).
  - `--epsilon_rule on|on_offmax`: ε = 1.5 × the all-onshore gap, or 1.5 × the larger of that gap and the d_offmax gap.
  - `--method oracle|batch`, with `--workers`, `--worker_threads`, `--batch_size`.
  - `--queue default|json`: re-pricing questions as support directions before the exploration.
  - `oracle(distance_solver=…)` (renamed argument); `stop_reason` and `converged` are saved.
  - Rule-1 checks at Q ≥ q for a flat cap.
  - The probabilistic method was removed: `prob_direction_explore` no longer exists in pyoNearOpt.
- `main_dac_offshore_repricing_experiments.py`: new step `explore_target`, with a worker builder for the small model.
- `main_dac_offshore_repricing_analysis_batch.py` (new): comparisons, certified distance, plots.
- `tests/test_near_optimal_repricing.py`: 14 tests, all passing. New: flat cap, re-pricing without a Q axis, the question direction maximises at the re-priced optimum, the support-value floor.

**Batch settings:**
- `batch_oracle(strategy_mode="sampling", batch_size=4, tolerance_explore=0.05, convergence_mode="gap", use_bounding_box=False, n_jobs=4, seed_rng=0)`.
- The bounding box comes from `compute_bounds` (exact), so it is not explored again.
- Gurobi: `{"Crossover": -1}`, 2 threads per worker (B5).

**Question queue:** ξ ∈ {0.5, 0.8, 1.2, 1.5, 2.0}, π ∈ {0.5, 1.5}, κ ∈ {0.5, 0.8}. These 9 support solves run before the exploration. The direction is d = −(w ∘ width)/‖·‖, where w is the re-priced cost on the unscaled axes, so the maximiser is the re-priced optimum over the region.

**Small model (as before):** run `Run_1`, nodes NL1, NL2, NL_D, NL_F, NL_A, 1 typical day, climate year 1995. The references come from `references.json`.
```
python main_dac_offshore_repricing_experiments.py explore_target --run Run_1 --q_mt 0.4653 --epsilon_rule on \
  --references_json <Run_1>/references.json --method batch --workers 4 --max_iterations 200 \
  --subfolder batch_qmin --label batch_qmin            # Q_mid 1.1632 / Q_max 1.8611 with --epsilon_rule on_offmax
python main_dac_offshore_repricing_experiments.py truth --run Run_1 --cases <Run_1>/truth_cases_batch.json --out truth_main
python main_dac_offshore_repricing_analysis_batch.py --run Run_1
```

**Full model (one climate year, one target):**
```
python main_dac_offshore_explore_near_optimal.py --cap target --q_mt 2 --epsilon_rule on --method batch \
  --workers 4 --worker_threads 2 --batch_size 4 --queue default --tolerance 0.05 --max_iterations 200 \
  --solver_options '{"Crossover": -1}' --typical_days <N> --extreme_periods --climate_year 1995 --baseline_run <Run_k>
```
- Without `--references_json` the script first solves C_ref and, at q, C*, C_on, C_offonly, S_off,max and C_offmax: 6 penalised solves.
- Memory: 1 + k copies of the model. ORACLE stays available as `--method oracle`, for both `--cap rising` and `--cap target`. On the new package both ORACLE modes were run for 3 iterations on the small model (rising cap ε = 0.286: 232 s; one target at Q_min: 123 s), without errors. They were not run to convergence, so no new ORACLE numbers are reported.

## 3. Setup and numbers per target

| | Q_min | Q_mid | Q_max |
|---|---|---|---|
| q (Mt/yr) | 0.4653 | 1.1632 | 1.8611 |
| ε rule | on (d_offmax gap 0.954 excluded, B2) | on_offmax | on_offmax |
| ε | 0.0907 | 0.0588 | 0.0345 |
| cap (M€/yr) | 4630.5 | 5550.9 | 6447.9 |
| cost range in the region (M€/yr) | 51.5 | 85.5 | 81.3 |
| S_off range (Mt/yr) | 0–0.53 | 0–1.2 | 0–1.2 |
| iterations / stop | 13 / tol | 19 / tol | 19 / tol |
| model solves recorded (incl. 1 optimum, 10 bounds, 11 rule-1 region, 9 queued) | 83 | 107 | 107 |
| final sampled gap | 0.039 | 0.039 | 0.034 |
| **certified l∞ distance** | **0.051** | **0.090** | **0.086** |
| δ = tol_cert·range(C) (M€/yr) | **2.6** | **7.7** | **7.0** |
| inner points / cuts | 68 / 71 | 84 / 95 | 90 / 95 |
| support-value corrections (count / max, scaled) | 7 / 3e-12 | 14 / 1.8e-6 | 16 / 3.0e-4 |
| time: setup (bounds, rule 1) / queue / exploration / total (s) | 79 / 18 / 171 / 280 | 97 / 19 / 266 / 395 | 82 / 18 / 247 / 362 |
| batch wall vs summed solve time (s) | 101 vs 333 (3.3×) | 163 vs 562 (3.4×) | 148 vs 471 (3.2×) |

Rule 1 per target (region extreme vs feasible extreme, at Q ≥ q):

| Direction | Q_min | Q_mid | Q_max | Covers |
|---|---|---|---|---|
| S_off,min = 0 | holds | holds | holds | ξ > 1 |
| S_off,max = 1.2 Mt | **fails** (0.53 in region) | holds | holds | ξ < 1 |
| K_pipe,min | holds | holds | holds | π > 1 |
| K_pipe,max (feasible 110 bn) | fails | fails | fails | π < 1 (unattainable, as before) |
| K_DAC,max (feasible 7.4 bn) | fails | fails | fails | κ < 1 (unattainable, as before) |

## 4. Results

### 4.1 All comparisons

54 direct runs at the three targets: the old `truth_main.json` plus 13 new runs at Q_mid and Q_max. Of the 54 questions, 17 were queued. Full table in `analysis_batch.json["comparisons"]`.

| | Q_min (26) | Q_mid (13) | Q_max (15) |
|---|---|---|---|
| flagged exact | 23 | 13 | 15 |
| max UB − direct where exact (M€/yr) | 0.054 | 0.152 | 0.058 |
| max UB − LB where exact (M€/yr) | 7.8 (ξ = 0.4, κ = 0.4) | 8.5 (ξ = 0.4) | 2.7 (ξ = 1.1) |
| flagged conservative | ξ = 0.2, 0.3; κ = 0.2 | – | – |
| UB − direct where conservative (M€/yr) | 21.3 / 1.3 / 21.3 | – | – |
| violations (exact outside [LB − δ, UB + δ], UB < truth − δ, rule 3 wrong) | 0 | 0 | 0 |

- **Queued vs not queued.** Queued questions are exact by construction: UB − LB = 0, UB = direct within 1 k€. The largest error among the non-queued exact cases is 0.15 M€/yr (Q_mid, ξ = 0.4). The approximation therefore does more than just answer the queued questions.
- **UB slightly below the direct result at Q_max for ξ < 1** (by 0.07–0.12 M€/yr). This is ground-truth noise: the direct runs use barrier without crossover, about 2e-5 relative (learnings L22 of the old log). It is far inside δ.
- **Conservative cases.**
  - At Q_min the one-target region contains at most 0.53 Mt offshore. The true optimum at ξ = 0.2 has 0.79 Mt.
  - The cap binds and the flag is right. The error, 21.3 M€/yr, is larger than in ORACLE E7 (3.9), because ε is 0.091 instead of 0.286 (B2).

### 4.2 Comparison with ORACLE over a range of targets (E7)

| | ORACLE E7 (range Q_min–Q_max, rising cap) | Batch, one target each |
|---|---|---|
| ε | 0.286 (one value for all targets) | 0.091 / 0.059 / 0.035 |
| explorations | 1 | 3 |
| convergence | certified 0.049 | sampled < 0.05; certified 0.051 / 0.090 / 0.086 |
| model solves | 116 | 83 + 107 + 107 = 297 |
| ORACLE / batch time (s) | 961 (one solve at a time) | 171 + 266 + 247 = 684 (4 in parallel) |
| δ = tol·range(C) (M€/yr) | 123 | 2.6 / 7.7 / 7.0 |
| spec check δ ≤ ¼ gap | fails 14× | passes |
| max UB − direct where exact (M€/yr) | 0.2 | 0.15 |
| invalid dual cuts | 32 of 34 (corrected by validation solves) | n/a (no duals) |
| other numerical safeguards used | nearest-point retry, inner-hull check, separation fallback | support-value floor (37 corrections, ≤ 3e-4) |
| ξ < 1 at Q_min | conservative below ξ ≈ 0.3 (region S_off,max 0.72 Mt) | conservative below ξ ≈ 0.32 (0.53 Mt) |
| Q-dependence between targets | yes (slices, but without the tol bound, old L17) | no |

Point-by-point errors: [accuracy_batch_vs_oracle.png](near_optimal_batch_figs/accuracy_batch_vs_oracle.png). Batch is equal or better on 24 of the 26 shared questions. The exceptions are the two conservative cases at Q_min (ξ = 0.2, 0.3), where the smaller ε makes UB worse.

### 4.3 Break-even and DAC cost (Q_min)

| | Direct runs | Batch inner | Batch outer | ORACLE E7 inner |
|---|---|---|---|---|
| ξ_first | 1.0984–1.0992 (bisection) | **1.0987** | 1.132 | 1.093 |
| ξ_max(0.2 Mt) | 1.0989 | 1.0987 | 1.105 | 1.093 |
| ξ_max(0.4 Mt) | 1.0987 | 1.0986 | 1.100 | 1.093 |
| edge slope beyond 0.44 Mt → ξ below which more offshore pays | 1 − 572/841 = 0.32 | 0.322 (ξ_sat of the region) | 0.50 | – |
| κ* | ∈ (0.2, 0.4) | 0.32 | – | 0.30 |

- The inner edge matches the direct runs to 0.03 %. ORACLE E7 was within 0.6 %.
- The outer edge remains a poor estimator of slopes (old E11): inner and outer do not bracket break-evens.
- Plots: [lower_edge_qmin_batch.png](near_optimal_batch_figs/lower_edge_qmin_batch.png) and [dac_cost_scan_qmin_batch.png](near_optimal_batch_figs/dac_cost_scan_qmin_batch.png).

### 4.4 Plots

- [offshore_vs_xi_batch.png](near_optimal_batch_figs/offshore_vs_xi_batch.png): offshore capacity against ξ at the three targets, with the 10 M€/yr band, the exact/conservative flags and the direct runs.
- [convergence_batch.png](near_optimal_batch_figs/convergence_batch.png): largest sampled gap per iteration, and the certified distance at the end.
- [accuracy_batch_vs_oracle.png](near_optimal_batch_figs/accuracy_batch_vs_oracle.png): UB − direct per question, batch vs ORACLE E7.
- [lower_edge_qmin_batch.png](near_optimal_batch_figs/lower_edge_qmin_batch.png), [dac_cost_scan_qmin_batch.png](near_optimal_batch_figs/dac_cost_scan_qmin_batch.png).

## 5. Problems and open questions

1. **The stopping test is not a certificate (B6).**
   - With `convergence_mode="gap"` the run stops on the largest of 1000 sampled directions, and the certified distance was up to 1.8× larger.
   - Recommendation: after convergence, compute the certified distance once (one max-min MIP, 3–4 s here) and report it.
   - Alternatively, use `tolerance_explore = tol / 2` if a certified tol is required.
2. **Support solves need accurate optimisation (B4, B5).**
   - Without crossover, a queued support value came out 1.8e-6 below a known inner point, and pyoNearOpt rejected the cut.
   - Separately, Gurobi returned status "other" in a rule-1 solve at Q_max.
   - With crossover and the support-value floor both runs worked, at about 2× the solve time (Q_min: 280 s instead of 133 s).
   - On the full model, test whether the floor alone suffices without crossover.
3. **The setup is serial.** Bounds (10), rule-1 checks (17) and the start solve take 79–97 s of the 280–395 s here. These are independent solves that could go through the worker pool too: an easy change, and on the full model it matters more.
4. **One target loses the Q-dependence.** Thresholds between targets need more explorations. For 2–3 targets the trade is good; for a curve over Q it is not.
5. **ξ < 1 at the lowest target.** It still needs rule 3 plus direct runs: d_offmax (idle platforms) is 95 % above the optimum and outside any small region.
6. **Cost on the full model, per target:**
   - about 6 references, 1 start, 10 bounds, 17 rule-1 and 9 queued solves, plus 4 × (13–20) batch solves: about 110 solves;
   - with 4 workers, about 33 serial plus 25 parallel rounds, i.e. about 60 solve-times of wall time;
   - ORACLE over a range needed 2–3 solves per iteration, one after another, for 100–400 iterations.
   - This is untested on the full model. Memory is 5 model copies.
7. **Not done:** batch over the rising-cap range (for a like-for-like comparison with ORACLE on the same region); `strategy_mode="bbo"`; worker counts other than 4.

## 6. Corrections to `offshore_markup_from_near_optimal_space.md`

The corrections of the earlier report still apply: most offshore ≠ least onshore; rule 1 at Q(d) = Q for a rising cap; cheapest extremes as inner points; rule 1 unattainable for decreases; break-evens not bracketed; tolerance rule; duals; units; ξ and κ combination. New or sharpened by this work:

1. **§13 tolerance rule:** one exploration per target meets it with tol = 0.05 (δ = 2.6–7.7 against ¼ gap 8.6–13.6 M€/yr). The spec should recommend one-target explorations for the siting question, and keep the rising cap for questions about the Q-dependence.
2. **§13 ε:** choose ε per target. Take d_offmax into account only where it is cheap: here 0.039 at Q_mid, versus 0.954 at Q_min.
3. **§13 method:** a support-function method with explicitly queued question directions is an alternative to ORACLE. It has no duals and runs in parallel, but its stopping test is statistical, so report the certified distance separately.
4. **§12 point 7:** "report the accuracy" should be the certified distance (or UB − LB per question), not the method's own stopping value.
