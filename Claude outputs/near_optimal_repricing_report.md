# Near-optimal exploration with cost re-pricing: implementation and verification on a small model

Task: `CLAUDE_CODE_TASK_near_optimal_repricing.md`. Spec: `offshore_markup_from_near_optimal_space.md`.
Learnings log (details, evidence, dead ends): [near_optimal_repricing_learnings.md](near_optimal_repricing_learnings.md) (L1–L24).
All numbers: `dac_offshore/results/near_optimal_repricing/Run_1/analysis.json`; full comparison table: [figs/results_table.md](near_optimal_repricing_figs/results_table.md).
Costs in M€/yr (`var_npv` is one year of annualised cost), capacities in t CO₂/yr.

## 1. Summary

- **The method works on the small model once four defects are fixed.** Over 67 comparisons with direct re-optimisation, no result flagged exact lies outside [LB − δ, UB + δ], no UB is below the direct cost, and rule 3 never failed.
- **E7, the converged ε = 0.286 run, is the cleanest result.** Wherever the rules said "exact", the re-priced cost equals the direct one to ≤ 0.2 M€/yr. That covers ξ 0.4–2.0 at Q_min and Q_max, and all π and κ ≥ 0.4. Where rule 3 said "conservative" (ξ ≤ 0.3 at Q_min), UB was ≥ the truth (by 3.9 and 0.0 M€/yr).
- **Rules 1 and 3 hold as stated, with two corrections.**
  - With the rising cap, rule 1 must be checked at Q(d) = Q. Checking at Q(d) ≥ Q gave a real counterexample (§7, L16).
  - "Exact" is a property of the *region*, not of its approximation. Re-pricing is only accurate if the cheapest extreme designs (d_on, d_offmax, …) are inner points (L20).
- **Where the spec is wrong.**
  - "Most offshore" is not "least onshore" (spec §8). d_offmax, with full platforms and idle capacity, costs 0.95·ΔC* more than the optimum at Q_min, while the Offshore-only design *is* the optimum.
  - Choosing ε from d_offmax therefore gives ε = 1.43.
  - With that ε and the Q range, δ = tol·range(NPV) reaches 260–540 M€/yr against a 34 M€/yr onshore/offshore gap.
- **ORACLE on the unscaled model is numerically fragile.** The dual cuts were invalid in > 90 % of iterations, nearest-point solves returned wrong optima, and the ε = 1.43 run did not converge (best 0.057; final run 0.105 after 400 iterations). Validated cuts and the other safeguards make the results correct but not fast.
- **The small model barely exercises some of the questions.** Pipelines don't matter at Q_min, and DAC is not oversized for κ ≥ 0.4 (κ* ≈ 0.3). E8 and E9 therefore mostly test "nothing changes".

## 2. What was implemented

Branch `near-optimal-repricing` (not pushed), commits on top of `22cbe7e7`:

| Commit | Content |
|---|---|
| `e0718bdd` | `cost_limit` in the explorer, cost groups, rising cap, re-pricing module, experiment driver, unit tests |
| `f2a93bc2` | validated ORACLE cuts, `--solver_options`, ground truth with pipeline check, rule-2 check, bisection, analysis script |
| `79358799` | nearest-point check against the inner hull; rule 1 at Q == q; cheapest design per target as inner point |
| `43dc79e4` | keep best nearest-point attempt, fall back to the inner hull |
| `a518299f` | cut in the direction trial − z when the dual cut does not separate |
| `13c47c3a` | cheapest design at each rule-1 extreme as inner point; achieved distance used as tolerance |
| this commit (see `git log`) | repeated-point handling, analysis/plots, this report, learnings |

Files:
- `adopt_net0/wrappers/near_optimal.py`: new arguments `cost_limit(model)` (default unchanged: `f* + ε|f*|`), `info`, `validate_cuts`. New methods `set_cost_cap`, `add_constraint`/`remove_constraint` (through the persistent solver) and `optimize(expr, sense, record)` for feasible extremes.
  - Robustness: cut validation by a support solve; a nearest-point check against the inner hull (re-solve, fallback to the hull); a separating fallback direction; replacement of repeated points.
  - Everything is recorded in `exploration_info.json` (`cut_corrections`, `nearest_retries`, `separation_fallbacks`, `repeated_points`).
