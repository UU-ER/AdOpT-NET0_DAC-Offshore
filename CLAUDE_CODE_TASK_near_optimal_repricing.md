# Task for Claude Code: near-optimal exploration with cost re-pricing (DAC offshore)

## 0. Context and spec

The method is described in `offshore_markup_from_near_optimal_space.md` (repo root). **Read it completely before you start.** It is the specification. Section numbers below refer to it ("spec §6" etc.).

In short: we explore the near-optimal region of the DAC model **once, at cost parity**, over a **range of capture targets**, and afterwards **re-price** it to answer:

- how much offshore DAC is optimal when offshore DAC is more expensive (ξ > 1) or cheaper (ξ < 1) than onshore DAC
- what happens when CO₂ pipelines are more expensive (π > 1) or cheaper (π < 1)
- at which DAC cost (κ < 1) DAC is oversized and uses curtailed electricity

The note claims when this re-pricing is **exact** (spec §6, rules 1–3) and when it is only **conservative**. Your job is to:

1. **implement** the setup of spec §13 (core axes only, see below)
2. **verify every claim** with very small experiments (one typical day, a few nodes), comparing re-priced results against **direct re-optimisation with changed cost data**
3. **report back** what works, what doesn't, and any place where the note is wrong
4. **keep a learnings log** throughout the work (§6): everything you learn along the way, including dead ends and mistakes

Relevant existing code (read first):

- `main_dac_offshore_explore_near_optimal.py`: current exploration (around No_DAC, fixed cap 20 % of total NPV, no target). This is what you change.
- `main_dac_offshore_explore_near_optimal_test.py`: small test setup (one node, 5 typical days, electricity import). Use it as the pattern for the small model.
- `adopt_net0/wrappers/near_optimal.py`: `NearOptimalExplorer` (`const_cost: var_npv <= f* + ε|f*|`, `compute_bounds`, `support_function`, `find_nearest_point`, `save` → `approximation.npz` with inner `X` and outer `A z <= b`, scaled).
- `adopt_net0/wrappers/exploration_variables.py`: how axes are defined (`ev.technology`, `ev.network`, `ev.node_level`, `ev.model_level`, `ev.res_curtailment`).
- `dac_offshore/model_api.py` (`ModelApi`, test settings `nodes=`, `electricity_import=`, `solve_model("cost_at_emission_reduction")` → `_optimize_north_sea_dac(pos_limit, neg_target)`), `dac_offshore/typical_days.py`, `dac_offshore/runs.py`, `dac_offshore/global_vars.py`.
- pyoNearOpt (`oracle`, `prob_direction_explore`).

## 1. Ground rules

- Work on a new local git branch `near-optimal-repricing`. Commit in small steps with clear messages. **Do not push.**
- **Do not modify anything in `dac_offshore/input_data/` or `dac_offshore/clean_data/`.** All cost changes for the experiments are made **in memory** (after the data is read, before the model is constructed), or on a temporary copy outside the repo.
- **Do not run the full North Sea model.** All experiments use the small model of §3 with **1 typical day, no extreme periods**. If a single solve takes more than ~2 minutes, make the model smaller.
- Use the project's `.venv` and Gurobi as configured. The machine runs Windows.
- Keep existing behaviour of `NearOptimalExplorer` and the existing scripts working (backward compatible defaults). Existing tests in `tests/` must still pass.
- If something in the spec is ambiguous, make the most reasonable choice, write it down in the report, and continue. If you are truly blocked (e.g. a model quantity cannot be expressed linearly), stop that part, explain why in the report, and continue with the rest.
- **Keep the learnings log (§6) up to date as you go.** Write an entry as soon as you learn something, not at the end. Before each commit, check whether something new belongs in the log.
- **Exploration axes: only the 6 core axes of spec §13.** No optional axes (no K_mark axis, no S_off at storage nodes, no grid cost, no wind capacity, no battery cost).

## 2. Implementation

### 2.1 Cost units: everything in `var_npv` units (do this first)

All re-pricing adds terms of the form (φ − 1)·K to `var_npv`. So every K must be **the contribution of that cost group to `var_npv`**, in the same units (EUR, NPV), not annualised `var_capex` on its own.

