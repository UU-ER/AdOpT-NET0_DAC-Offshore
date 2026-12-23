"""
Test of main_dac_offshore_explore_near_optimal.py on a small model: one node (DE1, the
first German onshore node) with electricity imports, 5 typical days. The input data stays
untouched, the nodes and imports are set when the data is read (ModelApi test settings).

Both steps run in the same run Run_<n> (documented in runs.csv in the results folder):

1. No_DAC baseline with the typical days, as main_dac_offshore_run_baseline_emissions.py
   (results in Run_<n>/<climate year>/No_DAC, baseline emissions in
   Run_<n>/baseline_emissions_cy<climate year>.json)
2. Optimum and near-optimal exploration of the DAC model on the same days, as
   main_dac_offshore_explore_near_optimal.py --cap fixed (results in
   Run_<n>/<climate year>/DAC)
"""

import argparse
import logging

from adopt_net0.wrappers import exploration_variables as ev
from dac_offshore import typical_days as td
from dac_offshore.global_vars import BASELINE_SCENARIO, SAVE_PATHS
from dac_offshore.model_api import ModelApi
from dac_offshore.near_optimal.exploration import run_exploration_fixed
from dac_offshore.near_optimal.model_setup import SCENARIO, build_model
from dac_offshore.near_optimal.variables import CURTAILMENT
from dac_offshore.runs import add_run_arguments, job_run
from main_dac_offshore_explore_near_optimal import add_arguments, run_settings

NODES = ["DE1"]
# Electricity imports at the node (constant over time)
ELECTRICITY_IMPORT = {
    "Import limit": 20000,  # MW
    "Import price": 100,  # EUR/MWh
    "Import emission factor": 0,  # t/MWh
}
TYPICAL_DAYS = 5
EXTREME_PERIODS = False  # True: extreme days are added to the typical days

# Only components at the node (no offshore DAC, no networks). No negative emissions:
# there is no CO2 storage at the node, they are 0 in the whole near-optimal region
EXPLORATION_VARIABLES = {
    "Battery investment cost": ev.technology(
        "var_capex", technologies="Storage_Battery*"
    ),
    "Electricity import": ev.node_level("var_import_flow", index="electricity"),
    "Curtailment": CURTAILMENT,
    "NPV": ev.model_level("var_npv"),
}


def main(args):
    test_settings = {"nodes": NODES, "electricity_import": ELECTRICITY_IMPORT}
    run_root = job_run(
        SAVE_PATHS[args.run_on],
        run_settings(args, EXPLORATION_VARIABLES, **test_settings),
        args.run,
    )

    # 1. Baseline, as main_dac_offshore_run_baseline_emissions
    m_baseline = ModelApi(
        test=False,
        run_root=run_root,
        climate_year=args.climate_year,
        scenario=BASELINE_SCENARIO[0],
        **test_settings,
    )
    td.build_model_reduced_ts(
        m_baseline,
        args.typical_days,
        args.td_method,
        td.TECHNOLOGIES_WITH_FULL_RES,
        args.extreme_periods,
    )
    m_baseline.define_save_paths()
    m_baseline.threads = args.threads
    m_baseline.construct_model()
    m_baseline.solve_model(optimization_type="cost")
    del m_baseline

    # 2. Near-optimal exploration, as main_dac_offshore_explore_near_optimal --cap fixed
    m_api = ModelApi(
        test=False,
        run_root=run_root,
        climate_year=args.climate_year,
        scenario=SCENARIO,
        **test_settings,
    )
    build_model(m_api, args.typical_days, args.td_method, args.extreme_periods)
    td.check_baseline_sequence(m_api, run_root)
    run_exploration_fixed(m_api, args, run_root, EXPLORATION_VARIABLES)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    parser = argparse.ArgumentParser()
    add_arguments(parser, typical_days=TYPICAL_DAYS, extreme_periods=EXTREME_PERIODS)
    add_run_arguments(parser)
    main(parser.parse_args())