- `dac_offshore/near_optimal_costs.py`:
  - cost groups `K_ON`, `K_MARK`, `K_DAC`, `K_PIPE`, and `S_ON`, `S_OFF`, `Q_NEG`
  - `dac_cost_coefficients` (checks linearity and node independence)
  - `cost_breakdown` / `check_cost_groups`
  - `RisingCostCap`, `choose_epsilon`
  - `scale_cost_data` (in-memory ξ/π/κ)
- `dac_offshore/near_optimal_repricing.py` (no model needed):
  - `Exploration.load`, `reprice`, `lower_edge`, `break_even`, `xi_first_sat`, `offshore_vs_markup`, `dac_cost_scan`, `near_optimal_range`, `rule1_status`
  - Re-pricing uses multiplicative factors: offshore factor ξ·κ, onshore κ, pipelines π.
- `main_dac_offshore_explore_near_optimal.py`:
  - New flag `--cap {fixed,rising}`. The default `fixed` is the old behaviour; the existing test script runs unchanged.
  - Mode `rising`:
    - targets: `--q_min_mt`, `--q_max_mt`, `--q_mid_mt`
    - cap and checks: `--epsilon` (default: 1.5 × max gap), `--references_json`, `--rule1_checks`
    - solver: `--solver_options`, `--validate_cuts`
    - the 6 core axes; `UNITS` corrected (DAC in t/yr, costs in EUR/yr)
- `main_dac_offshore_repricing_experiments.py`: small-model driver with steps `baseline | survey | explore | truth | region_check | bisect`.
- `main_dac_offshore_repricing_analysis.py`: E1–E12 evaluation, plots, results table.
- `tests/test_near_optimal_repricing.py`: 10 tests. They cover `cost_limit`/R3 on a toy LP, cap on/off, persistent constraints, cut validity, the default cap unchanged, the window/ε rule, re-pricing of the spec's designs A/B/C (ξ 0.8–1.5), the break-even (1.3) and ξ_first/ξ_sat (1.3/1.1), and the unscaling round trip.
- Existing suite: same 32 pre-existing failures before and after (glpk missing, test-data `KeyError`s); 11 → 21 passed (L7).

**Full model (one climate year), example:**
```
python main_dac_offshore_explore_near_optimal.py --cap rising --q_min_mt 2 --q_max_mt 8 --q_mid_mt 5 \
  --typical_days <N> --extreme_periods --climate_year 1995 --tolerance 0.05 --max_iterations 200 \
  --solver_options '{"Crossover": -1}' --baseline_run <Run_k>
```
Without `--references_json` the script first solves C_ref and, per target, C*, C_on, C_offonly, S_off,max and C_offmax: 16 penalised solves. With rule-1 checks, add 51 solves per run (3 targets × 17).

## 3. Decisions and findings on the model