- Find out exactly how `var_npv` is built from technology and network costs (CAPEX annuities, fixed O&M, variable O&M, discounting / number of years, typical-day weighting). Document the formula in the report.
- Build **linear Pyomo expressions** for:
  - `K_mark`: contribution of **offshore DAC** CAPEX + fixed O&M (all `DAC_Adsorption_offshore` blocks) to `var_npv`
  - `K_on`: same for onshore DAC
  - `K_DAC = K_on + K_mark`
  - `K_pipe`: contribution of **all CO₂ pipeline networks** (CAPEX, fixed O&M, variable/flow-dependent O&M) to `var_npv`. Find the CO₂ network names in the input data; do not guess.
- Check whether DAC CAPEX is purely proportional to `var_size` (no fixed per-unit or piecewise term). If yes, compute the coefficients `a_on`, `a_off` with K_on = a_on·S_on and K_mark = a_off·S_off, and verify at several solved points that |K − a·S| is at solver precision. If not, report it (then K_mark would need its own axis; ask me before adding one).
- Validate each K: at a solved point, `var_npv` minus all K's of disjoint groups must equal the cost of everything else (sanity check that nothing is double-counted or missing).

### 2.2 Exploration axes (exactly these 6)

| # | Name in code | Symbol | Definition |
|---|---|---|---|
| 1 | `NPV` | C | `ev.model_level("var_npv")`, also the `COST_VARIABLE` |
| 2 | `Negative emissions` | Q | `ev.model_level("var_emissions_neg")` |
| 3 | `DAC onshore capacity` | S_on | `ev.technology("var_size", technologies="DAC_Adsorption_onshore")` |
| 4 | `DAC offshore capacity` | S_off | `ev.technology("var_size", technologies="DAC_Adsorption_offshore")` |
| 5 | `CO2 pipeline cost` | K_pipe | the `var_npv` contribution of all CO₂ networks (§2.1) |
| 6 | `Curtailment` | Cu | as in the current script (generic production profile − generic production + `ev.res_curtailment()`) |

If an axis cannot be built with the existing `ev` helpers, extend `exploration_variables.py` in the same style. Check and correct the units in `UNITS` (e.g. whether DAC `var_size` is in MW or t/h).

### 2.3 Region (spec §13, constraints R1–R3)

- **R1**: all model constraints, plus positive emissions ≤ baseline emissions (as in the current script).
- **R2**: Q_min ≤ `var_emissions_neg` ≤ Q_max. This replaces the fixed target.
- **R3**: rising cost cap `var_npv <= C_ref + (1 + ε) · L(Q)`, with L(Q) the straight line through ΔC\*(Q_min) and ΔC\*(Q_max) (spec §11), ΔC\*(Q) = C\*(Q) − C_ref.

Code changes:

- `NearOptimalExplorer`: add an optional argument (e.g. `cost_limit`) that accepts a function `model -> linear Pyomo expression` used in `const_cost` as `var_npv <= cost_limit(model)`. Default: the current `f* + ε|f*|`. Make sure the constraint is in place before the persistent solver instance is set (`gurobi_persistent`), or added through the persistent solver interface. Save the cap definition (C_ref, ΔC\* at both ends, ε, Q_min, Q_max) in `exploration_info.json`.
- `main_dac_offshore_explore_near_optimal.py`:
  - new arguments `--q_min_mt`, `--q_max_mt`, `--epsilon` (now **relative to the DAC-related cost increase**, spec §2), plus the reference costs or the runs to read them from
  - start point: the optimum at Q_min (`_optimize_north_sea_dac` with `neg_target = Q_min`), not the No_DAC baseline design
  - **ε selection** (spec §13, step 2): given C_on(Q) and C_offmax(Q) at Q_min, Q_max and one target in between, ε = 1.5 × max of (C_on − C\*)/ΔC\* and (C_offmax − C\*)/ΔC\*. Implement this as a helper; allow overriding ε by argument.
  - check that the costs C_ref, C\*(Q), C_on(Q), C_offmax(Q) are all `var_npv` of runs with the **same typical days and the same objective penalties**. Find out whether `_optimize_north_sea_dac` and `_optimize_cost_penalized` add penalty terms to the objective that are not in `var_npv`, and whether that matters for comparing costs. Report it.
  - keep the old behaviour available (e.g. a flag), so old runs can be reproduced.

