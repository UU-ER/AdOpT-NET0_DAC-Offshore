#!/bin/bash
# Baseline emissions, one array task per climate year, from the repository folder:
#   sbatch euler/01_baseline.sh [number of typical days, default 0: full resolution]
#   sbatch --dependency=afterok:<job id of 01> euler/03_emission_target.sh [number of typical days]
# All tasks write to one new run Run_<n> (documented in runs.csv in the results folder).
# The resources are for full resolution, with typical days less is enough, e.g.
#   sbatch --time=3:00:00 --cpus-per-task=8 euler/01_baseline.sh 20
# Number of tasks: see TASKS in main_dac_offshore_run_baseline_emissions.py
#SBATCH --job-name=dac_baseline
#SBATCH --array=0-2
#SBATCH --time=8:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem-per-cpu=8G
#SBATCH --output=logs/%x_%A_%a.out
#SBATCH --error=logs/%x_%A_%a.err

TYPICAL_DAYS=${1:-0}

module load stack/2024-06
module load gcc/12.2.0
module load python/3.12.8
module load gurobi/13.0.0

source /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore/.venv/bin/activate
cd /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore

python main_dac_offshore_run_baseline_emissions.py --task_id ${SLURM_ARRAY_TASK_ID} --run_on euler \n    --typical_days ${TYPICAL_DAYS} || exit 1
