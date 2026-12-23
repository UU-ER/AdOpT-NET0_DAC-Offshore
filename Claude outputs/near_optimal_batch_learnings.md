# Learnings log: batch ORACLE and one-target explorations

Report: [near_optimal_batch_report.md](near_optimal_batch_report.md). Branch `near-optimal-batch`; pyoNearOpt `package_version` (`fdfc614`).
The learnings of the ORACLE work (L1–L24) are in the history of `near-optimal-repricing` (`Claude outputs/near_optimal_repricing_learnings.md`, commit `1643c82f`). Those still relevant are referred to as "old Lxx".

---

## Top learnings

1. [B6](#b6-the-sampled-stopping-test-is-optimistic-by-up-to-18): the sampled gap that batch_oracle stops on is no certificate. The certified distance was up to 1.8× tol. Compute it once at the end.
2. [B3](#b3-one-target-per-exploration-gives-1647-tighter-bounds-and-passes-the-spec-check): one target per exploration shrinks δ from 123 to 2.6–7.7 M€/yr, and the spec's resolution check passes.
3. [B4](#b4-support-values-can-be-slightly-below-known-inner-points-floor-them): support values can be slightly below known inner points. Floor them, or pyoNearOpt rejects the cut and stops.
4. [B1](#b1-batch-oracle-avoids-every-numerical-failure-of-oracle-on-this-model): batch ORACLE avoids every numerical failure ORACLE had on this model, because it uses no duals and no nearest points.
5. [B7](#b7-parallel-support-solves-give-3234-on-4-workers): 4 workers give a 3.2–3.4× speed-up of the solves; the sampling overhead is about 5 s per iteration.
6. [B8](#b8-queued-questions-are-exact-the-others-stay-accurate): queued questions are exact by construction, and non-queued ones stay within 0.15 M€/yr.

## Open questions

- Does the support-value floor alone suffice without crossover on the full model? Crossover doubled the time here (B5).
- How does batch compare with ORACLE on the *same* region, i.e. over the rising-cap range? Not run (report §5 point 7).
- Do bounds and rule-1 checks through the worker pool make the setup negligible on the full model (report §5 point 3)?
- Would `strategy_mode="bbo"` or a larger batch size need fewer solves?

## Checklist for the full model

- [ ] Use `--cap target --method batch --queue default --solver_options '{"Crossover": -1}'`, one run per target and climate year.
- [ ] Choose ε per target with `--epsilon_rule on`; use `on_offmax` only where the d_offmax gap is small (B2).
- [ ] Check memory for 1 + k model copies before choosing `--workers`.
- [ ] After the run, compute the certified distance (`main_dac_offshore_repricing_analysis_batch.certified_distance`), and use it for δ (B6).
- [ ] Check `support_corrections` in `exploration_info.json`. Corrections much larger than 1e-3 point to solver trouble.
- [ ] Add the full-model questions to `--queue`. Every queued question is answered exactly over the region.

---

## Entries

### B1: Batch ORACLE avoids every numerical failure of ORACLE on this model
- **When / where:** 2026-12-23, the three batch runs.
- **Category:** method / numerics.
- **What happened:**
  - The ORACLE runs needed validated cuts (32/34 invalid duals in E7), nearest-point retries, separation fallbacks and repeated-point handling (old L13–L19, L24).
  - None of these exist in batch_oracle: each iteration only solves "max d·z over the region" for k directions.
- **Learning:** The cut d·z ≤ h(d) comes from primal values only. The only error left is the optimality gap of the support solve, which is small and one-sided (B4).
- **Evidence:** `exploration_info.json` of `batch_q*`: no cut corrections or retries; stop_reason "tol" in all three runs.
- **Consequence:** For the full model, batch is the more robust choice. ORACLE stays available (`--method oracle`).
- **Confidence:** high for the small model.

### B2: ε per target: from the all-onshore design at Q_min, also from d_offmax at Q_mid and Q_max
- **When / where:** 2026-12-23, setup.
- **Category:** method.
- **What happened:** The relative gaps (C − C*)/ΔC* are C_on 0.060 / 0.036 / 0.023 and C_offmax 0.954 / 0.039 / 0 at Q_min / Q_mid / Q_max.
- **Learning:**
  - Including d_offmax is cheap where offshore is nearly full at the optimum (Q_mid, Q_max). Then rule 1 holds for ξ < 1.
  - At Q_min it would need ε = 1.43.
  - Hence ε = 0.091 / 0.059 / 0.035.
- **Evidence:** `references.json`; rule-1 table in report §3.
- **Consequence:** At Q_min, ξ < 1 is answered by rule 3 and flagged conservative below ξ ≈ 0.32. The error there (21 M€/yr at ξ = 0.2) is larger than with ORACLE E7's ε = 0.286 (3.9).
- **Confidence:** high.

### B3: One target per exploration gives 16–47× tighter bounds and passes the spec check
- **When / where:** 2026-12-23, analysis.
- **Category:** method.
- **What happened:** The cost range in the region is ε·ΔC*(q) = 51.5 / 85.5 / 81.3 M€/yr. With the certified tol, δ = 2.6 / 7.7 / 7.0 M€/yr, against 123 (E7) and 540 (main ORACLE run).
- **Learning:**
  - The resolution problem of the range exploration (old L11) disappears.
  - The ORACLE bound applies to every number, because there is no slicing (old L17).
  - Rule 1 needs no Q(d) = Q check (old L16).
- **Evidence:** `analysis_batch.json["targets"]`; [fig_delta.png](near_optimal_batch_figs/explainer/fig_delta.png).
- **Consequence:** Use one target per exploration for siting questions. The predicted δ (2.6 / 4.3 / 4.1) was met at Q_min. At Q_mid and Q_max δ is 2× larger than predicted, because the certified tol was 0.09 (B6).
- **Confidence:** high.

### B4: Support values can be slightly below known inner points: floor them
- **When / where:** 2026-12-23, first Q_mid run (no crossover), queued directions.
- **Category:** numerics.
- **What happened:**
  - `ValueError: Cut rejected: it would cut off a known inner point by 1.767e-06`.
  - The support solve returned a value below d·z of a point that was already known to be in the region.
  - pyoNearOpt (package_version, F20) rejects such cuts. batch_oracle would stop with `infeasible_cut`.
- **Learning:**
  - The true support value is at least max d·z over the known region points, so raising it to that value keeps the cut valid.
  - It is the batch counterpart of the old cut validation, without an extra solve.
  - The corrections were 7 / 14 / 16 per run, at most 3e-4 scaled (with crossover).
- **Evidence:** `qmid.log` of the first attempt; `support_corrections` in `exploration_info.json`.
- **Consequence:** `NearOptimalExplorer.floor_support_values`, used by the serial path and by the worker pool.
- **Confidence:** high.

### B5: Solves without crossover fail occasionally; crossover doubles the time
- **When / where:** 2026-12-23, first Q_max run.
- **Category:** numerics.
- **What happened:**
  - Without crossover (`--solver_options '{}'`), the rule-1 solve "cheapest design at K_pipe,min" ended with status "other".
  - This solve has the constraint K_pipe ≤ region value + 1e-7 relative, i.e. very tight.
  - With `{"Crossover": -1}` all runs worked, but Q_min took 280 s instead of 133 s.
- **Learning:** Barrier without crossover is not reliable for the tight lexicographic rule-1 solves. ORACLE E7 used crossover as well.
- **Evidence:** `qmax.log` of the first attempt; the timings.
- **Consequence:** Keep crossover for the small model. On the full model, try crossover only for the rule-1 checks, or a looser slack.
- **Confidence:** medium (one failure).

### B6: The sampled stopping test is optimistic by up to 1.8×
- **When / where:** 2026-12-23, analysis.
- **Category:** method.
- **What happened:**
  - batch_oracle (`convergence_mode="gap"`) stopped when the largest gap among 1000 sampled unit directions was below 0.05 (final 0.039 / 0.039 / 0.034).
  - The certified max-min l∞ distance of the final approximations is 0.051 / 0.090 / 0.086, computed with `solve_max_min_distance` (MIPGap 1e-3) in 2.6–3.9 s.
- **Learning:**
  - Random directions miss the worst corner of the outer approximation, and the two measures differ: the sampled one is a support gap in unit l2 directions, the certified one an l∞ distance.
  - The re-priced questions are not affected when they are queued (B8). Unqueued answers still have UB − LB well inside the certified δ.
- **Evidence:** `analysis_batch.json["targets"][*]["certified"]`; [convergence_batch.png](near_optimal_batch_figs/convergence_batch.png).
- **Consequence:** Always report the certified distance. If a certified tol is required, stop at about tol/2, or compute the certified distance at the end and continue if it is too large.
- **Confidence:** high.

### B7: Parallel support solves give 3.2–3.4× on 4 workers
- **When / where:** 2026-12-23, timings.
- **Category:** performance.
- **What happened:**
  - Batch wall times were 101 / 163 / 148 s against summed solve times of 333 / 562 / 471 s.
  - The remaining exploration time (70–100 s) is the sampling of 1000 gap directions (LPs on the approximations, 4 processes) at about 5 s per iteration.
  - The workers build their models while the main process does the start solve, the bounds and the rule-1 checks.
- **Learning:**
  - The parallel part scales as intended.
  - On the full model the sampling overhead stays the same, since it depends only on the approximation size, while solves get much longer. The speed-up should approach k there.
  - The setup (79–97 s, serial) is now about a third of the total.
- **Evidence:** `batch_wall_times_s`, `support_solve_times_s` in `exploration_info.json`.
- **Consequence:** Run the bounds and rule-1 checks through the pool too (report §5 point 3).
- **Confidence:** high for the small model; the full-model speed-up is an expectation.

### B8: Queued questions are exact; the others stay accurate
- **When / where:** 2026-12-23, analysis.
- **Category:** method.
- **What happened:**
  - 17 of the 54 comparisons were queued questions, with UB − LB = 0 and UB = direct within 1 k€/yr.
  - Among the 37 non-queued questions flagged exact, the largest UB − direct is 0.15 M€/yr (Q_mid, ξ = 0.4) and the largest UB − LB is 8.5 M€/yr.
- **Learning:**
  - A support solve in direction −(w ∘ width) is the re-priced optimum over the region. Queuing it turns the exploration into "direct runs inside the region".
  - Each queued solve also improves the approximation for all other questions.
  - Rule 3 still decides whether the region's optimum is the true one: at Q_min, ξ = 0.2 the cap binds and the flag is right.
- **Evidence:** `analysis_batch.json["comparisons"]`, column `queued`.
- **Consequence:** For the paper's questions (a ξ grid, π, κ), queue them. The exploration then adds the near-optimal range around each answer.
- **Confidence:** high.

### B9: Inner-edge break-evens are more accurate than with ORACLE over the range
- **When / where:** 2026-12-23, E11 at Q_min.
- **Category:** method.
- **What happened:**
  - ξ_first from the inner edge is 1.0987 (bisection 1.0984–1.0992); ORACLE E7 gave 1.093.
  - ξ_max(0.2 / 0.4 Mt) is 1.0987 / 1.0986 against direct 1.0989 / 1.0987.
  - The outer edge is again worse (1.132).
- **Learning:** A finer cost axis (B3) makes the inner edge a good estimator. Inner and outer still do not bracket slopes (old E11).
- **Evidence:** `analysis_batch.json["E11"]`.
- **Consequence:** Report break-evens from the inner edge of a one-target exploration.
- **Confidence:** high.

### B10: The pyoNearOpt package_version API needed three changes; the probabilistic method had to go
- **When / where:** 2026-12-23, migration from the July `main` checkout (15dd4aa) to `package_version` (fdfc614).
- **Category:** code / workflow.
- **What happened:**
  - `approximation(Md=…, solver=…)` became `(use_bigM=…, lp_solver=…)`.
  - `oracle(pyomo_solver=…)` became `distance_solver=…`.
  - `prob_direction_explore` no longer exists; its replacement `supf_explore` needs a strategy and a metric object.
  - `batch_oracle` needs `pypop7` (the `bbo` extra).
- **Learning:** `main` is the release snapshot; `package_version` carries the v0.1 API.
- **Evidence:** `git log upstream/main..upstream/package_version`; signatures.
- **Consequence:** `--method` is now `oracle | batch`. Pin the pyoNearOpt commit with every result.
- **Confidence:** high.

### B11: The worker processes need a model, but not its solution
- **When / where:** 2026-12-23, `dac_offshore/near_optimal/workers.py`.
- **Category:** code.
- **What happened:**
  - `NearOptimalExplorer` evaluated the exploration variables at the optimum and raised on an unsolved model.
  - The workers only need the region, so solving each model copy once (about 40 s of pyomo overhead plus result writing) would be wasted.
- **Learning:** With `cost_optimum` given and NaN for the unsolved values, a worker explorer is ready after model construction and set_instance (about a minute on the small model), overlapping with the setup of the main process.
- **Evidence:** worker start-up in the logs.
- **Consequence:** Points with NaN (the worker "optimum") are excluded from the initial approximation.
- **Confidence:** high.

### B12: Ground-truth noise shows as UB slightly below the direct result
- **When / where:** 2026-12-23, Q_max, ξ = 0.4 / 0.6 / 0.8.
- **Category:** numerics.
- **What happened:** UB − direct = −0.12 / −0.10 / −0.07 M€/yr, i.e. the re-priced region optimum is below the "direct optimum".
- **Learning:** The direct runs use barrier without crossover (old L22, about 1e-5 relative). Here it is 2e-5 of 5.8 bn €/yr. This is noise, not a violation (δ = 7.0 M€/yr).
- **Evidence:** `analysis_batch.json["comparisons"]`.
- **Consequence:** For checks below about 0.5 M€/yr, use crossover in the ground truth too.
- **Confidence:** high.