### 2.4 Feasible extremes (rule 1, spec §6)

Helper that, for a given fixed target Q (`var_emissions_neg >= Q`), with the cost cap **deactivated**, minimises or maximises one linear expression (e.g. S_off, K_pipe, K_DAC) and returns the value. Used for:

- S_off,max(Q) (needed for ξ < 1)
- S_off,min(Q) (should be 0; needed for ξ > 1)
- K_pipe,min(Q) (π > 1), K_pipe,max(Q) (π < 1), K_DAC,max(Q) (κ < 1)

And the corresponding check against the region: same optimisation **with** the cap, at the same fixed Q. Rule 1 holds for that direction if both agree within tolerance.

### 2.5 Re-pricing post-processing (new module, e.g. `dac_offshore/near_optimal_repricing.py`)

Works only on saved results (`approximation.npz`, `exploration_info.json`, `points.csv`), no model needed. Functions:

- `reprice(approx, Q, xi=1, pi=1, kappa=1)`: minimises C + (ξ − 1)·K_mark + (π − 1)·K_pipe + (κ − 1)·K_DAC over designs with Q(d) ≥ Q,
  - over the **inner approximation** (LP over convex weights λ of the points) → upper bound UB and the minimising point
  - over the **outer approximation** (`A z <= b`) → lower bound LB
  - with K_mark = a_off·S_off, K_DAC = a_on·S_on + a_off·S_off (coefficients from §2.1, saved with the results)
  - remember to unscale (z ↔ y) correctly
  - returns LB, UB, the minimising design's axis values, and **flags**: `cap_binding` (rule 3: the cost of the minimiser at parity is within tolerance of the cap at its Q), and the rule-1 status for that direction if the feasible extremes are available
- `lower_edge(approx, Q, x_grid)`: C₁(x, Q), the cheapest design for each offshore capacity x (spec §7)
- `offshore_vs_markup(approx, Q, xi_grid)`: optimal S_off and the near-optimal S_off range (within a given margin) for each ξ, both below and above 1 (spec §7c), plus ξ_first and ξ_sat
- `dac_cost_scan(approx, Q, kappa_grid)`: S_on + S_off and Cu at the minimiser for each κ, and κ\* (spec §9)
- plots in the style of the figures in the spec (if `figs/make_figs.py` is in the repo, reuse its style; otherwise: one axis per chart, direct labels, exact vs. conservative results visibly marked)

### 2.6 Ground-truth helper for the experiments

A function that builds and solves the small model at a fixed target Q **with changed cost data, in memory**:

- ξ: offshore DAC CAPEX and fixed O&M × ξ
- π: all CO₂ pipeline cost parameters × π
- κ: all DAC (onshore and offshore) CAPEX and fixed O&M × κ

Find where these cost parameters live after the data is read (hub.data / technology data objects) and scale them there, before `construct_model`. Verify the change took effect: K computed from the solved model must equal φ × K at input prices for the same design.

### 2.7 Tests

Add cheap unit tests where it makes sense (e.g. `cost_limit` argument builds the right constraint; `reprice` on a hand-made 2-D polytope gives the known answer; unscaling round-trips).

## 3. Small model for the experiments

- Use `ModelApi(..., nodes=[...], electricity_import=...)` as in `main_dac_offshore_explore_near_optimal_test.py`, **1 typical day, no extreme periods**.
- Choose the smallest node set that still has a real siting decision. Suggested: **2 onshore nodes** (one close to, one further from storage) and **2 offshore nodes** (one with CO₂ storage, one without storage but with wind), with the CO₂ pipeline and electricity arcs between them kept by the network restriction. Check in the topology data which nodes qualify; justify your choice in the report. If needed, add electricity import (as the test script) so the model stays feasible.
- Run the small-model **baseline (No_DAC)** first (positive-emission limit), then the target runs for scenarios `DAC`, `Onshore_DAC_only`, `Offshore_DAC_only` at the targets you need, all on the same typical day.
- Choose Q_min and Q_max for the small model: maximise negative emissions once (cost cap off) to get Q_tech, then e.g. Q_min = 20 % and Q_max = 60 % of Q_tech, and Q_mid in between. Make sure all three are reachable in `Offshore_DAC_only` too; if not, report it and use C_offmax from the feasible-extremes helper (maximise S_off, then minimise cost at that S_off).
- One climate year only (the first in `CLIMATE_YEARS`).
- ORACLE with tol = 0.05, enough iterations to converge (report the number). If it converges fast, also run tol = 0.02 for E8.

