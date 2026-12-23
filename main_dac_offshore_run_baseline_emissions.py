"""
No_DAC baseline: cost-optimal system and its (positive) emissions, the emission limit of
the runs with DAC. With --typical_days N, on N typical days (dac_offshore.typical_days),
otherwise at full resolution.

One task per climate year (--task_id, default: all). Each run is a new run Run_<n> in the
results folder (dac_offshore.runs), the baseline emissions are saved in
Run_<n>/baseline_emissions_cy<climate year>.json.
"""

import argparse
import itertools

from dac_offshore import typical_days as td
from dac_offshore.global_vars import BASELINE_SCENARIO, CLIMATE_YEARS, SAVE_PATHS, TEST
from dac_offshore.model_api import ModelApi
from dac_offshore.runs import add_run_arguments, job_run, run_settings

TASKS = list(itertools.product(BASELINE_SCENARIO, CLIMATE_YEARS))


def run_task(task_id, run_root, args):
    """
    Baseline of one climate year, in run_root
    """
    scenario, climate_year = TASKS[task_id]
    m_api = ModelApi(
        test=TEST, run_root=run_root, climate_year=climate_year, scenario=scenario
    )
    if args.typical_days:
        td.build_model_reduced_ts(
            m_api,
            args.typical_days,
            args.td_method,
            td.TECHNOLOGIES_WITH_FULL_RES,
            args.extreme_periods,
        )
    else:
        m_api.build_model()
    m_api.define_save_paths()
    m_api.construct_model()
    m_api.solve_model(optimization_type="cost")


def add_arguments(parser):
    parser.add_argument("--task_id", type=int, default=None, help="default: all")
    parser.add_argument(
        "--run_on", type=str, default="local", choices=["local", "euler"]
    )
    td.add_arguments(parser)
    add_run_arguments(parser)


def main(args):
    settings = {"tsa_settings": td.TSA_SETTINGS} if args.typical_days else {}
    run_root = job_run(
        SAVE_PATHS[args.run_on],
        run_settings(
            args, scenarios=BASELINE_SCENARIO, climate_years=CLIMATE_YEARS, **settings
        ),
        args.run,
    )
    task_ids = range(len(TASKS)) if args.task_id is None else [args.task_id]
    for task_id in task_ids:
        run_task(task_id, run_root, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    add_arguments(parser)
    main(parser.parse_args())