| Item | Finding |
|---|---|
| `var_npv` | Σ_periods (CAPEX_tecs + OPEX_tecs + CAPEX_netw + OPEX_netw + imports − exports + violation + carbon tax − carbon revenue). CAPEX is annualised (`r/(1−(1+r)^−n)`); fixed O&M = share × annualised CAPEX; variable O&M weighted by typical-day occurrence. One 1-year period, so EUR/yr (L1). |
| Cost groups | K = Σ blocks (`var_capex` + `var_opex_fixed` + Σ_t w_t `var_opex_variable`). E1: K equals the h5 per-component costs to ≤ 1e-6 €, the decomposition `var_npv − ΣK − rest` closes to ≤ 2e-6 €, and \|K − a·S\| ≤ 0.6 € (rounding of a). |
| DAC cost | linear (`capex_model` 1, no fixed CAPEX, `opex_variable` 0); a_on = a_off = 5672.63 × 0.110168 × 1.346 = **841.17 €/yr per t/yr** at all nodes (L3) |
| CO₂ network | single network `CO2_Pipeline` (new only); per-arc γ2 from `gamma2.csv`, γ1 = γ3 = γ4 = 0 (the JSON's γ4 = 33000 is overridden); `opex_fixed` 0.411, `opex_variable` 0 |
| Units of axes | NPV €/yr; Q t/yr; S_on, S_off t CO₂/yr nominal (module = 1 t/yr at 20 °C/43 % RH; the JSON "MW" label is wrong, L2); K_pipe €/yr; Cu MWh/yr |
| Penalties | `_optimize_north_sea_dac` and `_optimize_cost_penalized` minimise `var_npv` + 0.01·storage throughput + 0.01·arc flows (not part of `var_npv`). Penalty is 0.50–0.59 M€/yr in all reference runs (≤ 0.5 % of δ). All costs compared are `var_npv` on the same typical day. The ground truth minimises pure `var_npv`; its solver noise is ~3e-6 relative (L4, L22). |
| Small model | Nodes NL1, NL2 (onshore; NL2 has a 74 km pipeline to the storage node NL_D, NL1 needs NL1→NL2), NL_D (storage, no wind), NL_F (storage + wind), NL_A (no storage, no wind, pipeline 39/58 km). No node with wind but without storage is pipeline-connected inside a compact set, so NL_A takes the "needs a pipeline" role. Feasible without imports. 1 typical day, no extreme days, climate year 1995. 138 k rows, Gurobi < 1 s per solve, pyomo overhead ≈ 40 s per hub solve (L8). |
| Parity siting | NL_F → NL_D → NL_A → onshore; offshore saturates at 1.2 Mt (3 × 0.4 Mt) (L9) |
| Targets | Q_tech = 9.306 Mt/yr. **Q_min = 0.4653, Q_mid = 1.1632, Q_max = 1.8611 Mt/yr (5 / 12.5 / 20 % of Q_tech)**. This deviates from the task's 20/60 %: above ~13 % offshore is saturated at parity, so ξ < 1 would be trivial (L9). Offshore-only is infeasible at Q_max, so C_offmax there comes from the helper (max S_off, then min cost). |
| References | C_ref = 4010.84; C* = 4578.97 / 5465.31 / 6366.57; C_on = 4613.32 / 5517.04 / 6420.80; C_offonly = C* / C* / infeasible; C_offmax = 5120.80 / 5522.34 / 6366.57. ΔC*(Q) is nearly linear (1216 → 1297 €/t marginal), so the window is ≈ ε at all three targets. |
| ε | Gap ratios (C_on − C*)/ΔC* = 0.060 / 0.036 / 0.023; (C_offmax − C*)/ΔC* = **0.954** / 0.039 / 0. Spec rule: ε = 1.5 × 0.954 = **1.4306** (main run). E7: ε/5 = 0.2861. |
| tol, iterations, time | ε = 0.286: converged to 0.049 after 116 solves; ORACLE 961 s; 80 inner points, 42 cuts. ε = 1.43: did not converge. Best run 0.057 (stopped by pyoNearOpt's repeated-point rule, before the lexicographic extremes). The final run used for the main results reached 0.105 after 400 iterations (2178 solves, 5750 s). Bounds use the achieved distance as tol (L24). Overhead: bounds 12 solves, rule-1 checks 51 solves, references 16 hub solves (~12 min). |

## 4. Results E0–E12

δ is computed for the *re-priced* objective: δ = tol·Σ|w_i|·range_i + solver tolerance. For the cost axis alone it is the task's δ = tol·range(NPV): **540 M€/yr** in the main run (achieved tol 0.105) and **123 M€/yr** in E7. UB − direct is the informative number. Full table with all 67 rows: [results_table.md](near_optimal_repricing_figs/results_table.md).

| ID | Setting | LB / UB | Direct | Flags (rule 1 / cap binding → flagged) | Result |
|---|---|---|---|---|---|
| E0 | baseline, refs, 2 explorations, save/reload | – | – | `exploration_info.json` has cap, refs, a_on, a_off, rule-1 checks | **pass**, after the fixes of L13–L19 and L24 (7 failed attempts, see log) |
| E1 | 3 survey points (5/10/20 %) | – | – | – | **pass**: K vs h5 ≤ 1e-6 €, decomposition ≤ 2e-6 €, K − a·S ≤ 0.6 € |
| E2 | windows at Q_min / Q_mid / Q_max | – | – | – | **pass**: 1.4306 / 1.4430 / 1.4306 (E7: 0.2861 / 0.2927 / 0.2861) |
| E3 | parity, 3 targets (main) | 4579.0/4579.0; 5461.7/5465.3; 6366.6/6366.6 | 4579.0; 5465.3; 6366.6 | – / no → exact | **pass**, UB − direct ≤ 0.01; S_off identical |
| E4 | rule-1 checks (Q == q) | – | – | – | see below |
| E5 | ξ 1.2–2.0, Q_min & Q_max (main) | e.g. 4589.9/4613.3; 6399.0/6420.8 | 4613.3; 6420.8 | holds / no → exact | **pass** 8/8, UB − direct ≤ 0.002, S_off = 0 = direct |
| E6 | ξ 0.4–0.8, Q_min & Q_max (main) | e.g. 4288.3/4357.3 | 4357.2 | holds / no → exact | **pass** 6/6, UB − direct ≤ 0.17 |
| E7 | ε = 0.286, ξ 0.2–2.0 | Q_min ξ = 0.2: 4205.7/4256.6 | 4252.6 | fails / **yes → conservative** | **pass**: UB ≥ direct; where not binding, UB − direct ≤ 0.2 (24 cases) |
| E8 | π 1.5, 2, 0.5, 0.25 at Q_min (main) | 4569.4–4579.0 / 4579.0 | 4579.0 | holds (π > 1), fails (π < 1) / no → exact | **pass** 4/4, UB − direct = 0 |
| E9 | κ 0.9–0.4 at Q_min (main) | e.g. 4288.3/4357.3 | 4357.2 | fails / no → exact | **pass** 6/6, UB − direct ≤ 0.17. κ*: none ≥ 0.4 in both methods |
| E10 | ξ = 1.3, π = 1.5 at Q_min | 4589.9/4613.8 | 4613.8 | rule 2 holds (feasible min = region min = 0.445 M€/yr, both caps) / no → exact | **pass**, UB − direct = 0 |
| E11 | break-even at Q_min | see below | bisection, S_off-fixed runs | – | **partly**: inner close (≤ 0.6 %) for ξ_first; ξ_sat not resolved |
| E12 | all 67 comparisons | – | – | – | **0** violations of any kind |

**E4 (rule 1 at Q(d) = Q).**
- **Main run (ε = 1.43):** covers S_off,min (ξ > 1), S_off,max (ξ < 1) and K_pipe,min (π > 1) at all three targets.
- **Not covered:** K_pipe,max (feasible 110 bn: every arc at its size limit, idle; region 0.8–3.4 bn) and K_DAC,max (feasible 7.4 bn; region 1.3–5.3 bn). See L12.
- **E7 (ε = 0.286):** same picture, except S_off,max at Q_min is 0.721 Mt in the region against 1.2 Mt feasible, so rule 1 does not cover ξ < 1 there.
- **Expectations:** the task expected S_off,min covered (yes), S_off,max probably covered (yes only because ε = 1.43; no with ε = 0.286 at Q_min), and K_DAC,max not covered (correct).

**E5/E6.**
- **ξ_first:** by direct runs, offshore leaves completely above ξ_first = 1.0984–1.0992 at Q_min (bisection) and at ≈ 1.05–1.1 at Q_max.
- **ξ < 1:** nothing changes until ξ ≈ 0.32 at Q_min. At Q_max offshore is already full at parity.
- **Main-run exceptions:** at ξ = 0.2 / 0.3 (Q_min), UB − direct = 30.8 / 3.2 M€/yr, and the re-priced S_off is 0.44 Mt against 0.79 / 0.72 Mt direct. Both rules say "exact", and the winner is indeed in the region (LB ≤ direct ≤ UB). The coarse inner approximation (achieved tol 0.105) just does not contain it. "Exact" refers to the region, not to an approximation with δ = 540 M€/yr.

**E7: the key test of rule 3.**
- At ξ = 0.2 and 0.3 (Q_min) the cap binds at the re-priced minimiser, and rule 1 fails.
- UB = 4256.6 against direct 4252.6 (ξ = 0.2), and UB = 4317.18 against direct 4317.18 (ξ = 0.3). So "conservative" is correct, and harmless at ξ = 0.3.
- In all 24 cases where the cap did not bind, the result was exact (UB − direct ≤ 0.2 M€/yr).
- The counterexample for the Q(d) ≥ Q check is in §7.

**E8/E9.**
- The direct design at Q_min is the same for π ∈ [0.25, 2] and κ ∈ [0.4, 1]. Exact here only means "no change".
- DAC is not oversized at κ ≥ 0.4. κ* comes from three sources that agree:
  - direct runs: ∈ (0.2, 0.4);
  - truth lower edge: 1 − 572/841 = 0.32;
  - E7 exploration: 0.30, with κ ≤ 0.30 correctly flagged conservative.
- The main run (achieved tol 0.105) does not see κ* at all (L21).
- tol 0.02 for E8 was not run, because the main exploration did not even reach 0.05.

**E11 (Q_min).**

| | ξ_first | ξ_max(0.2 Mt) | ξ_max(0.4 Mt) | ξ_max(0.8 Mt) | ξ_sat |
|---|---|---|---|---|---|
| direct runs | 1.0984–1.0992 (bisection); 1.0989 (edge) | 1.0989 | 1.0987 | 0.736 | ≈ 0.000 |
| main, inner / outer | 1.093 / 1.034 | 1.093 / 1.034 | 1.093 / 1.032 | 0.669 / 0.752 | −5.2 / 0.056 |
| E7, inner / outer | 1.093 / 1.497 | 1.093 / 1.149 | 1.093 / 1.075 | 0.689 / 0.687 | −13.3 / −0.23 |

- **Inner, ξ_first and ξ_max(x ≤ 0.4):** accurate to 0.6 %.
- **Outer:** misses NL_D's step. Its edge is looser, and the outer bound of a slope is not a bound of the slope.
- **ξ_sat:** not resolved by either approximation. The truth (≈ 0: the last idle unit costs its full a) lies where the region has few points (above the cap in E7).
- **Spec §12 point 7:** the interval [inner, outer] does **not** bracket break-evens. Break-evens are slopes and differences, not minima of a linear function, so the inner/outer bound property does not carry over.

## 5. Plots

- **Lower edge C₁(x) at Q_min, E7:** [lower_edge_qmin_small_eps.png](near_optimal_repricing_figs/lower_edge_qmin_small_eps.png); main run: [lower_edge_qmin.png](near_optimal_repricing_figs/lower_edge_qmin.png). The direct runs with S_off fixed lie on the inner edge up to 0.6 Mt. Above the cap (x ≥ 0.8 Mt) they lie below the edge, because those designs are outside the region.
- **Offshore capacity against ξ (0.2–2.0), main run:** [offshore_vs_xi.png](near_optimal_repricing_figs/offshore_vs_xi.png). The band shows designs within 10 M€/yr of the optimum. Solid lines are flagged exact, dashed flagged conservative; dots are direct runs.
- **E7 (forced failure):** [e7_offshore_vs_xi_small_eps.png](near_optimal_repricing_figs/e7_offshore_vs_xi_small_eps.png). It shows the conservative segment for ξ ≤ 0.3 at Q_min, and the exact segments matching the direct runs.
- **κ scan at Q_min:** [dac_cost_scan_qmin_small_eps.png](near_optimal_repricing_figs/dac_cost_scan_qmin_small_eps.png) (E7) and [dac_cost_scan_qmin.png](near_optimal_repricing_figs/dac_cost_scan_qmin.png) (main).

## 6. Problems and open questions

1. **ORACLE numerics on the unscaled model.** This is the main risk for the full model.
   - Dual cuts were invalid in 398 of 400 iterations (main, by up to 0.32 scaled) and 32 of 34 (E7, up to 0.016); 0.42 in an earlier run (L13, L14). Crossover does not fix it.
   - Nearest-point solves returned provably wrong optima (L15). Re-solves can be worse (L18). The ε = 1.43 run stalled on a vertex that is probably inside the region but could not be certified (L19, L24).
   - Every result here is valid because of the safeguards, but each costs solves: ~2 solves per iteration, and more on stalls.
   - Recommendation: run the explorer on the scaled model (the hub already builds one) or rescale `var_npv`/costs. Before any full run, test whether duals then become usable.
2. **ε from d_offmax is not usable at low targets.** It gives ε ≈ 1 or more, a huge region, coarse δ, and ORACLE stalls. Better:
   - choose ε from C_on (here 1.5 × 0.06 = 0.09);
   - answer ξ < 1 with rule 3, plus direct runs where it flags conservative;
   - or explore a narrower Q range per question.
3. **Resolution.** The siting gaps are 2–6 % of ΔC*, while tol·range(NPV) is 22–95 % of ΔC*(Q_min). The spec's check (tol·range ≤ ¼ gap = 8.6 M€/yr) fails by 14–63×. Per-target explorations or a cost-axis weight are needed (spec §14, not implemented: the task excluded optional axes, and weights were optional).
4. **Slices lose the ORACLE bound.** Report UB − LB per slice, not δ. Always include the cheapest extreme designs and the target optima as inner points (now automatic, L17, L20).
5. **Cost on the full model.**
   - Per exploration: 16 reference hub solves, 12 bounds, 51 rule-1 solves, then ORACLE with ~2–3 solves per iteration.
   - On the small model a persistent solve took 3–30 s. On the full North Sea model, expect minutes to an hour per solve, so 100–200 iterations means days per climate year.
   - The ground-truth sweep (≈ 6–10 runs per question per target) is cheaper and exact for one-parameter questions.
6. **Not done.** tol 0.02 for E8 (the main run did not reach 0.05). Old-mode runs were re-tested for 3 iterations only (they run; no numerical comparison with earlier results).
7. **Open.** Whether onshore DAC far from storage (pipeline question) and κ* behave the same with more typical days and the full node set. Needs more typical days and larger targets (L21).

## 7. Corrections to `offshore_markup_from_near_optimal_space.md`

1. **§8 "least onshore DAC is the same as most offshore DAC" is wrong.** Capacity can be built and left idle. At Q_min the Offshore-only design is the parity optimum, but d_offmax (S_off = 1.2 Mt) costs +0.95·ΔC*. The onshore-markup view (needs min S_on) and ξ < 1 (needs max S_off) have different rule-1 conditions. Proposed: distinguish d_offonly from d_offmax.
2. **§2 / §13 step 1 "C_offmax: Offshore Only runs if the target is reachable offshore" is wrong for the same reason.** C_offmax must come from max S_off then min cost, always.
3. **§6 rule 1 / §11 "the rules apply per target".** Add: with a rising cap, the extreme design must be in the region **at Q(d) = Q**. Counterexample with the check at Q(d) ≥ Q (ε = 0.286, Q_min): S_off,max = 1.2 Mt appeared to be in the region (via designs at Q ≳ 1.3 Mt). The true winner at ξ = 0.2 has parity cost 4784 > cap(Q_min) = 4741.5 M€/yr, and re-pricing returned UB 4259.5 against the truth 4252.6 (L16).
4. **§6 "If they agree within the tolerance, the extreme design is in the region and rule 1 holds" needs two additions.** (a) The re-priced result is only as good as the inner approximation: include the cheapest design at each extreme (lexicographic solve) as an inner point, otherwise UB can be off by many δ at slices (L20). (b) For cost *decreases* the max-K design is "all capacity at its size limit, idle", so rule 1 essentially never holds for π < 1 and κ < 1. Say "not attainable", not "unlikely" (L12).
5. **§12 point 7 "every threshold comes as a small interval" is not true for break-evens and ξ_first/ξ_sat.** These are slopes or differences of the lower edge; inner and outer estimates do not bracket them (E11).
6. **§13 tolerance rule.** With the rising cap the cost range is set by the Q range and ε, not by the siting question. State that per-target or narrower-range explorations (or cost-axis weights) are needed when the rule fails, and that slices (Q(d) ≥ Q) do not inherit the tol bound (L11, L17).
7. **§14 "barrier without crossover also gives optimal duals" (comment in the code, implicit in the cut construction).** On the unscaled AdOpT model the ORACLE cuts from duals are not reliable. Validate cuts (L13–L14).
8. **§2 units.** S_on/S_off are t/yr nominal (correct in the spec). The "NPV" is an annual cost (EUR/yr), and re-priced K are annualised CAPEX + fixed O&M (+ variable O&M for pipelines).
9. **Combining ξ and κ.** The additive form (ξ−1)K_mark + (κ−1)K_DAC differs from a multiplicative cost change (offshore × ξκ) by (ξ−1)(κ−1)K_mark. State which one is meant.
