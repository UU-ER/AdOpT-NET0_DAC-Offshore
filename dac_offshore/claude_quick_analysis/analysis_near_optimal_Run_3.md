# Near-optimal space: Run_3, 1995, DAC (ε = 20 %, ORACLE)

Exploration: `dac_offshore/results/Run_3/1995/DAC/near_optimal_eps0.2_oracle`
(`main_dac_offshore_explore_near_optimal_test.py`, commit 56123c30).

**This is the test model:** one node (DE1), 5 typical days, electricity imports of up to
20 GW at 100 EUR/MWh with no emissions, and a CO2 price of 189 EUR/t. There is no CO2 storage
at the node, so DAC is not part of the explored space. The results check that the method and
the tooling work. They say nothing about the North Sea system.

## Reproduce

```
cd dac_offshore/claude_quick_analysis
python plot_near_optimal.py ../results/Run_3/1995/DAC/near_optimal_eps0.2_oracle
```

This writes to `near_optimal/Run_3_1995_DAC_near_optimal_eps0.2_oracle/`:
`figures/fig1–4*.png` and `data/{ranges,cost_slices,points,summary}.csv/json`.
The geometry is in `data_reading/near_optimal.py`, which uses scipy only, so pyoNearOpt
is not needed. The script works on any exploration folder. `--cost` names the cost
variable, and `UNITS` in the script sets the display units.

## Explored variables

Four variables are explored. Values are annual totals as in the model; typical days are
weighted.

| Variable | Optimum | Range at ε = 20 % |
|---|---|---|
| Battery investment cost (var_capex) | 0 bn EUR | 0 – 1.94 bn EUR |
| Electricity import | 68.5 TWh | 43.6 – 116.8 TWh |
| Curtailment | 1.06 TWh | 0 – 34.0 TWh |
| NPV (var_npv) | 9.73 bn EUR | 9.73 – 11.68 bn EUR |

## Convergence

![convergence](near_optimal/Run_3_1995_DAC_near_optimal_eps0.2_oracle/figures/fig4_convergence.png)

- **Stopping point:** ORACLE converged after 20 iterations (28 model solves, each about 1 s).
  The largest distance between the inner and outer approximation fell to 0.044, below the
  tolerance of 0.05. Distances are measured in the space where each variable is scaled to
  its near-optimal range.
- **Volume:** the inner approximation has 25 vertices and covers 77 % of the volume of the
  outer approximation (26 inequalities). All points satisfy the outer inequalities to
  within 3e-9.
- **Where it is loose:** the approximation is weakest close to the optimum. At 0 % cost
  increase the outer bound still allows 63–75 TWh of import, but the true value is exactly
  68.5 TWh. The tolerance is a fraction of the *full* ε-range, so thin slices near the
  optimum are resolved coarsely. For statements at small cost increases, run with a smaller
  ε or a tighter tolerance.

## Shape of the near-optimal region

![projections](near_optimal/Run_3_1995_DAC_near_optimal_eps0.2_oracle/figures/fig1_projections.png)

![cost slices](near_optimal/Run_3_1995_DAC_near_optimal_eps0.2_oracle/figures/fig2_cost_slices.png)

The ranges below come from the inner approximation, so each one is achievable:

| Allowed cost increase | Battery cost [bn EUR] | Import [TWh] | Curtailment [TWh] |
|---|---|---|---|
| +5 % | 0 – 0.48 | 55.3 – 93.1 | 0.2 – 10.7 |
| +10 % | 0 – 0.97 | 50.4 – 106.8 | 0 – 18.5 |
| +20 % | 0 – 1.94 | 43.6 – 116.8 | 0 – 34.0 |

- **Batteries are cost, not value.** The battery range grows almost one-for-one with the
  budget: at +20 % up to 1.94 bn of the 1.95 bn budget can go into batteries. Batteries
  therefore barely save any other cost at this node. Their only role is at the edge of the
  region: the minimum import (43.6 TWh) needs 1.2 bn EUR of batteries plus 14 TWh of
  curtailment. Without batteries the minimum is about 48.5 TWh, and that requires 34 TWh of
  curtailment.
- **Import is the flexible variable, and it is asymmetric.** Raising import is cheaper than
  lowering it. Within +5 %, import can rise by 25 TWh but only fall by 13 TWh, which is about
  20 versus 37 EUR per MWh of deviation. At the maximum import (116.8 TWh) the NPV equals the
  import cost (116.8 TWh × 100 EUR/MWh = 11.68 bn EUR). In that corner the system covers
  demand with imports and existing capacity, and it still curtails 11.7 TWh of existing RES.
- **Lower import means more curtailment or batteries.** The import–curtailment projection
  shows the trade-off. Low import requires overbuilt RES, which is curtailed (up to 34 TWh at
  about 48 TWh import) or shifted with batteries. High import comes with low curtailment.
  Battery cost and curtailment compete for the same budget: the region is a triangle in
  that projection.
- **The cost optimum is a corner.** It sits at zero batteries and almost no curtailment (red
  star). Cheap alternatives move mainly along the import axis.

![parallel coordinates](near_optimal/Run_3_1995_DAC_near_optimal_eps0.2_oracle/figures/fig3_parallel_coordinates.png)

Most ORACLE solves lie on the cost limit (NPV = +20 %). This is expected: they are points
on the boundary of the region. Only the cut-off directions produce interior points.

## Notes for the full runs

- The full exploration variables (DAC onshore/offshore capacity, grid cost, negative
  emissions; `EXPLORATION_VARIABLES` in `main_dac_offshore_explore_near_optimal.py`) need
  entries in `UNITS` in `plot_near_optimal.py`. Without one, a variable is shown in model
  units.
- `fig1` has (n−1)² panels and the vertex enumeration grows quickly with the dimension. Both
  are fine up to about 7 variables. Beyond that, plot selected pairs.
- Solve 7 repeats the optimum (it is the minimum-NPV bound solve). It is harmless.
