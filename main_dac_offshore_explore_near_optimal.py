"""
Near-optimal exploration of the DAC scenario with pyoNearOpt
(adopt_net0.wrappers.NearOptimalExplorer, set up in dac_offshore.near_optimal).

Three explorations (--cap):

- fixed (default): around the cost-optimal system without DAC. The optimum is the
  baseline design (all components that are not in the No_DAC input data fixed to size 0,
  same LP as the baseline run). The region is: positive emissions <= baseline emissions,
  npv <= (1 + epsilon) npv*; negative emissions are explored.
- rising: over the capture targets Q_min..Q_max, for re-pricing the region afterwards
  (dac_offshore.near_optimal.repricing; spec offshore_markup_from_near_optimal_space.md,
  section 13). Cost cap var_npv <= C_ref + (1 + epsilon) L(Q), rising with the target;
  6 axes (NPV, negative emissions, onshore and offshore DAC capacity, CO2 pipeline cost,
  curtailment); rule 1 checks at Q_min, Q_mid and Q_max.
- target: at one capture target q (--q_mt): Q >= q and var_npv <= C_ref + (1 + epsilon)
  dC*(q); 5 axes (without negative emissions). epsilon from --epsilon or --epsilon_rule.
  --queue adds re-pricing questions as support directions before the exploration.

The reference costs (C_ref, and per target C*, C_on, C_offonly, S_off,max, C_offmax) are
solved in the same model, or read from --references_json.

Two methods (--method):

- oracle: nearest-point solves, certified max. distance between the inner and the outer
  approximation (--validate_cuts checks the cuts from the duals)
- batch: batches of support-function solves, with --cap target in --workers parallel
  processes (each with its own model); stops on the largest gap of sampled directions

Each exploration is a new run Run_<n> in the results folder, documented in runs.csv
there (dac_offshore.runs). The baseline is the run --baseline_run of
main_dac_offshore_run_baseline_emissions.py (default: the latest one with the same
typical days). Results are saved in Run_<n>/<climate year>/DAC/<exploration folder>:

- points.csv: exploration variables of all solves (unscaled, first row: optimum)
- approximation.npz: inner (X) and outer (A z <= b) approximation (scaled), in the
  polytope format of the ZEN-garden MGA plugin
- exploration_info.json: names, scaling, cost cap, references, checks and diagnostics

Example, one target with batch ORACLE on 4 workers:

    python main_dac_offshore_explore_near_optimal.py --cap target --q_mt 2 --method batch
        --workers 4 --queue default --solver_options '{"Crossover": -1}'
        --typical_days 20 --extreme_periods --climate_year 1995
"""

import argparse
import logging
from pathlib import Path

from dac_offshore import runs
from dac_offshore import typical_days as td
from dac_offshore.global_vars import CLIMATE_YEARS, SAVE_PATHS, TEST, THREADS
from dac_offshore.model_api import ModelApi
from dac_offshore.near_optimal import exploration, methods
from dac_offshore.near_optimal.caps import EPSILON_FACTOR
from dac_offshore.near_optimal.model_setup import SCENARIO, build_model
from dac_offshore.near_optimal.variables import (
    EXPLORATION_VARIABLES,
    EXPLORATION_VARIABLES_RISING,
    EXPLORATION_VARIABLES_TARGET,
)

METHOD = "oracle"
TOLERANCE = 0.05  # fraction of the near-optimal range of each variable
MAX_ITERATIONS = 50
WORKER_BUILDER = "dac_offshore.near_optimal.model_setup:build_worker_model"


def run_settings(args, exploration_variables=EXPLORATION_VARIABLES, **settings):
    """
    Settings of the run in runs.csv
    """
    return runs.run_settings(
        args,
        scenario=SCENARIO,
        exploration_variables=list(exploration_variables),
        **settings,
    )


def check_arguments(args):
    if args.cap == "rising" and (args.q_min_mt is None or args.q_max_mt is None):
        raise ValueError("--cap rising needs --q_min_mt and --q_max_mt")
    if args.cap == "target" and args.q_mt is None:
        raise ValueError("--cap target needs --q_mt")
    if args.cap == "fixed" and args.method == "batch":
        raise ValueError("--method batch needs --cap rising or target")
    if args.cap == "fixed" and args.epsilon is None:
        args.epsilon = exploration.EPSILON_FIXED  # documented in runs.csv


