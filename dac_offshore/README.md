# DAC Offshore runs

All scripts are run from the repository folder. Global settings (scenarios, climate years,
CO2 and gas price, emission targets, `TEST`, threads, results folders) are in
`dac_offshore/global_vars.py`.

## Runs and `runs.csv`

Every call of a run script creates a new run folder in the results folder
(`SAVE_PATHS[--run_on]`, locally `dac_offshore/results`):

```
results/
  runs.csv                      one row per run: run, date, script, git commit, settings
  Run_1/
    run_settings.json           same settings as in runs.csv
    baseline_emissions_cy1995.json
    1995/No_DAC/                Summary.xlsx and one folder per solve
    2008/No_DAC/
  Run_2/
    ...
```

- `runs.csv` opens in Excel directly (`;`-separated, `sep=;` in the first line). Read it in
  Python with `dac_offshore.runs.read_runs(results_folder)`.
- Without `--task_id`, all tasks run in one run. On Euler, all tasks of an array job share
  one run.
- `--run Run_<n>`: add the results to an existing run instead (e.g. to repeat a failed task).

## Baseline first, then the runs that need it

The emission-target and near-optimal runs use the baseline emissions (and,
with typical days, the typical days) of a baseline run:

- `--baseline_run Run_<n>`: use this baseline run.
- Default: the latest run of `main_dac_offshore_run_baseline_emissions.py` in `runs.csv`
  with the same settings (`TEST`, `--typical_days`, and with typical days also `--td_method`,
  `--extreme_periods`). The baseline run that was used is in the `baseline_run` column.

| Step | Script |
|---|---|
| Baseline (No_DAC) | `main_dac_offshore_run_baseline_emissions.py` |
| Cost at emission targets | `main_dac_offshore_run_emission_target.py` |
| Near-optimal exploration (typical days only) | `main_dac_offshore_explore_near_optimal.py` (see `near_optimal/README.md`) |

Common arguments: `--run_on local|euler`, `--task_id <i>` (one task of `TASKS`, default:
all), `--run`, `--baseline_run`, and the typical days (`dac_offshore/typical_days.py`):
`--typical_days N` (default 0: full resolution), `--td_method 1|2`, `--[no-]extreme_periods`.

Example with 20 typical days, locally:

```
python main_dac_offshore_run_baseline_emissions.py --typical_days 20
python main_dac_offshore_run_emission_target.py --typical_days 20
python main_dac_offshore_explore_near_optimal.py --climate_year 1995 --typical_days 20 --epsilon 0.2
```

Without `--typical_days` (full resolution), the emission targets use the latest
full-resolution baseline.

## Euler

Set up (or update) the environment once, on a login node: `bash euler/00_setup.sh`. Then
create the input data (`dac_offshore/input_data`, not in git) once, and again after every
change to the clean data: `python main_dac_offshore_create_input_data.py`. Job
scripts in `euler/` (see the comments at the top of each), e.g.:

```
sbatch euler/01_baseline.sh 20          # typical days; without the number: full resolution
sbatch --dependency=afterok:<job id> euler/03_emission_target.sh 20
sbatch --dependency=afterok:<job id> euler/04_near_optimal.sh 1995 20 0.2
sbatch --dependency=afterok:<job id> euler/05_near_optimal_target.sh 2009 20
```

The resources in `01_baseline.sh` and `03_emission_target.sh` are for full resolution; for
typical days you can request less on the command line (see the comments in the scripts).

The dependent jobs take the latest matching baseline run when they start. If several
baselines with the same settings are running, add `--baseline_run Run_<n>` to the python
call in the job script.

## Near-optimal exploration

`main_dac_offshore_explore_near_optimal.py` has three explorations (`--cap`): around the
baseline design (`fixed`, the default), over a range of capture targets (`rising`) and at
one capture target (`target`, for re-pricing), with ORACLE or batch ORACLE (`--method`).
Setup, recommended settings and outputs: [`near_optimal/README.md`](near_optimal/README.md).

### Small test

`main_dac_offshore_explore_near_optimal_test.py` runs the baseline and the exploration in
one run on a small model: one node (`NODES`, default `DE1`), electricity imports at the node
(`ELECTRICITY_IMPORT`: limit, price, emission factor) and 5 typical days.

```
python main_dac_offshore_explore_near_optimal_test.py --max_iterations 5 --threads 4
```

The input data is not changed: the nodes and imports are applied when the data is read,
via the test settings of `ModelApi`:

```python
ModelApi(test=False, run_root=run_root, climate_year=1995, scenario="DAC",
         nodes=["DE1"],  # only these nodes and the network arcs between them
         electricity_import={"Import limit": 2000, "Import price": 100, "Import emission factor": 0})
```

`test=True` (as before) only cuts the model to a single time step, which does not work with
typical days.