## 4. Verification experiments

For every experiment: record the numbers, the pass/fail result and a one-line explanation. "Within tolerance" means within δ = tol × (range of the NPV axis) plus solver tolerance; state δ in the report.

| ID | What to check | How | Pass criterion |
|---|---|---|---|
| **E0** | Pipeline runs | Baseline, target runs, exploration with the 6 axes and R1–R3, save, reload | Runs without errors; `exploration_info.json` contains the cap definition and the coefficients a_on, a_off |
| **E1** | Cost units (§2.1) | At 3 solved points: compare K_mark, K_on, K_pipe with the per-component costs reported in the results; check K = a·S for DAC | Differences at solver precision; formula of `var_npv` documented |
| **E2** | Rising cap (spec §11) | At Q_min, Q_mid, Q_max: compute the window (cap − C\*(Q)) / ΔC\*(Q) | ≥ ε at all three; ≈ ε at Q_min and Q_max |
| **E3** | Target slices are exact at parity | Reprice with ξ = π = κ = 1 at Q_min, Q_mid, Q_max; compare with the direct `DAC` target runs | Direct cost inside [LB − δ, UB + δ]; S_off of the direct run inside the near-optimal S_off range at the slice |
| **E4** | Extreme designs (rule 1) | Feasible extremes vs. region extremes at Q_min, Q_mid, Q_max: S_off,min, S_off,max, K_pipe,min, K_pipe,max, K_DAC,max | Report which directions rule 1 covers. Expect: S_off,min = 0 covered; S_off,max probably covered; K_DAC,max not covered |
| **E5** | Offshore markup ξ > 1 | ξ ∈ {1.2, 1.4, 1.6, 2.0} at Q_min and Q_max: reprice vs. ground truth (§2.6) | Where flagged exact: direct cost in [LB − δ, UB + δ] and direct S_off within the near-optimal S_off range. Where flagged conservative: UB ≥ direct cost − δ |
| **E6** | Offshore cheaper, ξ < 1 | ξ ∈ {0.4, 0.6, 0.8} at Q_min and Q_max, same comparison | As E5. Also check spec §8: does rule 1 (S_off,max in the region) predict correctly whether the results are exact? |
| **E7** | Forcing a failure | Repeat E6 with a deliberately small ε (e.g. one fifth of the value from step 2), such that S_off,max is **outside** the region | For small ξ, `cap_binding` must be True, and UB ≥ direct cost (conservative). Wherever `cap_binding` is False, the result must still be exact. This is the key test of rule 3 |
| **E8** | Pipeline costs | π ∈ {1.5, 2.0} and π ∈ {0.5, 0.25} at Q_min | Increases: exact if rule 1 holds. Decreases: exact where `cap_binding` is False, conservative elsewhere |
| **E9** | DAC cost and curtailment | κ ∈ {0.9, 0.8, 0.7, 0.6, 0.5, 0.4} at Q_min: reprice vs. ground truth; compare S_on + S_off and Cu | Exactness as rule 3 says. Report κ\* from both methods. Report whether DAC is oversized at all in the small model (it may not be, with one typical day) |
| **E10** | Combined change (rule 2) | ξ = 1.3 and π = 1.5 together, at Q_min | Same criteria as E5 |
| **E11** | Break-even formulas (spec §7) | From the lower edge C₁(x, Q_min): ξ_first, ξ_sat, and ξ_max(x) for 2–3 values of x. Check against bisection on ξ with ground-truth runs (a few solves) | Agree within the tolerance-induced error (spec §12, point 7) |
| **E12** | Bounds sanity | For every comparison above: LB ≤ direct ≤ UB when flagged exact | No violations beyond δ. If there are any, investigate (scaling, units, penalties) before reporting |

If any claim in the note turns out wrong, do not "fix" the experiment to make it pass. Report the counterexample with numbers and, if you can, explain why.