def main(args):
    check_arguments(args)

    # Baseline run with the same typical days (main_dac_offshore_run_baseline_emissions.py)
    baseline_root = runs.find_baseline_run(
        SAVE_PATHS[args.run_on],
        args.baseline_run,
        args.typical_days,
        args.td_method,
        args.extreme_periods,
    )
    exploration_variables = {
        "fixed": EXPLORATION_VARIABLES,
        "rising": EXPLORATION_VARIABLES_RISING,
        "target": EXPLORATION_VARIABLES_TARGET,
    }[args.cap]
    run_root = runs.job_run(
        SAVE_PATHS[args.run_on],
        run_settings(args, exploration_variables, baseline_run=baseline_root.name),
        args.run,
    )

    # DAC model on the typical days of the baseline
    m_api = ModelApi(
        test=TEST,
        run_root=run_root,
        climate_year=args.climate_year,
        scenario=SCENARIO,
        baseline_root=baseline_root,
    )
    build_model(m_api, args.typical_days, args.td_method, args.extreme_periods)
    td.check_baseline_sequence(m_api, baseline_root)

    if args.cap == "fixed":
        exploration.run_exploration_fixed(m_api, args, baseline_root)
    elif args.cap == "rising":
        exploration.run_exploration_rising(m_api, args, baseline_root)
    else:
        worker_kwargs = {
            "run_root": str(Path(run_root) / "workers"),
            "climate_year": args.climate_year,
            "baseline_root": str(baseline_root),
            "typical_days": args.typical_days,
            "td_method": args.td_method,
            "extreme_periods": args.extreme_periods,
            "threads": args.worker_threads,
        }
        exploration.run_exploration_target(
            m_api,
            args,
            baseline_root,
            worker_builder=WORKER_BUILDER,
            worker_kwargs=worker_kwargs,
        )


def add_arguments(parser, typical_days=1, extreme_periods=True):
    # General
    parser.add_argument(
        "--run_on", type=str, default="local", choices=["local", "euler"]
    )
    parser.add_argument("--climate_year", type=int, default=CLIMATE_YEARS[0])
    parser.add_argument(
        "--threads", type=int, default=THREADS, help="default: THREADS in global_vars"
    )

    # Near-optimal region
    parser.add_argument(
        "--cap",
        type=str,
        default="fixed",
        choices=["fixed", "rising", "target"],
        help="fixed: npv <= (1 + epsilon) npv* around the No_DAC design; rising: rising "
        "cost cap over Q_min..Q_max; target: one capture target --q_mt, flat cost cap",
    )
    parser.add_argument(
        "--epsilon",
        type=float,
        default=None,
        help=f"fixed: relative to npv* (default {exploration.EPSILON_FIXED}); rising, "
        f"target: relative to the DAC-related cost increase dC* (default: "
        f"{EPSILON_FACTOR} x the relative gap of the extreme designs)",
    )
    parser.add_argument(
        "--q_min_mt", type=float, default=None, help="rising: lowest target, Mt/yr"
    )
    parser.add_argument(
        "--q_max_mt", type=float, default=None, help="rising: highest target, Mt/yr"
    )
    parser.add_argument(
        "--q_mid_mt",
        type=float,
        default=None,
        help="rising: target in between for the references and checks (default: middle)",
    )
    parser.add_argument(
        "--q_mt", type=float, default=None, help="target: target, Mt/yr"
    )
    parser.add_argument(
        "--epsilon_rule",
        type=str,
        default="on",
        choices=["on", "on_offmax"],
        help="target: epsilon from the all-onshore design only, or also from d_offmax",
    )
    parser.add_argument(
        "--epsilon_min",
        type=float,
        default=0.0,
        help="target: lower bound of epsilon from --epsilon_rule (not of --epsilon)",
    )
    parser.add_argument(
        "--references_json",
        type=str,
        default=None,
        help="rising, target: reference costs instead of solving them (format of "
        "'references' in exploration_info.json)",
    )
    parser.add_argument(
        "--rule1_checks",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="rising, target: feasible and region extremes per target",
    )

    # Method
    parser.add_argument(
        "--method", type=str, default=METHOD, choices=["oracle", "batch"]
    )
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    parser.add_argument("--max_iterations", type=int, default=MAX_ITERATIONS)
    parser.add_argument(
        "--solver_options",
        type=str,
        default=None,
        help='gurobi options of the explorer as JSON, e.g. {"Crossover": -1}',
    )
    parser.add_argument(
        "--validate_cuts",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="oracle: check every cut with a support-function solve",
    )
    parser.add_argument(
        "--queue",
        type=str,
        default=None,
        help='target: re-pricing questions as support directions, JSON list of {"xi", '
        '"pi", "kappa"}, or "default"',
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=methods.BATCH_SIZE,
        help="target, batch: worker processes for the support solves (1: this process)",
    )
    parser.add_argument(
        "--worker_threads", type=int, default=2, help="gurobi threads per worker"
    )
    parser.add_argument(
        "--batch_size",
        type=int,
        default=methods.BATCH_SIZE,
        help="batch: directions per iteration",
    )

    td.add_arguments(parser, typical_days, extreme_periods)  # as for the baseline run


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    parser = argparse.ArgumentParser()
    add_arguments(parser)
    runs.add_run_arguments(parser, baseline=True)
    main(parser.parse_args())
