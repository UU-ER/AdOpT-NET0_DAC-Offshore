#!/bin/bash
# Near-optimal exploration at one capture target per array task (--cap target), with batch
# ORACLE and parallel support solves, for re-pricing (offshore markup, pipeline and DAC
# cost). From the repository folder:
#   sbatch euler/05_near_optimal_target.sh [climate year] [number of typical days] [baseline run]
#   e.g. sbatch euler/05_near_optimal_target.sh 2009 20
# Needs a baseline with the same typical days: the latest run of 01_baseline.sh in runs.csv,
# or a given run folder in the results folder (e.g. an older baseline run, see status.md):
#   sbatch --dependency=afterok:<job id of 01> euler/05_near_optimal_target.sh 2009 20
#   sbatch euler/05_near_optimal_target.sh 2009 20 2040_1_M1_Extreme_20
# The baseline folder needs baseline_emissions_cy<year>.json and <year>/No_DAC with the
# baseline solve (optimization_results.h5, Summary.xlsx). The typical days are checked
# against it: the job stops if they differ.
# All targets go to one new run Run_<n>, in
# Run_<n>/<climate year>/DAC/near_optimal_target<q>Mt_eps<epsilon>_batch_tol<tol>.
#
# Targets: TARGETS_MT below (one array task each, --array=0-<number of targets - 1>).
# Processes: 1 main process and WORKERS worker processes (WORKER_THREADS gurobi threads
# each), each with its own copy of the model. WORKERS follows from --cpus-per-task:
# (cpus - 4) / WORKER_THREADS, e.g. 20 cpus -> 4 workers, 36 cpus -> 8 workers. The main
# process solves alone before the batches (optimum, bounds) and gets all cpus; during the
# batches it only waits for the workers.
# Reference costs: read from dac_offshore/emission_data/references_cy<year>_<baseline
# run>.json if it exists (main_dac_offshore_references_from_runs.py), otherwise solved.
# Memory: about (1 + WORKERS) x the memory of one emission-target
# run with the same typical days (sacct -j <job id> --format=MaxRSS), plus 30 %.
# The defaults below assume about 30 GB per model copy with 20 typical days: check this
# with a pilot run of one target first (sbatch --array=0 ...).
# Euler nodes have 128 CPUs, each array task is scheduled on its own. After the pilot,
# prefer more workers to more threads (barrier gains little beyond 4-8 threads):
#   sbatch --cpus-per-task=36 euler/05_near_optimal_target.sh 2009 20   # 8 workers
#   sbatch --cpus-per-task=28 euler/05_near_optimal_target.sh 2009 20   # 6 workers, 4 tasks fit one node
# if (1 + workers) x MaxRSS of the pilot per model copy fits the memory (sinfo -o "%n %c %m").
#SBATCH --job-name=dac_near_optimal_target
#SBATCH --array=0-3
#SBATCH --time=24:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=20
#SBATCH --mem-per-cpu=8G
#SBATCH --output=logs/%x_%A_%a.out
#SBATCH --error=logs/%x_%A_%a.err

CLIMATE_YEAR=${1:-2009}
TYPICAL_DAYS=${2:-20}
TARGETS_MT=(2 4 6 8)  # NEGATIVE_EMMISSIONS_MT in dac_offshore/global_vars.py
WORKER_THREADS=4
WORKERS=$(( (SLURM_CPUS_PER_TASK - 4) / WORKER_THREADS ))
MAIN_THREADS=${SLURM_CPUS_PER_TASK}
Q_MT=${TARGETS_MT[$SLURM_ARRAY_TASK_ID]}
BASELINE_RUN=${3:-}  # empty: the latest matching baseline run in runs.csv
BASELINE_ARG=${BASELINE_RUN:+--baseline_run ${BASELINE_RUN}}
REFERENCES=dac_offshore/emission_data/references_cy${CLIMATE_YEAR}_${BASELINE_RUN}.json
REFERENCES_ARG=""
if [ -n "${BASELINE_RUN}" ] && [ -f "${REFERENCES}" ]; then
    REFERENCES_ARG="--references_json ${REFERENCES}"
fi

module load stack/2024-06
module load gcc/12.2.0
module load python/3.12.8
module load gurobi/13.0.0

source /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore/.venv/bin/activate
cd /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore

echo "Target ${Q_MT} Mt/yr, climate year ${CLIMATE_YEAR}, ${TYPICAL_DAYS} typical days, ${WORKERS} workers, baseline run: ${BASELINE_RUN:-latest in runs.csv}, references: ${REFERENCES_ARG:-solved}"
python main_dac_offshore_explore_near_optimal.py --run_on euler \
    --climate_year ${CLIMATE_YEAR} --typical_days ${TYPICAL_DAYS} \
    --cap target --q_mt ${Q_MT} --epsilon_rule on --epsilon_min 0.05 \
    --method batch --workers ${WORKERS} --batch_size ${WORKERS} \
    --threads ${MAIN_THREADS} --worker_threads ${WORKER_THREADS} \
    --queue default --tolerance 0.05 --max_iterations 200 --no-rule1_checks \
    --solver_options '{"Crossover": -1}' ${BASELINE_ARG} ${REFERENCES_ARG}