## 5. Report

Write the report to `Claude outputs/near_optimal_repricing_report.md` (create the folder if needed), with plots in `Claude outputs/near_optimal_repricing_figs/`. Structure:

1. **Summary** (≤ 10 lines): does the method work as described? Which claims held, which didn't?
2. **What was implemented**: files changed/added, new arguments, how to run it on the full model (exact commands), and the branch name with the list of commits.
3. **Decisions and findings on the model**: the `var_npv` formula, units of each axis, penalty terms, CO₂ network names, DAC cost linearity, the chosen small model (nodes, why), Q_tech, Q_min/Q_mid/Q_max, ε and how it was chosen, tol, iterations, runtimes.
4. **Results of E0–E12**: one table with ID, setting, re-priced LB/UB, direct result, flags, pass/fail; then short notes per experiment.
5. **Plots** with the small-model data: lower edge C₁(x) at Q_min; offshore capacity against ξ (0.4–2.0) with the near-optimal band, exact vs. conservative marked; E7 (forced failure); κ scan.
6. **Problems and open questions**: anything that did not work, anything that will be expensive on the full model (number of solves, expected runtime), and recommendations (e.g. tolerance, ε, number of iterations for the full runs).
7. **Corrections to `offshore_markup_from_near_optimal_space.md`**, if any (do not edit the note itself; list the proposed changes).

Keep the report factual and short. Numbers over prose. Link to the learnings log (§6) for details instead of repeating them.

## 6. Learnings log

Keep a separate document, **`Claude outputs/near_optimal_repricing_learnings.md`**, for everything you learn along the way. The report (§5) says *what the results are*; the learnings log says *what we now know that we didn't know before*, including what went wrong. It is meant for me and for future work on the full model and the paper.

**When to write:** continuously. Create the file at the very start, and add an entry every time you learn something: when you read the code, when something fails, when a number surprises you, when you change your approach. Do not reconstruct it at the end from memory. Commit it together with the code.

**What counts as a learning** (write it down even if it seems small):

- **Model and code (AdOpT-NET0, dac_offshore)**: how something actually works (e.g. how `var_npv` is built, where cost parameters live, what penalty terms exist, how networks are restricted to the node subset, how typical days are weighted), undocumented behaviour, pitfalls, bugs found (fixed or not)
- **Method (near-optimal, ORACLE, re-pricing)**: anything the note does not say or says differently; how ORACLE behaves (convergence, iterations, which axes are hard), how sensitive results are to ε and tol, cases where a rule was right but for a different reason
- **Numerics and solver**: scaling problems, tolerances, degenerate solutions, Gurobi settings that mattered, persistent-solver issues, runtimes per solve type
- **Data**: inconsistencies or surprises in the input data (costs, nodes, storage, capacities)
- **Workflow and tooling**: Windows, paths, environment, run folders, things that cost time and how to avoid them
- **Mistakes and dead ends**: what you tried that did not work and why, wrong assumptions you made (including mine in the spec or this task)
- **Implications for the full model and the paper**: what this means for the full North Sea runs (settings, runtime, risks) and for how results should be presented or caveated

**Entry format** (one entry per learning, newest at the bottom, numbered):

```markdown
### L<number>: <one-line title>
- **When / where:** <date and time>, <step or experiment ID, e.g. §2.1 or E7>, <file(s)>
- **Category:** <model/code | method | numerics | data | workflow | mistake | implication>
- **What happened:** <observation, 1–3 sentences>
- **Learning:** <what we now know, 1–3 sentences>
- **Evidence:** <numbers, log excerpt (short), file path, commit hash>
- **Consequence:** <what to do differently: code, full runs, paper, the spec note>
- **Confidence:** <high | medium | low>, <why>
```

**At the end of the task**, add at the **top** of the file:

1. **Top 10 learnings**: the ten most important entries, one line each, with links to their numbers
2. **Open questions**: what you could not resolve and how one could find out
3. **Checklist for the full-model runs**: concrete settings and checks that follow from the learnings (e.g. ε, tol, iterations, expected number of solves and runtime, which experiments to repeat on the full model)

Keep entries short and concrete. A learning without evidence should be marked low confidence.
