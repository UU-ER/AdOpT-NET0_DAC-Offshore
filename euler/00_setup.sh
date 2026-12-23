#!/bin/bash
# One-time setup (and update) of the Python environment on Euler. Run it on a login node,
# from the repository folder, not with sbatch:
#   bash euler/00_setup.sh
#
# - loads the modules of the job scripts and creates .venv (if it does not exist)
# - installs the dependencies of requirements.txt into a new .venv (the code itself is not
#   installed: the scripts import adopt_net0 and dac_offshore from the repository folder)
# - installs pyoNearOpt at the pinned commit, with the bbo extra (pypop7, needed by
#   batch_oracle). The GitHub repository is private: it is cloned with your SSH key to
#   $NEAR_OPTIMAL_TOOLS (default ~/near_optimal_tools), or an existing clone there is used
# - creates logs/ (the job scripts write their output there; SLURM fails silently without it)
# - checks that everything imports
set -euo pipefail

REPO=/cluster/home/jwiegner/AdOpT-NET0_DAC-Offshore
NEAR_OPTIMAL_TOOLS=${NEAR_OPTIMAL_TOOLS:-$HOME/near_optimal_tools}
NEAR_OPTIMAL_URL=git@github.com:evrenmturan/near_optimal_tools.git
NEAR_OPTIMAL_BRANCH=package_version
NEAR_OPTIMAL_COMMIT=fdfc614c6d0e696fbe4244cc539449905d9c8d5f  # package_version, 2026-12-13; results were produced with it

module load stack/2024-06
module load gcc/12.2.0
module load python/3.12.8
module load gurobi/13.0.0

cd ${REPO}
if [ ! -d .venv ]; then
    python -m venv .venv
    source .venv/bin/activate
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
else
    source .venv/bin/activate
fi
# gurobi_persistent needs gurobipy; same version as the gurobi module
python -c "import gurobipy" 2>/dev/null || python -m pip install "gurobipy==13.0.*"

# pyoNearOpt
if [ ! -d ${NEAR_OPTIMAL_TOOLS} ]; then
    git clone ${NEAR_OPTIMAL_URL} ${NEAR_OPTIMAL_TOOLS}
fi
# fetch the branch from the repository itself (an existing clone may point to another remote)
git -C ${NEAR_OPTIMAL_TOOLS} fetch ${NEAR_OPTIMAL_URL} ${NEAR_OPTIMAL_BRANCH}
if ! git -C ${NEAR_OPTIMAL_TOOLS} cat-file -e "${NEAR_OPTIMAL_COMMIT}^{commit}" 2>/dev/null; then
    echo "Commit ${NEAR_OPTIMAL_COMMIT} not found in ${NEAR_OPTIMAL_TOOLS} after fetching"
    echo "${NEAR_OPTIMAL_BRANCH} from ${NEAR_OPTIMAL_URL}. Remotes of the clone:"
    git -C ${NEAR_OPTIMAL_TOOLS} remote -v
    exit 1
fi
git -C ${NEAR_OPTIMAL_TOOLS} checkout --detach ${NEAR_OPTIMAL_COMMIT}
python -m pip install -e "${NEAR_OPTIMAL_TOOLS}[bbo]"

mkdir -p logs

python - <<'EOF'
import gurobipy
import pyoNearOpt
from pyoNearOpt import batch_oracle, oracle
import dac_offshore.near_optimal.exploration
print("pyoNearOpt", pyoNearOpt.__version__, "from", pyoNearOpt.__file__)
print("gurobi", gurobipy.gurobi.version())
print("setup ok")
EOF
