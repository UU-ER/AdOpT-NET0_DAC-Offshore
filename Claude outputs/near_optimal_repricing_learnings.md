# Learnings log: near-optimal exploration with cost re-pricing

Task: `CLAUDE_CODE_TASK_near_optimal_repricing.md`, spec: `offshore_markup_from_near_optimal_space.md`.
Report: [near_optimal_repricing_report.md](near_optimal_repricing_report.md). Branch `near-optimal-repricing`.

---

## Top 10 learnings

1. [L13](#l13-oracle-crashed-after-2-iterations-barrier-without-crossover-gives-inexact-cuts), [L14](#l14-crossover-does-not-fix-it-dual-cuts-on-the-unscaled-model-can-be-invalid-by-01-scaled): ORACLE's dual cuts on the unscaled AdOpT model are invalid in > 90 % of iterations, with or without crossover; validate each cut with a support solve.
2. [L15](#l15-the-nearest-point-lp-itself-can-return-a-wrong-optimum-check-it-against-the-inner-hull), [L18](#l18-re-solving-with-numericfocus-can-make-the-nearest-point-solve-worse-fall-back-to-the-inner-hull), [L19](#l19-oracle-stalls-when-the-nearest-point-solve-is-wrong-at-one-vertex-cut-in-the-direction-trial--z-instead), [L24](#l24-oracle-stops-when-the-nearest-point-repeats-in-large-regions-this-happens-before-tol-is-reached): even the nearest-point optimum can be wrong; check it against the inner hull, and expect stalls in wide regions.
3. [L10](#l10-most-offshore--least-onshore-d_offmax-is-far-more-expensive-than-the-offshore-only-design): "most offshore" ≠ "least onshore": d_offmax (idle platforms) costs +0.95·ΔC* at Q_min, so ε from d_offmax becomes 1.43.
4. [L16](#l16-rule-1-with-a-rising-cap-must-be-checked-at-qd--q-not-qd--q-counterexample): with a rising cap, check rule 1 at Q(d) = Q; the Q(d) ≥ Q check gave a counterexample.
5. [L20](#l20-re-pricing-accuracy-depends-on-the-cheapest-extreme-designs-being-inner-points-not-just-on-tol), [L23](#l23-with-the-cheapest-extreme-designs-as-inner-points-e7-re-pricing-is-exact-wherever-the-rules-say-so): "exact" is about the region; re-pricing is accurate only if the cheapest extreme designs are inner points (then UB − direct ≤ 0.2 M€/yr wherever the rules say exact).
6. [L11](#l11-with-a-rising-cap-over-a-wide-q-range-tol--range-dwarfs-the-siting-cost-differences): tol × range(NPV) (123–540 M€/yr) dwarfs the siting gaps (34 M€/yr); the spec's tolerance check fails by 14–63×.
7. [L17](#l17-slices-qd--q-of-the-approximations-lose-oracles-error-bound-most-at-the-ends-of-the-q-range): slices Q(d) ≥ q lose ORACLE's error bound; report UB − LB per slice.
8. [L12](#l12-for-cost-decreases-the-feasible-max-k-design-is-build-everything-at-its-size-limit-and-leave-it-idle): for cost decreases, the max-K design is "everything at size_max, idle"; rule 1 is unattainable, rule 3 is what works.
9. [L21](#l21-the-small-model-shows-no-dac-oversizing-down-to-κ--04-and-no-pipeline-sensitivity): the small model (1 typical day) has no oversizing for κ ≥ 0.4 (κ* ≈ 0.3) and no pipeline sensitivity at Q_min.
10. [L1](#l1-var_npv-is-one-year-of-annualised-cost-no-discounting-on-top), [L3](#l3-dac-and-co₂-pipeline-costs-are-purely-linear-in-size): `var_npv` is an annual cost; DAC and pipeline costs are linear; a_on = a_off = 841.17 €/yr per t/yr; cost groups close to 1e-6 €.

## Open questions

- Do the dual cuts become valid if the explorer solves the **scaled** model (the hub's `scale_model` copy) or with rescaled cost variables? Test: rerun E7 with the explorer on the scaled model and count `cut_corrections` > 0.
- Can the ε = 1.43 region be explored to tol 0.05 at all? The stalled vertex is probably inside the region. Test: fix the exploration variables to the trial point and solve a feasibility LP with NumericFocus 3 / on the scaled model.
- κ* and the pipeline-reuse question with more typical days and onshore DAC far from storage (full node set): direct κ sweep with ≥ 10 typical days.
- Does a cost-axis weight (spec §14) or a per-target exploration give a usable δ for siting at low targets? Compare δ and ORACLE iterations on the small model.
- ξ_sat is not resolved by any approximation (few points at large S_off). Is it needed for the paper, or is "offshore never oversized above ξ ≈ 0.3" enough?

## Checklist for the full-model runs

- [ ] Commit `dac_offshore/runs.py`, `dac_offshore/typical_days.py` (untracked, L6).
- [ ] Run the explorer with `--validate_cuts` (default) and check `cut_corrections`, `nearest_retries`, `separation_fallbacks`, `repeated_points` in `exploration_info.json` after the run.
- [ ] First test, on one climate year and few typical days, whether the scaled model gives valid duals (open question 1). If not, budget ~2–3 solves per ORACLE iteration.
- [ ] Choose ε from C_on (≈ 1.5 × (C_on − C*)/ΔC*), **not** from d_offmax at low targets. Answer ξ < 1 by rule 3 and direct runs where flagged conservative.
- [ ] Use a narrower Q range (or one exploration per target) so that tol × range(NPV) ≤ ¼ (C_on − C*) at the lowest target; otherwise report results only with their UB − LB.
- [ ] Keep the rule-1 checks at Q(d) = Q with the cheapest extreme designs (now automatic, 17 solves per target).
- [ ] Use the same typical days, the same penalties and `var_npv` for all references (automatic when the references are solved in the script); the penalty is < 1 % of δ.
- [ ] Expect per exploration: 16 reference solves + 12 bounds + 51 rule-1 solves + 2–3 solves × 100–200 ORACLE iterations, i.e. several hundred full-model solves per climate year.
- [ ] Repeat on the full model at one climate year: E3 (parity slices), E5 (ξ 1.2, 1.4 at Q_min), E7-type check (ξ 0.6 at Q_min with direct runs), E9 κ sweep (direct, ≥ 10 typical days).
- [ ] For the paper: report break-evens from the inner lower edge with direct-run checks; do not present [inner, outer] as an interval for break-evens (E11).

---

## Entries

### L1: `var_npv` is one year of annualised cost, no discounting on top
- **When / where:** 2026-12-22, §2.1, `adopt_net0/model_construction/construct_balances.py` (`construct_system_cost`, `construct_global_balance`)
- **Category:** model/code
- **What happened:** Read how `var_npv` is built.
- **Learning:** `var_npv = Σ_periods var_cost_total`, with `var_cost_total = capex_tecs + opex_tecs + capex_netws + opex_netws + imports + exports + violation + carbon_cost − carbon_revenue`. `var_capex` is already annualised (annuity factor from discount rate and lifetime, `annualize(...)`); fixed O&M = `opex_fixed × var_capex_aux` (a share of the annualised CAPEX); variable O&M is summed over time steps weighted with the typical-day occurrence (`hour_factors`). One period of length 1 year, so "NPV" is really an annual cost (EUR/yr).
- **Evidence:** `construct_balances.py` l. 518–820; `technology.py` `_define_opex`, `_define_capex_constraints`.
- **Consequence:** A cost group K is `var_capex + var_opex_fixed + Σ_t w_t var_opex_variable[t]` of its blocks, in EUR/yr. The spec's "NPV" units are annual costs.
- **Confidence:** high, read from code (numerical check in E1).

### L2: DAC `var_size` is t CO₂/yr nominal, not MW
- **When / where:** 2026-12-22, §2.2, `dac_adsorption.py` l. 114–118, `DAC_Adsorption_*.json`
- **Category:** model/code
- **What happened:** The JSON `Units.size` says "MW" and the current script's `UNITS` says "MW".
- **Learning:** The module is scaled to 1 t CO₂/yr at full load at 20 °C / 43 % RH (`module_capacity = CO2_Out(20, 43) × 8.76`), and `unit_capex` = 5672.63 EUR per t/yr. `size_max` = 400 000 (offshore, i.e. 0.4 Mt/yr per platform) and 3.8 Mt/yr onshore. `var_size` is therefore t CO₂/yr nominal capacity.
- **Evidence:** JSON comment "CAPEX in EUR/tCO2/yr"; size_max 400000 matches the spec's 0.4 Mt per offshore node.
- **Consequence:** `UNITS` for the DAC capacity axes changed to "t/yr". The JSON `Units` entry is misleading (not changed, input data is off-limits).
- **Confidence:** high.

### L3: DAC and CO₂ pipeline costs are purely linear in size
- **When / where:** 2026-12-22, §2.1, `DAC_Adsorption_*.json`, `CO2_Pipeline.json`, `network_topology/new/CO2_Pipeline/gamma*.csv`
- **Category:** data
- **What happened:** Checked the CAPEX models.
- **Learning:** DAC: `capex_model = 1` (linear), `fix_capex = 0`, `opex_variable = 0`, `opex_fixed = 0.346`, lifetime 25 y, r = 10 %. CO₂ pipeline: `capex_defined_per_arc = 1`, per-arc γ1 = γ3 = 0, γ4 = 0, only γ2 (EUR per t/h, already distance-dependent per arc), `opex_fixed = 0.411`, `opex_variable = 0`, lifetime 50 y. So no disjunctions; K_on = a·S_on and K_mark = a·S_off with a = 5672.63 × annuity(10 %, 25) × 1.346; K_pipe is linear in arc sizes. The JSON default γ4 = 33000 is **not** used (per-arc csv overrides).
- **Evidence:** files above.
- **Consequence:** No extra K_mark axis is needed. K_pipe still needs its own axis (it depends on arc sizes, not on an axis already explored).
- **Confidence:** high (to be confirmed numerically in E1).

### L4: Objective of the target and baseline runs is `var_npv` + penalties
- **When / where:** 2026-12-22, §2.3, `modelhub.py` `_set_penalized_cost_objective`
- **Category:** model/code
- **What happened:** `_optimize_north_sea_dac` and `_optimize_cost_penalized` minimise `var_npv + 0.01·Σ storage throughput (MWh) + 0.01·Σ arc flows (MWh or t)`, weighted with the typical-day occurrences. The penalties are not part of `var_npv`.
- **Learning:** Costs reported by those runs (`var_npv`) are those of the penalised optimum, so they are ≥ min `var_npv` at the same target by at most the penalty value. The explorer works on `var_npv` only (no penalties). Comparisons are consistent as long as the penalty is small vs. δ; it must be measured.
- **Evidence:** code; numbers in the report (§3).
- **Consequence:** For the ground truth in the experiments, minimise pure (re-priced) `var_npv`, the quantity that re-pricing bounds; report the penalty size of the reference runs.
- **Confidence:** high for the code; magnitude to be measured.

### L5: ORACLE tolerance is an l∞ distance in scaled space; bounds on any linear objective follow
- **When / where:** 2026-12-22, §4 (δ), `pyoNearOpt/exploration_methods/ORACLE.py`
- **Category:** method
- **What happened:** ORACLE stops when every outer vertex is within `tol` (l∞, scaled space) of the inner hull. Points with distance < `_feas_tol` = 0.01 do not create a cut.
- **Learning:** For a linear objective Σ w_i y_i, min over inner − min over outer ≤ tol · Σ_i |w_i| · (hi_i − lo_i). For the pure cost axis this is tol × range(NPV) (the task's δ); for re-priced objectives the K-terms add tol · |φ−1| · a · range(S). Note also that the ORACLE max-min MIP is solved with MIPGap 0.05, so the reported final distance can be slightly optimistic.
- **Evidence:** ORACLE.py l. 296–400; `pyo_near_opt_solver` MIPGap.
- **Consequence:** Use the generalised δ for re-priced comparisons (and report the task's δ as well). Use tol ≥ 0.02 (> `_feas_tol`) so that the stopping test is meaningful.
- **Confidence:** high (follows from the definition).

### L6: Run helper modules and the test script are untracked in git
- **When / where:** 2026-12-22, set-up, `git status`
- **Category:** workflow
- **What happened:** `dac_offshore/runs.py`, `dac_offshore/typical_days.py` and `main_dac_offshore_explore_near_optimal_test.py` are imported by the committed main scripts but are untracked.
- **Learning:** A checkout of the branch alone does not run. I did not commit them unless I had to change them.
- **Evidence:** `git status --short` at start.
- **Consequence:** Commit them (owner's decision) before running anything on Euler from a clean checkout.
- **Confidence:** high.

### L7: Existing test suite is mostly red before any change
- **When / where:** 2026-12-22, set-up, `tests/`
- **Category:** workflow
- **What happened:** `pytest tests --ignore=tests/test_jupyter_notebooks.py` on the unchanged branch: 32 failed, 11 passed (no `glpsol`, `KeyError: 'capex_defined_per_arc'` in the network test data, a download in `test_preprocessing`, `test_jupyter_notebooks` fails at collection).
- **Learning:** "Existing tests must still pass" can only mean "the same 11 still pass". The failures are pre-existing and unrelated to the explorer.
- **Evidence:** `tests_before.txt` in the scratchpad: `32 failed, 11 passed in 109.98s`.
- **Consequence:** Compare the pass/fail set before and after; new tests in `tests/test_near_optimal_repricing.py`.
- **Confidence:** high.

### L8: Small model NL1, NL2, NL_D, NL_F, NL_A is feasible without imports and solves in < 1 s
- **When / where:** 2026-12-22, §3, smoke test and `survey`
- **Category:** numerics / workflow
- **What happened:** 5 nodes, 1 typical day, no extreme days: 95 k rows (No_DAC) / 138 k rows (DAC); Gurobi barrier 0.5–0.7 s. Wall time per `_optimize_north_sea_dac` call ≈ 40 s (pyomo scaling transformation + writing results), model construction ≈ 40 s, data reading ≈ 12 s.
- **Learning:** On the small model, pyomo overhead (scaling copy, h5 writing) dominates by ~50×. The persistent solver of the explorer avoids it.
- **Evidence:** `smoke.log`: "Barrier solved model in 35 iterations and 0.68 seconds"; survey `time_s` ≈ 42 s per target solve.
- **Consequence:** For many ground-truth solves, solve the unscaled model directly (no scaling, no result writing).
- **Confidence:** high.

### L9: At parity, offshore DAC is strictly cheaper; siting order NL_F → NL_D → NL_A → onshore
- **When / where:** 2026-12-22, §3 survey, `Run_1/survey.json`
- **Category:** model/code / data
- **What happened:** Q_tech = 9.31 Mt/yr. At 3 % of Q_tech all DAC is at NL_F (storage + wind); at 5 % NL_F is full (0.4 Mt) and NL_D starts; at 10 % NL_D is full and NL_A (needs a pipeline) starts; onshore only once the three platforms (1.2 Mt/yr) are full (≈ 13 % of Q_tech).
- **Learning:** At the task's suggested Q range (20–60 % of Q_tech) offshore is saturated at every target, so S_off,max = S_off of the optimum and ξ < 1 is trivially exact (nothing can change). The interesting range for ξ < 1 in this small model is below ≈ 13 % of Q_tech.
- **Evidence:** survey rows 0.03–0.10 (S_off = 0.26, 0.44, 0.70, 0.88 Mt; S_on ≈ 0).
- **Consequence:** Use Q_min = 5 %, Q_max = 20 % of Q_tech (the spec's own example), so that the optimum is all offshore and unsaturated at Q_min and mixed at Q_max.
- **Confidence:** high.

### L10: "Most offshore" ≠ "least onshore": d_offmax is far more expensive than the Offshore-only design
- **When / where:** 2026-12-22, §2.3 references / E4, `Run_1/explore_main` log
- **Category:** method / mistake (in the spec)
- **What happened:** At Q_min = 0.4653 Mt/yr the Offshore-only design (S_on = 0) is the parity optimum itself (C_offonly = C* = 4578.97 M€/yr, S_off = 0.439 Mt). But S_off,max(Q_min) = 1.2 Mt/yr (all three platforms full, 0.76 Mt idle), and the cheapest such design costs C_offmax = 5120.80 M€/yr, i.e. (C_offmax − C*)/ΔC* = 0.954. At Q_mid it is 0.039, at Q_max 0 (offshore saturated at the optimum).
- **Learning:** Capacity can be built and left idle (or oversized), so at a fixed target the design with the most offshore capacity is not the one with the least onshore capacity. Spec §8 ("least onshore DAC is the same as most offshore DAC, so the condition is the same") and §2/§13 ("C_offmax from the Offshore Only runs if the target is reachable offshore") are wrong whenever S_off,max(Q) exceeds the offshore capacity the target needs. Rule 1 for ξ < 1 needs max K_mark, i.e. d_offmax with idle capacity, which costs almost a second DAC fleet.
- **Evidence:** reference costs at Q_min: C_on/C* gap 0.060, C_offmax gap 0.954; ε proposed 1.5 × 0.954 = 1.43.
- **Consequence:** ε chosen by the spec's rule becomes huge (1.43) at low targets. For ξ < 1 at low targets, rule 1 practically never holds with a sensible ε; rely on rule 3 or direct runs. The note should distinguish d_offmax (max S_off) from d_offonly (min S_on) and say that the η-view (onshore markup, needs min S_on) is not equivalent to ξ < 1 (needs max S_off).
- **Confidence:** high (numbers from the model).

### L11: With a rising cap over a wide Q range, tol × range(NPV) dwarfs the siting cost differences
- **When / where:** 2026-12-22, E0/compute_bounds, main exploration (ε = 1.43, tol = 0.05)
- **Category:** method / numerics
- **What happened:** The NPV axis in the region spans 4.579–9.737 bn €/yr (range 5.16 bn). δ = tol × range = 258 M€/yr. The onshore/offshore gap at Q_min is C_on − C* = 34.4 M€/yr, the ΔC* at Q_min 568 M€/yr.
- **Learning:** The spec's tolerance check (tol × cost range ≤ ¼ of C_on(Q_min) − C*(Q_min)) would need tol ≤ 0.0017 here. The cost range is set by the Q range (ΔC* grows ~4×) and by ε (here 1.43, driven by d_offmax, L10), not by the siting question. Uniform l∞ tolerance in scaled space cannot resolve small cost differences on a long cost axis.
- **Evidence:** "Near-optimal range: min NPV = 4578980875.75, max NPV = 9736623199.85".
- **Consequence:** For resolving siting at low targets: explore per target (narrow Q range), weight the cost axis (spec §14 optional), or use a much smaller ε (then rely on rule 3 for ξ < 1). Report the bounds' width (UB − LB) next to every re-priced number.
- **Confidence:** high.

### L12: For cost *decreases*, the feasible max-K design is "build everything at its size limit and leave it idle"
- **When / where:** 2026-12-22, E4, rule-1 checks at Q_min
- **Category:** method
- **What happened:** Feasible K_pipe,max(Q_min) = 110.3 bn €/yr (all CO₂ arcs at size_max = 500 000 t/h), K_DAC,max = 7.40 bn €/yr (DAC at size_max everywhere); region values 3.37 bn and 5.28 bn. S_off,max is bounded by the platform caps (1.2 Mt) and is in the region only because ε = 1.43.
- **Learning:** Rule 1 for a decrease asks for the design that uses most of a cost group; without a use constraint this is a degenerate idle-capacity design bounded only by size_max. Rule 1 therefore holds for decreases only where the size limits are tight (platform caps) and ε is huge. It is sufficient but far from necessary: the truth runs at π = 0.25 and κ = 0.4 do not move at all.
- **Evidence:** rule-1 log lines; truth E8/E9 designs identical to parity.
- **Consequence:** For π < 1 and κ < 1 (and ξ < 1 at low targets) use rule 3. In the note, say that rule 1 for decreases is generally unattainable, not just "unlikely".
- **Confidence:** high.

### L13: ORACLE crashed after 2 iterations: barrier without crossover gives inexact cuts
- **When / where:** 2026-12-22, E0, first main exploration (`Run_1/explore_main`)
- **Category:** numerics / mistake
- **What happened:** `ValueError: Added cut but resulting outer approximation appears infeasible`. The 2nd cut cut off three inner points by 1.4e-3 (scaled), which were verified to lie on the cost cap (slack −5e-5 €), i.e. inside the region. pyoNearOpt pushes a cut back by at most 1e-4 and raises otherwise.
- **Learning:** The cut is mu·z ≤ mu·trial − t* with mu the dual of the nearest-point constraints; it is only valid with exact duals. ConfigModel has `crossover = 0`; with barrier without crossover the duals are not accurate enough on the unscaled model (var_npv ~ 1e10). The comment in `_define_solver` ("barrier without crossover also gives optimal duals") is wrong in practice.
- **Evidence:** cut row 13 of `approximation.npz` in `explore_main`: max violation 0.001446 at points 25–27; cap slack of those points −4.8e-5 €.
- **Consequence:** New option `--solver_options '{"Crossover": -1}'` for the explorer (default in the experiment driver). On the full model crossover is expensive; alternatives: crossover only for the nearest-point solves, or a validity check of each cut against the inner points before adding it (and a fallback, e.g. re-solve with crossover).
- **Confidence:** high for the diagnosis that the cut is invalid; medium that crossover fixes it (see next entries).

### L14: Crossover does not fix it: dual cuts on the unscaled model can be invalid by 0.1 (scaled)
- **When / where:** 2026-12-22, E0, second attempt (`explore_main2`, `explore_small2`, `Crossover = -1`)
- **Category:** numerics / method
- **What happened:** Both runs failed again within 3 ORACLE iterations. ε = 1.43: the 3rd cut cut off point 27 (on the cap, slack 0.0 €, Q = Q_max) by 0.103 in scaled units; ε = 0.286: violation 2.1e-4.
- **Learning:** The explorer solves the *unscaled* AdOpT model (coefficients from ~1e-10 to ~1e10; the hub itself solves a scaled copy). Gurobi reports "optimal", but the duals of the nearest-point constraints are not accurate enough to give valid cuts. Any optimal dual of an LP gives a globally valid cut, so the error is numerical, and it is not small.
- **Evidence:** cut rows of `approximation.npz` in `explore_main2` / `explore_small2` vs. inner points; cap slack of the violated point.
- **Consequence:** `NearOptimalExplorer(validate_cuts=True)`: after each nearest-point solve, solve the support function in the cut direction μ and use b = max(μ·trial − t*, max_region μ·z). That cut is valid by construction (primal values only), costs one extra solve per iteration, and the corrections are saved in `exploration_info.json` (`cut_corrections`). Default on in `--cap rising`. On the full model, validated cuts are a must; also consider solving the explorer on the scaled model.
- **Confidence:** high (two independent failures, verified points).

### L15: The nearest-point LP itself can return a wrong optimum; check it against the inner hull
- **When / where:** 2026-12-22, E0, `explore_main3` (validated cuts), ORACLE iteration ≈ 37
- **Category:** numerics
- **What happened:** pyoNearOpt raised "Maximum distance between outer and inner approximations is 0.0830, but distance to near-optimal region is 0.2247". All 64 inner points were verified to be in the region (cap slack ≥ 0) and all validated cuts kept them (max violation 2e-15), so dist(region) ≤ dist(inner hull) ≤ 0.084: the nearest-point solve reported t* = 0.225 wrongly (and its dual cut was off by 0.35).
- **Learning:** On the unscaled model Gurobi sometimes reports "optimal" for a clearly suboptimal nearest-point solution. The l∞ distance to the inner hull (a tiny LP over the known points) is a cheap, rigorous upper bound to detect it.
- **Evidence:** log of `explore_main3`; checks of `approximation.npz`.
- **Consequence:** `find_nearest_point` now compares t* with the inner-hull distance and re-solves with `NumericFocus 3`, then additionally `Method 1`, raising if still inconsistent (`nearest_retries` in `exploration_info.json`). The root cause (explorer on the unscaled model) remains; on the full model, solve the explorer on the scaled model or with NumericFocus.
- **Confidence:** high.

### L16: Rule 1 with a rising cap must be checked at Q(d) = Q, not Q(d) ≥ Q (counterexample)
- **When / where:** 2026-12-22, E7, `explore_small3` (ε = 0.286)
- **Category:** method / mistake (mine, and imprecise in the spec)
- **What happened:** The rule-1 check with the slice Q(d) ≥ Q_min found S_off,max = 1.2 Mt in the region, because at Q ≳ 1.3 Mt full platforms are cheap enough relative to the higher cap there. At ξ = 0.2 the true winner (S_off = 0.79 Mt at Q = Q_min, parity cost 4784 M€/yr) is above the cap at Q_min (4741.5 M€/yr). Re-pricing gives UB = 4259.5 M€/yr against truth 4252.6 M€/yr: not exact (difference 6.9 M€/yr, inside δ = 163 M€/yr, so it does not show as a failure at this tolerance). Rule 3 flagged the case correctly (cap binding).
- **Learning:** The rule-1 proof needs C(d_φ) ≤ C(d_ext) ≤ cap(Q(d_φ)). With a rising cap, a d_ext at a higher Q only gives C(d_ext) ≤ cap(Q(d_ext)), which can be above cap(Q(d_φ)). The extreme design must be in the region **at the target itself** (Q(d) = Q; then cap(Q) ≤ cap(Q(d_φ)) because the cap rises).
- **Evidence:** truth ξ = 0.2 at Q_min (`truth_main.json`), cap at Q_min = 4741.5 M€/yr, parity cost of the winner = 4252.6 + 0.8 · 841.17 · 0.790 = 4784 M€/yr.
- **Consequence:** `rule1_checks` now fixes var_emissions_neg == q. The spec (§11 "The rules of section 6 apply per target") should say explicitly: check the extreme at Q(d) = Q.
- **Confidence:** high.

### L17: Slices Q(d) ≥ q of the approximations lose ORACLE's error bound, most at the ends of the Q range
- **When / where:** 2026-12-22, E3 on `explore_small3`
- **Category:** method
- **What happened:** At Q_max the parity slice gave LB = 6366.6, UB = 7040.6 M€/yr (gap 674 M€/yr), although tol × range(NPV) = 123 M€/yr. At Q_min the gap was 0 (the start point is the Q_min optimum).
- **Learning:** The l∞ guarantee holds for the full polytopes. Intersecting both with Q ≥ q removes inner points just below q that "cover" outer points just above it, so the inner slice can be much worse than tol. LB and UB stay valid bounds, only the gap bound is lost.
- **Evidence:** E3 rows of the preliminary E7 evaluation.
- **Consequence:** Add the cost-optimal design at every reported target as an inner point (now: direction "C_min" in the per-target checks). Report UB − LB for every slice; do not quote δ as the accuracy of a slice.
- **Confidence:** high.

### L18: Re-solving with NumericFocus can make the nearest-point solve worse; fall back to the inner hull
- **When / where:** 2026-12-22, E0, `explore_main5`, iteration 8
- **Category:** numerics / mistake (mine)
- **What happened:** The check of L15 fired on a difference of 2e-6 (0.2189140 vs. 0.2189119, noise) and raised, because the re-solve with NumericFocus 3 returned 0.3596, far worse. In another iteration the re-solve helped (0.4335 → 0.3272 against an inner-hull distance of 0.3658).
- **Learning:** Re-solving is not monotone. Keep the best attempt, use a relative tolerance (1e-4), and as a last resort use the nearest point of the inner hull (a convex combination of near-optimal points, hence near-optimal, at a provably correct distance). With `validate_cuts` the cut stays valid in every case.
- **Evidence:** log of `explore_main5`.
- **Consequence:** `find_nearest_point` no longer raises; `nearest_retries` records (reported, inner, used, fallback). A cut that no longer separates the trial point only slows ORACLE down.
- **Confidence:** high.

### L19: ORACLE stalls when the nearest-point solve is wrong at one vertex; cut in the direction trial − z instead
- **When / where:** 2026-12-22, E0, `explore_main6` (ε = 1.43)
- **Category:** numerics / method
- **What happened:** At one outer vertex the nearest-point LP returned 0.111, 0.139, 0.144 and 0.144 in four iterations (provable bound 0.109). The fallback returned the same inner point each time and the validated dual cut no longer separated the vertex, so ORACLE stopped ("same feasible point as the previous iteration") after 26 iterations at distance 0.114, not converged.
- **Learning:** Validating cuts keeps them correct but not useful: with a bad dual direction, the supporting hyperplane may not separate. Any direction d with d·trial > max_region d·z gives a valid separating cut; d = trial − z (z the best known region point) separates whenever the trial point is outside the region and its support point adds a new inner point.
- **Evidence:** log of `explore_main6`, lines "find_nearest_point returned the same feasible point ... stopping".
- **Consequence:** `find_nearest_point` now falls back to the direction trial − z when the dual cut does not separate (`separation_fallbacks` in `exploration_info.json`). Restarted as `explore_main7` / `explore_small7`.
- **Confidence:** medium (the fix is sound; whether it removes all stalls is shown by the v7 runs).

### L20: Re-pricing accuracy depends on the cheapest extreme designs being inner points, not just on tol
- **When / where:** 2026-12-22, E5/E7/E11 on the v7 explorations (`analysis_v7.json`)
- **Category:** method
- **What happened:** All 67 comparisons passed the task criteria (truth in [LB − δ, UB + δ], UB ≥ truth − δ), but with ε = 0.286 at Q_max and ξ ≥ 1.2 the UB was 148–620 M€/yr above the truth (> δ = 133–174 M€/yr), while rule 1 held and LB was tight (truth − LB = 4–49 M€/yr). From the inner approximation, ξ_first at Q_min came out as 771 and ξ_max(0.2 / 0.4 / 0.8 Mt) as 5.7 / 3.4 / 1.6; from the outer approximation 1.0999 and 1.0999 / 1.0990 / 0.747, close to the truth (1.0984–1.0992 by bisection; 1.0989 / 1.0987 / 0.736 from direct runs with S_off fixed).
- **Learning:** Rule 1 guarantees that the winner is *in the region*, not that the inner approximation contains it. The rule-1 check recorded *a* design with S_off = 0 (any cost), not d_on (the cheapest one). At slices (Q ≥ q) ORACLE's l∞ bound does not hold (L17), so a missing d_on shows up fully in UB. The outer approximation was the better estimator for break-evens here.
- **Evidence:** `analysis_v7.json`, rows E7 at Q_max; E11.
- **Consequence:** The rule-1 checks now also store the cheapest design at each extreme (lexicographic solve), i.e. d_on, d_offmax, the cheapest least-pipeline design, as inner points (v8 runs). For reporting: give both inner and outer estimates and the gap; prefer the slice gap UB − LB over δ as the accuracy.
- **Confidence:** high for the observation; the effect of the fix is shown by v8.

### L21: The small model shows no DAC oversizing down to κ = 0.4 and no pipeline sensitivity
- **When / where:** 2026-12-22, E8/E9, ground truth
- **Category:** model/code / implication
- **What happened:** At Q_min the direct optimum is the same design (S_off = 0.439 Mt at NL_F + NL_D, no pipeline) for π ∈ {0.25 … 2} and κ ∈ {0.4 … 1}; curtailment ≈ 15 GWh/yr. Oversizing starts only below κ ≈ 0.32 (κ = 0.2: S_off = 0.79 Mt, Cu → 0; same for ξ = 0.2 since all DAC is offshore at Q_min). From the lower edge: extending offshore beyond 0.44 Mt costs 572 €/t/yr against a_off = 841 €/t/yr, i.e. it pays for ξ (or κ) < 1 − 572/841 = 0.32.
- **Learning:** With one typical day and DAC at storage nodes, κ* lies below the tested range and pipeline costs do not matter at Q_min. E8/E9 therefore test only "nothing changes" cases plus κ = 0.2.
- **Evidence:** `truth_main.json` (tags E8, E9, kappa_low, xi_low).
- **Consequence:** κ* and the pipeline-reuse question need more typical days (curtailment) and targets where onshore DAC far from storage is used; on the full model run E9 with ≥ 10 typical days.
- **Confidence:** high for the small model; low for any transfer to the full model.

### L22: Ground-truth solves (barrier, no crossover, unscaled) carry ~3e-6 relative error
- **When / where:** 2026-12-22, E3
- **Category:** numerics
- **What happened:** Minimum pure `var_npv` at Q_min (ground truth): 4578.9809 M€/yr; `var_npv` of the penalised reference run: 4578.9668 M€/yr, i.e. the "minimum" is 14 k€/yr above a feasible design.
- **Learning:** The ground truth is accurate to ~1e-5 relative here, far below δ; but differences of a few 10 k€ between direct and re-priced costs are noise.
- **Evidence:** `references.json` C_star vs. `truth_main.json` E3 at Q_min.
- **Consequence:** None for the conclusions; for tighter checks use crossover in the ground truth.
- **Confidence:** high.

### L23: With the cheapest extreme designs as inner points, E7 re-pricing is exact wherever the rules say so
- **When / where:** 2026-12-22, E7 on `explore_small8` (ε = 0.286, tol 0.05, converged 0.049)
- **Category:** method
- **What happened:** Compared to v7 (L20), UB − truth fell from up to 620 M€/yr to ≤ 0.2 M€/yr for all ξ ∈ {0.4 … 2.0} at Q_min and Q_max, and for all π and κ ≥ 0.4 at Q_min. The only inexact cases are ξ = 0.2 (UB − truth = 3.9 M€/yr) and ξ = 0.3 (0.0) at Q_min, both flagged "cap binding" (rule 3) and rule 1 fails there (region S_off,max at Q_min = 0.721 Mt < 1.2 Mt).
- **Learning:** Rules 1 and 3 work as claimed once (a) rule 1 is checked at Q(d) = Q (L16) and (b) the cheapest extreme design is an inner point (L20). The flag "conservative" was right at ξ = 0.2 and harmless at ξ = 0.3.
- **Evidence:** `analysis.json` (E7), `Claude outputs/near_optimal_repricing_figs/results_table.md`.
- **Consequence:** Keep both fixes for the full model.
- **Confidence:** high (small model).

### L24: ORACLE stops when the nearest point repeats; in large regions this happens before tol is reached
- **When / where:** 2026-12-22, E0, `explore_main7` (0.057) and `explore_main8` (0.112), ε = 1.43
- **Category:** numerics / method
- **What happened:** pyoNearOpt stops ("Issue with feasible point evaluation") when `find_nearest_point` returns the same point (within 1e-2) as in the previous iteration. With inexact nearest-point solves this happened in both ε = 1.43 runs before convergence, never in the ε = 0.286 runs.
- **Learning:** The stop is a heuristic of pyoNearOpt, not a convergence criterion. Returning the support point of the (valid) cut instead keeps ORACLE going and adds a new near-optimal point.
- **Evidence:** logs of `explore_main7/8`.
- **Consequence:** `find_nearest_point` replaces a repeated point by the support point (`repeated_points` in `exploration_info.json`). A wide region (large ε) is numerically harder; another argument against ε chosen from d_offmax at low targets.
- **Confidence:** medium. The v9 run (`explore_main9`) with this fix did not stop early but used all 400 iterations at 0.105: 381 nearest-point fallbacks, 189 replaced points, inner points stuck at 71. The stalled vertex is probably inside the region but cannot be certified on the unscaled model.
