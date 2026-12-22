#!/bin/bash
# Cost at emission target, one array task per negative fraction x DAC scenario x climate year,
# from the repository folder:
#   sbatch euler/03_emission_target.sh [number of typical days, default 0: full resolution]
#   sbatch --dependency=afterok:<job id of 01> euler/03_emission_target.sh [number of typical days]
# Needs the baseline emissions of 01_baseline.sh with the same number of typical days (the latest
# such baseline run in runs.csv, or add --baseline_run Run_<n> below). Results in a new run Run_<n>.
# The resources are for full resolution, with typical days less is enough, e.g.
#   sbatch --time=2:00:00 --cpus-per-task=8 --mem-per-cpu=8G euler/03_emission_target.sh 20
# Number of tasks: see TASKS in main_dac_offshore_run_emission_target.py
#SBATCH --job-name=dac_emission_target
#SBATCH --array=0-35
#SBATCH --time=8:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem-per-cpu=16G
#SBATCH --output=logs/%x_%A_%a.out
#SBATCH --error=logs/%x_%A_%a.err

TYPICAL_DAYS=${1:-0}

module load stack/2024-06
module load gcc/12.2.0
module load python/3.12.8
module load gurobi/13.0.0

source /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore/.venv/bin/activate
cd /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore

python main_dac_offshore_run_emission_target.py --task_id ${SLURM_ARRAY_TASK_ID} --run_on euler \n    --typical_days ${TYPICAL_DAYS}
