"""
Cost at emission targets: DAC scenarios with a negative-emission target and the positive
emissions limited to the baseline emissions of a baseline run (--baseline_run, default:
the latest baseline run with the same typical days). With --typical_days N, on the typical
days of that baseline run (dac_offshore.typical_days), otherwise at full resolution.

One task per (negative-emission target, scenario, climate year) (--task_id, default: all).
Each run is a new run Run_<n> in the results folder (dac_offshore.runs).
"""

import argparse
import itertools

from dac_offshore import typical_days as td
from dac_offshore.global_vars import (
    BASELINE_SCENARIO,
    CLIMATE_YEARS,
    DAC_SCENARIOS,
    NEGATIVE_EMMISSIONS_MT,
    SAVE_PATHS,
    TEST,
)
from dac_offshore.model_api import ModelApi
from dac_offshore.runs import (
    add_run_arguments,
    find_baseline_run,
    job_run,
    run_settings,
)

TASKS = list(itertools.product(NEGATIVE_EMMISSIONS_MT, DAC_SCENARIOS, CLIMATE_YEARS))


def run_task(task_id, run_root, baseline_root, args):
    """
    One emission target, in run_root, with the baseline emissions (and typical days) of
    baseline_root
    """
    neg_target_mt, scenario, climate_year = TASKS[task_id]
    m_api = ModelApi(
        test=TEST,
        run_root=run_root,
        climate_year=climate_year,
        scenario=scenario,
        baseline_root=baseline_root,
    )
    if not m_api.baseline_emissions_path.exists():
        raise FileNotFoundError(
            f"{m_api.baseline_emissions_path} not found, run the baseline first"
        )

    if args.typical_days:
        m_baseline = ModelApi(
            test=TEST, climate_year=climate_year, scenario=BASELINE_SCENARIO[0]
        )
        td.build_model_baseline_days(
            m_api,
            td.baseline_technologies(m_baseline.input_data_path),
            args.typical_days,
            args.td_method,
            args.extreme_periods,
        )
        td.check_baseline_sequence(m_api, baseline_root)
    else:
        m_api.build_model()
    m_api.define_save_paths()
    m_api.construct_model()
    m_api.solve_model(
        optimization_type="cost_at_emission_reduction", neg_target_Mt=neg_target_mt
    )


def add_arguments(parser):
    parser.add_argument("--task_id", type=int, default=None, help="default: all")
    parser.add_argument(
        "--run_on", type=str, default="local", choices=["local", "euler"]
    )
    td.add_arguments(parser)  # must be the same as for the baseline run
    add_run_arguments(parser, baseline=True)


def main(args):
    baseline_root = find_baseline_run(
        SAVE_PATHS[args.run_on],
        args.baseline_run,
        args.typical_days,
        args.td_method,
        args.extreme_periods,
    )
    run_root = job_run(
        SAVE_PATHS[args.run_on],
        run_settings(
            args,
            scenarios=DAC_SCENARIOS,
            climate_years=CLIMATE_YEARS,
            negative_emissions_mt=NEGATIVE_EMMISSIONS_MT,
            baseline_run=baseline_root.name,
        ),
        args.run,
    )
    task_ids = range(len(TASKS)) if args.task_id is None else [args.task_id]
    for task_id in task_ids:
        run_task(task_id, run_root, baseline_root, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    add_arguments(parser)
    main(parser.parse_args())
