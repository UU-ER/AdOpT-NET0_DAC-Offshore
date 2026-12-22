# Learnings log: near-optimal exploration with cost re-pricing

Task: `CLAUDE_CODE_TASK_near_optimal_repricing.md`, spec: `offshore_markup_from_near_optimal_space.md`.
Report: [near_optimal_repricing_report.md](near_optimal_repricing_report.md). Branch `near-optimal-repricing`.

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
