"""
Verification of the re-pricing of the near-optimal space
(offshore_markup_from_near_optimal_space.md, task CLAUDE_CODE_TASK_near_optimal_repricing.md)
on the small model of dac_offshore.near_optimal.small_model (5 nodes, 1 typical day,
first climate year).

Steps (each a subcommand, all in one run folder <results>/near_optimal_repricing/Run_<n>):

- baseline:       No_DAC baseline on the typical day (baseline emissions, C_ref check)
- survey:         Q_tech (max. negative emissions) and C*(Q), C_on(Q), C_offonly(Q),
                  designs at a range of targets (to choose Q_min, Q_max)
- explore:        exploration with the rising cost cap (as
                  main_dac_offshore_explore_near_optimal --cap rising), with ORACLE
- explore_target: exploration at one capture target (--cap target), with ORACLE or
                  batch ORACLE (--method), the support solves in --workers processes
- truth:          ground truth: the small model re-optimised at fixed targets with changed
                  cost data (offshore DAC x xi, CO2 pipelines x pi, all DAC x kappa), several
                  cases in parallel processes
- region_check:   rule 2 for a direction of change, feasible set vs. region
- bisect:         ground-truth bisection on xi (xi_first or xi_sat)

Example: python main_dac_offshore_repricing_experiments.py explore_target --run Run_1
    --q_mt 0.4653 --references_json <Run_1>/references.json --method batch --workers 4
"""

import argparse
import json
import logging
import time
from pathlib import Path

from dac_offshore import runs
from dac_offshore import typical_days as td
from dac_offshore.global_vars import SAVE_PATHS
from dac_offshore.near_optimal import exploration
from dac_offshore.near_optimal import small_model as small
from dac_offshore.near_optimal.costs import save_json
from dac_offshore.near_optimal.model_setup import build_model

RESULTS = "near_optimal_repricing"
WORKER_BUILDER = "dac_offshore.near_optimal.small_model:build_worker_model"


# --------------------------------------------------------------------- steps
def step_baseline(run_root, args):
    result = small.solve_baseline(run_root, args.threads)
    save_json(Path(run_root) / "baseline.json", result)
    print(result)


def step_survey(run_root, args):
    result = small.survey(run_root, args.threads, args.fractions)
    save_json(Path(run_root) / "survey.json", result)


def step_explore(run_root, args):
    """
    Exploration with the rising cost cap and ORACLE
    """
    explore_args = argparse.Namespace(
        climate_year=small.CLIMATE_YEAR,
        threads=args.threads,
        q_min_mt=args.q_min_mt,
        q_max_mt=args.q_max_mt,
        q_mid_mt=args.q_mid_mt,
        epsilon=args.epsilon,
        references_json=args.references_json,
        rule1_checks=True,
        method="oracle",
        solver_options=args.solver_options,
        tolerance=args.tolerance,
        max_iterations=args.max_iterations,
        validate_cuts=True,
    )
    m_api = _dac_model(run_root, args)
    start = time.time()
    _, save_path = exploration.run_exploration_rising(
        m_api, explore_args, Path(run_root)
    )
    _finish_exploration(run_root, args, save_path, start)


def step_explore_target(run_root, args):
    """
    Exploration at one capture target, with ORACLE or batch ORACLE
    """
    explore_args = argparse.Namespace(
        climate_year=small.CLIMATE_YEAR,
        threads=args.threads,
        q_mt=args.q_mt,
        epsilon=args.epsilon,
        epsilon_rule=args.epsilon_rule,
        references_json=args.references_json,
        rule1_checks=True,
        method=args.method,
        solver_options=args.solver_options,
        tolerance=args.tolerance,
        max_iterations=args.max_iterations,
        validate_cuts=True,
        queue=args.queue,
        workers=args.workers,
        batch_size=args.batch_size,
    )
    m_api = _dac_model(run_root, args)
    worker_kwargs = {
        "run_root": str(Path(run_root) / (args.subfolder or "") / "workers"),
        "threads": args.worker_threads,
        "baseline_root": str(run_root),
    }
    start = time.time()
    _, save_path = exploration.run_exploration_target(
        m_api,
        explore_args,
        Path(run_root),
        worker_builder=WORKER_BUILDER,
        worker_kwargs=worker_kwargs,
    )
    _finish_exploration(run_root, args, save_path, start)


def step_truth(run_root, args):
    cases = json.loads(Path(args.cases).read_text())
    out_path = Path(run_root) / f"{args.out}.json"
    small.run_truth_cases(run_root, cases, args.workers, args.threads, out_path)


def step_region_check(run_root, args):
    result = small.region_check(
        run_root, args.exploration, args.q, json.loads(args.weights), args.threads
    )
    print(result)
    small.append_json(Path(run_root) / f"{args.out}.json", [result])


