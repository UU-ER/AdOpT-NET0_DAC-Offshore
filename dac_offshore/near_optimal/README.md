# Near-optimal exploration of the DAC offshore model

This package explores the near-optimal space of the North Sea DAC model, i.e. all
designs that cost at most a little more than the optimum, and **re-prices** it for
cost changes: offshore DAC markup ξ, CO₂ pipeline cost π and DAC cost κ. One exploration
answers all these questions without new model runs, and shows how much freedom of choice
is left around each answer. Rules 1 and 3 of the spec say when a re-priced answer is exact.

It builds on [AdOpT-NET0](https://github.com/UU-ER/AdOpT-NET0) (the model, and the
explorer `adopt_net0.wrappers.NearOptimalExplorer`) and on
[pyoNearOpt](https://github.com/evrenmturan/near_optimal_tools) (ORACLE and batch ORACLE).
Method and verification on a small model: `Claude outputs/near_optimal_batch_report.md`
(readable version: `near_optimal_batch_explained.md`).

## Installation

On Euler, once and after every update of the code, from the repository folder on a login
node:

```
bash euler/00_setup.sh
```

This creates `.venv` with the dependencies of `requirements.txt` (the code itself is not
installed: the scripts run from the repository folder) and installs pyoNearOpt at the
pinned commit `fdfc614` (branch `package_version`) with the `bbo` extra (needed by batch
ORACLE). The pyoNearOpt repository is private: the script clones it with your SSH key, or
uses an existing clone in `$NEAR_OPTIMAL_TOOLS` (default `~/near_optimal_tools`).

Locally: `pip install -r requirements.txt`, then `pip install -e "<near_optimal_tools>[bbo]"`
at the same commit. A Gurobi licence is needed; batch ORACLE starts one Gurobi process per worker.

## Running on Euler

```
source .venv/bin/activate
python main_dac_offshore_create_input_data.py                   # once, and after changes to the clean data
sbatch euler/01_baseline.sh 20                                  # No_DAC baseline, 20 typical days
sbatch --dependency=afterok:<job id> euler/05_near_optimal_target.sh 2009 20
```

`05_near_optimal_target.sh` runs one array task per capture target (2, 4, 6, 8 Mt/yr). Each
task explores the region at its target with batch ORACLE: the main process solves the
references, the bounds and the rule 1 checks, and the worker processes solve the batches of
support functions in parallel. All tasks write into one run `Run_<n>` in
`/cluster/scratch/jwiegner/AdOpT_DAC-Offshore/results`. Scratch is purged after two weeks:
copy the results.

**Start with a pilot** of one target, then check the time per solve and the memory
(`sacct -j <job id> --format=JobID,Elapsed,MaxRSS`) before the other targets:

```
sbatch --array=0 euler/05_near_optimal_target.sh 2009 20
```

The exploration around the baseline design (`--cap fixed`, ORACLE) is
`euler/04_near_optimal.sh`. All options: `python main_dac_offshore_explore_near_optimal.py --help`.

## Recommended settings

| Setting | Value | Why |
|---|---|---|
| Climate year | **2009** | Closest to the mean of the three climate years in both offshore (0.556 vs. mean 0.569) and onshore wind (0.349 vs. 0.351) capacity factors. 1995 has the weakest onshore wind (0.325, favours offshore), 2008 the strongest (0.378). Run 1995 and 2008 afterwards as a sensitivity (one job each). |
| Typical days | **20, with extreme periods** | Must be the same as the baseline run. As the emission-target runs, so all costs are comparable. At least 10 are needed for the curtailment / DAC cost question (with 1 typical day there is almost no curtailment). More days multiply the memory of every model copy. |
| Capture targets | **2, 4, 6, 8 Mt/yr** | As the emission-target runs (`NEGATIVE_EMMISSIONS_MT`). One exploration per target gives bounds 16–47× tighter than one over a range (small model). |
| ε | **rule `on` (1.5 × all-onshore gap), at least 0.05** (`--epsilon_min 0.05`) | The rule puts the cheapest all-onshore design in the region (ξ > 1 exact). At low targets the gap is tiny (2009: 0.7 % of ΔC* at 2 Mt, 2008: 0.03 %), so the floor keeps a meaningful region; for 2009 it applies at all four targets. The design with the most offshore DAC (idle platforms) is far more expensive: ξ < 1 relies on rule 3. |
| Method | **batch** | No duals, so none of ORACLE's numerical problems on the unscaled model; the solves run in parallel. |
| Workers / batch size | **4** (20 CPUs) for the pilot, then **8** (36 CPUs) | Batch size = workers. 3.2–3.4× speed-up with 4 on the small model; on the full model, where solves dominate, close to the number of workers. Euler nodes have 128 CPUs, so CPUs are not the limit, memory is: ≈ (1 + workers) × one model copy. With 8 workers the 4 targets need 144 CPUs (2 nodes); 6 workers (28 CPUs) fit all 4 on one node. Beyond 8, the extra directions are random fills and add less. |
| Gurobi threads | **4 per process** | Barrier gains little beyond 4–8 threads; 4 workers × 4 + 4 for the main process = 20 CPUs. |
| Tolerance, iterations | **0.05, 200** | The small model converged in 13–19 iterations. The stopping test is on sampled directions: compute the certified distance afterwards (below). |
| Solver | **`{"Crossover": -1}`** | Without crossover, some support solves were inaccurate on the small model (learnings B4, B5). |
| Questions | **`--queue default`** | ξ ∈ {0.5, 0.8, 1.2, 1.5, 2.0}, π ∈ {0.5, 1.5}, κ ∈ {0.5, 0.8}, answered exactly over the region. Add the questions of the paper. |
| Time, memory | **24 h, 8 GB per CPU** | Estimates: about 30 GB per model copy with 20 typical days. Adjust after the pilot. |

## Outputs

`Run_<n>/<climate year>/DAC/near_optimal_target<q>Mt_eps<ε>_batch_tol0.05/`:

- `points.csv`: exploration variables of all solves (first row: optimum at the target)
- `approximation.npz`: inner and outer approximation (scaled), ZEN-garden MGA format
- `exploration_info.json`: cost cap, reference costs, ε, rule 1 checks, solve times,
  numerical diagnostics (`support_corrections` should be small, below about 1e-3)
- `batch_history.json`: sampled gap per iteration

Re-pricing needs no model: `dac_offshore.near_optimal.repricing.Exploration.load(<folder>)`,
then `reprice(exploration, q, xi=1.3)`. Before reporting a bound, compute the certified
worst-case distance (`certified_distance` in `main_dac_offshore_repricing_analysis_batch.py`):
the sampled gap that batch ORACLE stops on was up to 1.8× too optimistic.

## Code structure

| Module | Content |
|---|---|
| `costs` | cost groups (K_on, K_mark, K_pipe), DAC cost coefficients, cost changes in the data |
| `caps` | cost caps (rising over a range of targets, flat at one target), choice of ε |
| `variables` | exploration variables, units, re-pricing axes |
| `model_setup` | DAC model on the baseline typical days, baseline design, solves, reference costs |
| `checks` | rule 1 checks |
| `methods` | ORACLE and batch ORACLE runs, re-pricing questions as support directions |
| `workers` | parallel support solves (one model copy per process) |
| `exploration` | the three explorations (fixed, rising, target) |
| `repricing` | re-pricing of saved explorations |
| `small_model`, `analysis`, `plots` | verification on the 5-node test model |

Entry points: `main_dac_offshore_explore_near_optimal.py` (explorations),
`main_dac_offshore_repricing_experiments.py` and `main_dac_offshore_repricing_analysis*.py`
(verification on the small model).
