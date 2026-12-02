#!/bin/bash
# Near-optimal exploration of the DAC scenario around the baseline design, one array task per
# climate year (CLIMATE_YEARS in global_vars: 0 -> 1995, 1 -> 2008, 2 -> 2009), from the repository folder:
#   sbatch euler/04_near_optimal.sh <number of typical days> [epsilon] [oracle|probabilistic]
#   e.g. sbatch euler/04_near_optimal.sh 20 0.2 oracle
# Needs the baseline of 01_baseline_tsaggregation.sh with the same number of typical days:
#   sbatch --dependency=afterok:<job id of 01> euler/04_near_optimal.sh 20
# Results go to near_optimal_eps<epsilon>_<method> in the DAC run folder of each climate year.
#SBATCH --job-name=dac_near_optimal
#SBATCH --array=0-2
#SBATCH --time=24:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem-per-cpu=8G
#SBATCH --output=logs/%x_%A_%a.out
#SBATCH --error=logs/%x_%A_%a.err

TYPICAL_DAYS=${1:?usage: sbatch euler/04_near_optimal.sh <number of typical days> [epsilon] [oracle|probabilistic]}
EPSILON=${2:-0.2}
METHOD=${3:-oracle}

CLIMATE_YEARS=(1995 2008 2009)
CLIMATE_YEAR=${CLIMATE_YEARS[${SLURM_ARRAY_TASK_ID}]}

module load stack/2024-06
module load gcc/12.2.0
module load python/3.12.8
module load gurobi/13.0.0

source /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore/.venv/bin/activate
cd /cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore

python main_dac_offshore_explore_near_optimal.py --run_on euler --climate_year ${CLIMATE_YEAR} \
    --typical_days ${TYPICAL_DAYS} --epsilon ${EPSILON} --method ${METHOD} --threads ${SLURM_CPUS_PER_TASK}