def step_bisect(run_root, args):
    result = small.bisect_xi(
        run_root,
        args.q,
        args.lo,
        args.hi,
        args.iterations,
        args.threads,
        saturation=args.saturation,
    )
    small.append_json(Path(run_root) / f"{args.out}.json", [result])
    print(result)


STEPS = {
    "baseline": step_baseline,
    "survey": step_survey,
    "explore": step_explore,
    "explore_target": step_explore_target,
    "truth": step_truth,
    "region_check": step_region_check,
    "bisect": step_bisect,
}


def _dac_model(run_root, args):
    """
    DAC model of the small model (data read, on the typical day of the baseline)
    """
    m_api = small.m_api_small(run_root, "DAC")
    build_model(m_api, small.TYPICAL_DAYS, small.TD_METHOD, small.EXTREME_PERIODS)
    td.check_baseline_sequence(m_api, Path(run_root))
    if args.subfolder:
        # several explorations in the same run: own folder for the results of the solves
        m_api.run_root = Path(run_root) / args.subfolder
    return m_api


def _finish_exploration(run_root, args, save_path, start):
    print(f"Exploration in {time.time() - start:.0f} s, results in {save_path}")
    (Path(run_root) / f"exploration_{args.label}.txt").write_text(str(save_path))


# ----------------------------------------------------------------- arguments
def add_arguments(parser):
    parser.add_argument("step", choices=list(STEPS))
    parser.add_argument(
        "--run",
        type=str,
        default=None,
        help="existing run (e.g. Run_1), default: new run",
    )
    parser.add_argument("--threads", type=int, default=4)

    # survey
    parser.add_argument(
        "--fractions",
        type=float,
        nargs="*",
        default=[0.03, 0.05, 0.08, 0.1, 0.13, 0.16, 0.2, 0.3, 0.45, 0.6],
        help="survey: targets as fractions of Q_tech",
    )

    # explore, explore_target
    parser.add_argument("--q_min_mt", type=float, help="explore: lowest target, Mt/yr")
    parser.add_argument("--q_max_mt", type=float, help="explore: highest target, Mt/yr")
    parser.add_argument("--q_mid_mt", type=float, default=None)
    parser.add_argument("--q_mt", type=float, help="explore_target: target, Mt/yr")
    parser.add_argument("--epsilon", type=float, default=None)
    parser.add_argument(
        "--epsilon_rule", type=str, default="on", choices=["on", "on_offmax"]
    )
    parser.add_argument("--references_json", type=str, default=None)
    parser.add_argument(
        "--method", type=str, default="batch", choices=["oracle", "batch"]
    )
    parser.add_argument("--tolerance", type=float, default=0.05)
    parser.add_argument("--max_iterations", type=int, default=400)
    parser.add_argument(
        "--solver_options",
        type=str,
        default='{"Crossover": -1}',
        help="gurobi options of the explorer (JSON)",
    )
    parser.add_argument(
        "--queue",
        type=str,
        default="default",
        help='explore_target: JSON list of {"xi", "pi", "kappa"}, "default" or "" (none)',
    )
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument("--worker_threads", type=int, default=2)
    parser.add_argument("--subfolder", type=str, default=None)
    parser.add_argument("--label", type=str, default="main")

    # truth, region_check, bisect
    parser.add_argument(
        "--cases",
        type=str,
        help="truth: JSON file with a list of cases (q, xi, pi, kappa, fix)",
    )
    parser.add_argument(
        "--workers", type=int, default=4, help="truth, explore_target: processes"
    )
    parser.add_argument(
        "--out", type=str, default="truth", help="name of the JSON output"
    )
    parser.add_argument("--q", type=float, help="region_check, bisect: target, t/yr")
    parser.add_argument(
        "--weights",
        type=str,
        help='region_check: JSON, e.g. {"K_mark": 0.3, "K_pipe": 0.5}',
    )
    parser.add_argument(
        "--exploration", type=str, help="region_check: exploration folder"
    )
    parser.add_argument("--lo", type=float, help="bisect: lower end of the xi interval")
    parser.add_argument("--hi", type=float, help="bisect: upper end of the xi interval")
    parser.add_argument("--iterations", type=int, default=7, help="bisect: iterations")
    parser.add_argument(
        "--saturation", type=float, default=None, help="bisect: S_off,max for xi_sat"
    )


def main(args):
    save_path = SAVE_PATHS["local"] / RESULTS
    if args.run is None:
        run_root = runs.new_run(
            save_path,
            {
                "step": args.step,
                "nodes": small.SMALL_NODES,
                "typical_days": small.TYPICAL_DAYS,
                "extreme_periods": small.EXTREME_PERIODS,
            },
        )
    else:
        run_root = save_path / args.run
    STEPS[args.step](run_root, args)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    parser = argparse.ArgumentParser()
    add_arguments(parser)
    main(parser.parse_args())
