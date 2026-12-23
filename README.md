<p align="center">
  <img src="https://github.com/user-attachments/assets/b93fd630-6379-4c4f-b77b-96e9ab00f7c4" alt="Adopt_fulllogo" width="300"/>
</p>

<br><br>

[![Documentation Status](https://readthedocs.org/projects/adopt-net0/badge/?version=latest)](https://adopt-net0.readthedocs.io/en/latest/?badge=latest)
![Testing](https://github.com/UU-ER/AdOpT-NET0/actions/workflows/00deploy.yml/badge.svg?branch=develop)
[![codecov](https://codecov.io/gh/UU-ER/AdOpT-NET0/graph/badge.svg?token=RVR402OGG0)](https://codecov.io/gh/UU-ER/AdOpT-NET0)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![PyPI version](https://badge.fury.io/py/adopt-net0.svg)](https://pypi.org/project/adopt-net0/)
[![status](https://joss.theoj.org/papers/12578885161d419241e50c5e745b7a11/status.svg)](https://joss.theoj.org/papers/12578885161d419241e50c5e745b7a11)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.13384688.svg)](https://doi.org/10.5281/zenodo.13384688)

# AdOpT-NET0 - Advanced Optimization Tool for Networks and Energy

This is a python package to simulate and optimize multi energy systems. It can 
model conversion technologies and networks for any carrier and optimize the 
design and operation of a multi energy system.

## DAC offshore study

This repository uses AdOpT-NET0 for a study of direct air capture (DAC) in the North Sea
energy system: where DAC should be built (onshore, offshore next to CO₂ storage or wind),
what it costs to reach a negative-emission target, and how robust the siting is to cost
assumptions (offshore markup, pipeline and DAC cost). The study code is in
[`dac_offshore/`](dac_offshore); global settings (scenarios, climate years, CO₂ and gas
price, emission targets, threads, results folders) are in `dac_offshore/global_vars.py`.

- Scenarios: `No_DAC` (baseline), `DAC`, `Onshore_DAC_only`, `Offshore_DAC_only`
- Climate years: 1995, 2008, 2009
- Negative-emission targets: 2, 4, 6, 8 Mt CO₂/yr
- Time resolution: full year, or `--typical_days N` (same for a baseline and the runs that
  use it)

### Runs

All scripts run from the repository folder, locally (`--run_on local`) or on Euler
(`--run_on euler`, job scripts in [`euler/`](euler)). Every call creates a run
`Run_<n>` in the results folder, listed in `runs.csv` with its settings and git commit
([`dac_offshore/README.md`](dac_offshore/README.md)).

| # | Run | Script | Euler job | Needs | Result |
|---|---|---|---|---|---|
| 0 | Input data | `main_dac_offshore_create_input_data.py` | – | clean data | `dac_offshore/input_data/` |
| 1 | Baseline: cost-optimal system without DAC, its positive emissions are the limit of all DAC runs | `main_dac_offshore_run_baseline_emissions.py` | `01_baseline.sh` (one task per climate year) | 0 | `Run_<n>/baseline_emissions_cy<year>.json`, `Run_<n>/<year>/No_DAC/` |
| 2 | Cost at emission targets: minimum cost per scenario, target and climate year | `main_dac_offshore_run_emission_target.py` | `03_emission_target.sh` (36 tasks) | 1 | `Run_<n>/<year>/<scenario>/` |
| 3 | Near-optimal exploration at a capture target, for re-pricing (`--cap target`, batch ORACLE) | `main_dac_offshore_explore_near_optimal.py` | `05_near_optimal_target.sh` (one task per target) | 1, typical days | `.../DAC/near_optimal_target<q>Mt_.../` |
| – | Verification of the re-pricing on a 5-node model (local) | `main_dac_offshore_repricing_experiments.py`, `main_dac_offshore_repricing_analysis*.py` | – | – | `results/near_optimal_repricing/`, `Claude outputs/` |
| – | Small test of the near-optimal exploration around the baseline design (one node, local) | `main_dac_offshore_explore_near_optimal_test.py` | – | – | new run |

The runs that need a baseline take the latest baseline run with the same time resolution,
or the one given with `--baseline_run Run_<n>`. Options of every script:
`python <script> --help`.

Further explorations are available as options but not part of the study runs:
`--cap fixed` explores around the baseline design without a capture target (cost
≤ (1 + ε) × baseline cost, negative emissions free; `euler/04_near_optimal.sh`), and
`--cap rising` explores a range of capture targets at once (one exploration per target,
run 3, gives much tighter bounds).

### On Euler

```
bash euler/00_setup.sh                                               # once, on a login node
source .venv/bin/activate && python main_dac_offshore_create_input_data.py   # once, and after changes to the clean data
sbatch euler/01_baseline.sh 20                                       # 20 typical days
sbatch --dependency=afterok:<job id> euler/03_emission_target.sh 20
sbatch --dependency=afterok:<job id> euler/05_near_optimal_target.sh 2009 20
```

Run a pilot of a new job first (e.g. `sbatch --array=0 ...`) and check time and memory with
`sacct -j <job id> --format=JobID,Elapsed,MaxRSS`. Results are written to
`/cluster/scratch` (purged after two weeks). Recommended settings for the near-optimal
runs (climate year, typical days, workers): [`dac_offshore/near_optimal/README.md`](dac_offshore/near_optimal/README.md).

### Further reading

- [`dac_offshore/README.md`](dac_offshore/README.md): run folders, baselines, typical days, small test
- [`dac_offshore/near_optimal/README.md`](dac_offshore/near_optimal/README.md): near-optimal
  exploration and re-pricing, settings, outputs, code structure
- `offshore_markup_from_near_optimal_space.md`: the method (re-pricing the near-optimal space)
- `Claude outputs/near_optimal_batch_report.md` (and `_explained.md`): verification on the
  small model

## Installation
You can use the standard utility for installing Python packages by executing the
following in a shell:

```pip install adopt_net0```

Additionally, you need a [solver installed, that is supported by pyomo](https://pyomo.readthedocs.io/en/stable/solving_pyomo_models.html#supported-solvers)
(we recommend gurobi, which has a free academic licence).

Note for mac users: The export of the optimization results require a working
[hdf5 library](https://www.hdfgroup.org/solutions/hdf5/). On windows this should be
installed by default. On mac, you can install it with homebrew:

```brew install hdf5```

## Usage and documentation
The documentation and minimal examples of how to use the package can be found 
[here](https://adopt-net0.readthedocs.io/en/latest/index.html). We also provide a 
[visualization tool](https://resultvisualization.streamlit.app/) that is compatible 
with AdOpT-NET0.

## Dependencies
The package relies heavily on other python packages. Among others this package uses:

- [pyomo](https://github.com/Pyomo/pyomo) for compiling and constructing the model
- [pvlib](https://github.com/pvlib/pvlib-python) for converting climate data into 
  electricity output
- [tsam](https://github.com/FZJ-IEK3-VSA/tsam) for the aggregation of time series

## Credits
This tool was developed at Utrecht University.
