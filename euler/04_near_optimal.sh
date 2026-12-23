#!/bin/bash
# Near-optimal exploration (ORACLE) of the DAC scenario around the baseline design for one
# climate year, from the repository folder:
#   sbatch euler/04_near_optimal.sh <climate year> <number of typical days> [epsilon]
#   e.g. sbatch euler/04_near_optimal.sh 1995 20 0.2
# Needs the baseline of 01_baseline.sh with the same number of typical days
# (the latest such run in runs.csv, or add --baseline_run Run_<n> below):
#   sbatch --dependency=afterok:<job id of 01> euler/04_near_optimal.sh 1995 20
# Results go to near_optimal_eps<epsilon>_oracle in Run_<n>/<climate year>/DAC of a new run.
# This is the exploration around the No_DAC baseline design (--cap fixed). For re-pricing
# (offshore markup, pipeline and DAC cost) at given capture targets use 05_near_optimal_target.sh.
#SBATCH --job-name=dac_near_optimal
#SBATCH --time=24:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem-per-cpu=8G
#SBATCH --output=logs/%x_%j.out
#SBATCH --error=logs/%x_%j.err

USAGE="usage: sbatch euler/04_near_optimal.sh <climate year> <number of typical days> [epsilon]"
CLIMATE_YEAR=${1:?${USAGE}}
TYPICAL_DAYS=${2:?${USAGE}}
EPSILON=${3:-0.2}

module load stack/2024-06
module load gcc/12.2.0
module load python/3.12.8
module load gurobi/13.0.0

source /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore/.venv/bin/activate
cd /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore

python main_dac_offshore_explore_near_optimal.py --run_on euler --climate_year ${CLIMATE_YEAR} \
    --typical_days ${TYPICAL_DAYS} --epsilon ${EPSILON} --method oracle --threads ${SLURM_CPUS_PER_TASK}
