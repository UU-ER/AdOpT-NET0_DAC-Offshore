# Repo cleanup TODO

Status 2026-12-03, branch `near-optimal-exploration`. "No refs" means that no `.py` or `.sh`
file in the repo imports or calls the file.

## 1. Unused or one-off files (delete or move to an archive folder)

Top level:
- [x] `calculate_climate_stats.py`: no refs, last change 2025-05, paths of the old Utrecht PC (`C:\Users\6574114\...`)
- [x] `compare_h5s.py`, `compare_h5_newold.py`: no refs, 2025-05, Utrecht network paths; use `mes_north_sea.postprocessing.compare_results`
- [x] `claude_review.md`: input data review from 2026-10-23; move to `docs/` or `dac_offshore/claude_quick_analysis/`, or delete once its points are done
- [x] `CO2_Pipeline.json` (untracked): stray copy of network data at the top level; the real one is in the input/clean data
- [x] `validation/`: empty folder
- [x] `main2040.py`: already deleted (staged), commit it

`dac_offshore/`:
- [ ] `plot_networks.py`, `propose_connections.py`, `recalculate_network_arc_lengths.py`: no refs, one-off network tools (2026-09/10). Keep in a `tools/` subfolder or delete
- [ ] `new_network_connections.py`: only used by `recalculate_network_arc_lengths.py` (itself unused)
- [ ] `postprocessing.py`: hard-coded OneDrive path (`...\DAC-Offshore-MaianJan\cy1995`), predates the run folders; superseded by `claude_quick_analysis/data_reading`?
- [ ] `emission_data/`: baseline emissions of the old `2040_*` runs. New runs write them to `Run_<n>/`. Keep only as long as the old results are analysed
- [ ] `fix_1995_ws_data/`: one-off fix of the 1995 wind data (with a staged 15 MW turbine xlsx). Document it in the README and archive it
- [ ] `clean_data/capacity_factors/old/`, `cf_comparison.csv`, `validate_cfs.py` (untracked): leftovers of the capacity factor check; delete, or commit `validate_cfs.py` if it is still useful
- [ ] `clean_data/networks_cost/CO2_Pipeline_costs_per_arc.csv` (untracked): generated file, so either commit it or add it to `.gitignore`

Other folders:
- [ ] `validate_vre_potential/`: one-off check of the offshore wind potential bug (notes.md). Archive once the fix has gone into the data
- [ ] `mes_north_sea/`: the old MES North Sea project (2030/2040 H2 paper). `dac_offshore` does not import it any more. Still in use: `fix_1995_ws_data/rebuild_wind_1995_from_era5.py` (`CalculateReGeneration`, `mes_north_sea/clean_data/...`). Its `optimization/utilities.py` was only used by `main2040.py`. Decide whether to keep only what the 1995 rebuild needs, or the whole folder as an archive
- [ ] `adopt_net0/BUGREPORT_penalized_objective_typical_days.md` (untracked): a note inside the package; move it to `docs/` or a GitHub issue

## 2. Git and data hygiene

- [ ] `dac_offshore/input_data/` (1.2 GB) is untracked but **not in `.gitignore`**, so a `git add .` would add it
- [ ] `dac_offshore/claude_quick_analysis/results_*` (about 2 GB): the data is ignored, but only via nested rules; make it explicit
- [ ] `.gitignore`: `results` ignores every folder named `results`. Add `dac_offshore/input_data/` and `dac_offshore/results/.slurm_jobs` explicitly
- [ ] Old results `dac_offshore/results/2040_*`: archive them, or register them in `runs.csv` by hand so that everything is in one place
- [ ] Line endings: some files are LF, others CRLF (git warns). Add `*.py text eol=lf` to `.gitattributes` and normalise once

## 3. Inconsistent code

Run scripts:
- [ ] `from dac_offshore.global_vars import *` in every main script: use explicit imports
- [ ] Logging: some scripts call `logging.basicConfig`, others don't; `print` + `log.info` pairs everywhere. Pick one pattern (e.g. a helper `log_and_print`)

`dac_offshore/global_vars.py`:
- [ ] Commented-out "REDUCED RUNS" block with old names (`NEGATIVE_FRACTIONS`, `RUN_ID`). Delete it
- [ ] Typo `NEGATIVE_EMMISSIONS_MT` → `NEGATIVE_EMISSIONS_MT` (used in 2 scripts)
- [ ] `SCENARIOS`: check whether it is still needed (used in `create_input_data.py`)

`dac_offshore/model_api.py`:
- [ ] `solve_model`: the three branches repeat reading and writing the emission json. Use small helpers `_read_emissions` / `_write_emissions`
- [ ] `test=True` (1 time step) does not work with typical days; the node/import test settings are separate arguments. Possibly replace `test` with a `start_period`/`end_period` argument

Euler job scripts:
- [ ] The module/venv block is repeated in 7 files. Put it in `euler/env.sh` and `source` it

Near-optimal:
- [ ] Uncommitted change in `adopt_net0/wrappers/near_optimal.py` (crossover no longer forced to -1): decide on it. The one-node test failed with barrier errors without crossover
- [ ] The exploration fails after 1–2 ORACLE iterations on the one-node test (infeasible cut / barrier error), see the test runs

## 4. Documentation

- [ ] Top-level `README.md` is the AdOpT-NET0 package README. Add a short pointer to `dac_offshore/README.md` at the top
- [ ] `dac_offshore/README.md`: add the input data creation (`main_dac_offshore_create_input_data.py`) and the analysis scripts in `claude_quick_analysis`
