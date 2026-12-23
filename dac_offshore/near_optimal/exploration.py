"""
The three near-optimal explorations of the DAC model (main_dac_offshore_explore_near_optimal):

- run_exploration_fixed (--cap fixed): around the No_DAC baseline design,
  var_npv <= (1 + epsilon) npv*, negative emissions explored
- run_exploration_rising (--cap rising): over the capture targets Q_min..Q_max with the
  rising cost cap, for re-pricing (spec section 13)
- run_exploration_target (--cap target): at one capture target with a flat cost cap, the
  support solves of batch ORACLE optionally in worker processes

Each takes the ModelApi with the data read (model_setup.build_model) and the parsed
command line arguments, and saves points.csv, approximation.npz and
exploration_info.json in <run folder>/<climate year>/DAC/<exploration folder>.
"""

import json
import logging
import time
from pathlib import Path

import pyomo.environ as pyo

from adopt_net0.wrappers import NearOptimalExplorer
from dac_offshore.global_vars import CO2_PRICE

from . import caps, costs, methods
from . import model_setup as setup
from .checks import rule1_checks
from .variables import (
    COST_VARIABLE,
    EXPLORATION_VARIABLES,
    EXPLORATION_VARIABLES_RISING,
    EXPLORATION_VARIABLES_TARGET,
    UNITS,
    cost_axes_of,
    units_of,
)
from .workers import SupportPool

log = logging.getLogger(__name__)

EPSILON_FIXED = 0.20  # --cap fixed: default allowed relative cost increase


# ---------------------------------------------------------- around baseline
def run_exploration_fixed(
    m_api, args, baseline_root, exploration_variables=EXPLORATION_VARIABLES
):
    """
    Optimum of the baseline design and near-optimal exploration of the DAC model around
    it: positive emissions <= baseline emissions, var_npv <= (1 + epsilon) npv*

    :param baseline_root: folder of the baseline run (Summary.xlsx for the cost check)
    """
    if args.epsilon is None:
        args.epsilon = EPSILON_FIXED
    hub = _construct(m_api, args)
    model = costs.model_of(hub)
    setup.set_pos_emission_limit(
        model, setup.pos_emission_limit(m_api, args.climate_year)
    )

    case_name = (
        f"{setup.SCENARIO}_baseline_design_cy{args.climate_year}_co2_tax{CO2_PRICE}"
    )
    npv, _ = setup.solve_baseline_design(hub, args.climate_year, case_name)
    hub.model.pop("scaled", None)  # not needed anymore, frees memory
    setup.check_baseline_cost(npv, baseline_root, args.climate_year)

    save_path = _save_path(hub, f"near_optimal_eps{args.epsilon}_{args.method}")
    setup.report(f"Near-optimal exploration, results in {save_path}")
    explorer = NearOptimalExplorer(
        hub,
        exploration_variables,
        epsilon=args.epsilon,
        save_path=save_path,
        tee=True,
        cost_variable=COST_VARIABLE if COST_VARIABLE in exploration_variables else None,
        units=UNITS,
    )
    explorer.compute_bounds()
    poly_approx = explorer.initial_approximation(
        solver=methods.approximation_solver(args.threads)
    )
    _explore_and_save(
        explorer, poly_approx, args, save_path, explorer.batch_support_function
    )
    return explorer, save_path


# ------------------------------------------------------ range of targets
def run_exploration_rising(
    m_api, args, baseline_root, exploration_variables=EXPLORATION_VARIABLES_RISING
):
    """
    Exploration over the capture targets Q_min..Q_max with the rising cost cap, started
    at the optimum at Q_min
    """
    hub = _construct(m_api, args)
    model = costs.model_of(hub)
    climate_year = args.climate_year
    pos_limit = setup.pos_emission_limit(m_api, climate_year)
    q_min, q_max = args.q_min_mt * 1e6, args.q_max_mt * 1e6
    q_mid = args.q_mid_mt * 1e6 if args.q_mid_mt is not None else (q_min + q_max) / 2
    targets = [q_min, q_mid, q_max]

    # Cost cap
    references_info = setup.reference_info(
        hub, pos_limit, targets, climate_year, baseline_root, args.references_json
    )
    c_ref = references_info["C_ref"]
    references = references_info["references"]
    epsilon, ratios = caps.choose_epsilon(c_ref, references)
    if args.epsilon is not None:
        epsilon = args.epsilon
    by_q = {round(reference["Q"]): reference for reference in references}
    cap = caps.RisingCostCap(
        c_ref,
        by_q[round(q_min)]["C_star"],
        by_q[round(q_max)]["C_star"],
        q_min,
        q_max,
        epsilon,
    )
    windows = [cap.window(ref["Q"], ref["C_star"]) for ref in references]
    setup.report(
        f"epsilon = {epsilon} (proposed {caps.EPSILON_FACTOR} x max of {ratios}), "
        f"windows at the targets: {windows}"
    )

    # Start point: optimum at Q_min, then Q_min <= Q <= Q_max instead of the target
    setup.solve_at_target(
        hub, pos_limit, q_min, f"{setup.SCENARIO}_start_Qmin_cy{climate_year}"
    )
    model.del_component(model.const_neg_emission_limit)
    model.const_q_min = pyo.Constraint(expr=model.var_emissions_neg >= q_min)
    model.const_q_max = pyo.Constraint(expr=model.var_emissions_neg <= q_max)
    hub.model.pop("scaled", None)

    save_path = _save_path(
        hub,
        f"near_optimal_rising_eps{round(epsilon, 4)}_{args.method}_tol{args.tolerance}",
    )
    a_on, a_off = costs.dac_cost_coefficients(hub)
    info = {
        "cap": cap.to_dict(),
        "references": references_info,
        "epsilon_ratios": ratios,
        "epsilon_proposed": caps.EPSILON_FACTOR
        * max(v for r in ratios for k, v in r.items() if k != "Q"),
        "a_on": a_on,
        "a_off": a_off,
        "cost_axes": cost_axes_of(exploration_variables),
        "units": units_of(exploration_variables),
        "targets": targets,
        "tolerance": args.tolerance,
        "method": args.method,
        "solver_options": args.solver_options,
    }
    explorer = NearOptimalExplorer(
        hub,
        exploration_variables,
        epsilon=epsilon,
        save_path=save_path,
        cost_variable=COST_VARIABLE,
        units=UNITS,
        cost_limit=cap,
        info=info,
        solver_options=_solver_options(args),
        validate_cuts=args.validate_cuts,
    )
    explorer.compute_bounds()
    if args.rule1_checks:
        explorer.info["rule1"] = rule1_checks(explorer, hub, targets)
    poly_approx = explorer.initial_approximation(
        solver=methods.approximation_solver(args.threads)
    )
    _explore_and_save(
        explorer, poly_approx, args, save_path, explorer.batch_support_function
    )
    return explorer, save_path


# -------------------------------------------------------------- one target
def run_exploration_target(
    m_api,
    args,
    baseline_root,
    worker_builder=None,
    worker_kwargs=None,
    exploration_variables=EXPLORATION_VARIABLES_TARGET,
):
    """
    Exploration at one capture target q: Q >= q, flat cost cap
    C_ref + (1 + epsilon) dC*(q), without negative emissions as an axis. With
    --method batch and --workers > 1 the support solves run in worker processes, each with
    its own model built by worker_builder ("module:function" returning a constructed
    ModelApi, called with worker_kwargs).
    """
    hub = _construct(m_api, args)
    climate_year = args.climate_year
    pos_limit = setup.pos_emission_limit(m_api, climate_year)
    q = args.q_mt * 1e6

    # Cost cap
    references_info = setup.reference_info(
        hub, pos_limit, [q], climate_year, baseline_root, args.references_json
    )
    reference = min(references_info["references"], key=lambda r: abs(r["Q"] - q))
    if abs(reference["Q"] - q) > 1e-6 * q:
        raise ValueError(f"No reference costs at q = {q} in {args.references_json}")
    c_ref = references_info["C_ref"]
    epsilon, gaps = caps.epsilon_at_target(c_ref, reference, args.epsilon_rule)
    epsilon_min = getattr(args, "epsilon_min", 0.0) or 0.0
    if args.epsilon is not None:
        epsilon = args.epsilon
    else:
        # a floor keeps a meaningful region where the extreme designs are very close to
        # the optimum (e.g. all onshore 0.03 % above it)
        epsilon = max(epsilon, epsilon_min)
    cap = caps.FlatCostCap(c_ref, reference["C_star"], q, epsilon)
    setup.report(
        f"epsilon = {epsilon} (rule {args.epsilon_rule}: gaps {gaps}, floor "
        f"{epsilon_min}), cap {cap.cap()}"
    )

    # The workers build their models while this process solves the optimum, the bounds and
    # the rule 1 checks
    workers = args.workers if args.method == "batch" else 1
    pool = None
    if workers > 1:
        pool = SupportPool(
            workers,
            worker_builder,
            worker_kwargs,
            {
                "pos_limit": pos_limit,
                "q": q,
                "cap": cap.to_dict(),
                "names": list(exploration_variables),
                "cost_optimum": reference["C_star"],
                "solver_options": _solver_options(args),
            },
        )

    try:
        start_total = time.time()
        # Region at q: positive emission limit and Q >= q. The optimum is the first solve
        # of the explorer, not a separate solve of the model hub
        setup.set_emission_constraints(costs.model_of(hub), pos_limit, q)
        hub.model.pop("scaled", None)

        save_path = _save_path(
            hub,
            f"near_optimal_target{q / 1e6:.4f}Mt_eps{round(epsilon, 4)}_"
            f"{args.method}_tol{args.tolerance}",
        )
        a_on, a_off = costs.dac_cost_coefficients(hub)
        info = {
            "cap": cap.to_dict(),
            "references": references_info,
            "epsilon_rule": args.epsilon_rule,
            "epsilon_min": epsilon_min,
            "epsilon_gaps": gaps,
            "a_on": a_on,
            "a_off": a_off,
            "cost_axes": cost_axes_of(exploration_variables),
            "units": units_of(exploration_variables),
            "targets": [q],
            "tolerance": args.tolerance,
            "method": args.method,
            "workers": workers,
            "batch_size": args.batch_size,
            "solver_options": args.solver_options,
        }
        explorer = NearOptimalExplorer(
            hub,
            exploration_variables,
            epsilon=epsilon,
            save_path=save_path,
            cost_variable=COST_VARIABLE,
            units=UNITS,
            cost_limit=cap,
            info=info,
            solver_options=_solver_options(args),
            validate_cuts=args.method == "oracle" and args.validate_cuts,
            cost_optimum=reference["C_star"],
        )

        start = time.time()
        optimum, y_optimum = explorer.optimize(
            explorer.model.var_npv, pyo.minimize, kind="optimum", record=False
        )
        explorer.set_optimum(optimum, y_optimum)
        # Known bounds: the cost lies between the optimum and the cap, the other axes
        # (capacities, pipeline cost, curtailment) are nonnegative; only their maxima are
        # solved
        lower = {name: 0.0 for name in exploration_variables if name != COST_VARIABLE}
        lower[COST_VARIABLE] = optimum
        explorer.compute_bounds(lower=lower, upper={COST_VARIABLE: cap.cap()})
        if args.rule1_checks:
            explorer.info["rule1"] = rule1_checks(explorer, hub, [q], fix_target=False)
        explorer.info["setup_time_s"] = time.time() - start
        poly_approx = explorer.initial_approximation(
            solver=methods.approximation_solver(args.threads)
        )
        explorer.approximation = poly_approx  # floor of the support values

        batch_support_function = explorer.batch_support_function
        if pool is not None:
            pool.attach(explorer)
            batch_support_function = pool.batch_support_function

        queue = methods.parse_queue(args.queue)

        def queue_questions():
            start = time.time()
            directions = [
                methods.question_direction(explorer, a_on, a_off, **question)
                for question in queue
            ]
            methods.queue_questions(
                poly_approx, batch_support_function, directions, args.batch_size
            )
            explorer.info.update(queue=queue, queue_time_s=time.time() - start)

        _explore_and_save(
            explorer,
            poly_approx,
            args,
            save_path,
            batch_support_function,
            before=queue_questions if queue else None,
        )
        explorer.info["total_time_s"] = time.time() - start_total
        if pool is not None:
            explorer.info["batch_wall_times_s"] = pool.batch_times
            explorer.info["support_solve_times_s"] = pool.solve_times
        explorer.save(
            approximation=poly_approx,
            tolerance=args.tolerance,
            max_min_distance=explorer.info["final_gap"],
        )
    finally:
        if pool is not None:
            pool.close()
    return explorer, save_path


# ----------------------------------------------------------------- helpers
def _construct(m_api, args):
    """
    Constructs the model of m_api (data read) and returns the model hub
    """
    m_api.define_save_paths()
    m_api.threads = args.threads  # the explorer reads it from the config as well
    m_api.construct_model()
    return m_api.model


def _save_path(hub, folder):
    return Path(hub.data.model_config["reporting"]["save_path"]["value"]) / folder


def _solver_options(args):
    """
    Gurobi options of the explorer (--solver_options, JSON)
    """
    return json.loads(args.solver_options) if args.solver_options else None


def _explore_and_save(
    explorer, poly_approx, args, save_path, batch_support_function, before=None
):
    """
    Runs the method of args (oracle or batch) and saves the exploration, also if it
    fails. before() runs first (e.g. the question queue) and counts to the exploration
    time.
    """
    final_gap = None
    start = time.time()
    try:
        if before is not None:
            before()
        if args.method == "oracle":
            final_gap = methods.explore_oracle(
                explorer,
                poly_approx,
                args.tolerance,
                args.max_iterations,
                args.threads,
                save_path,
            )
        else:
            final_gap = methods.explore_batch(
                explorer,
                poly_approx,
                batch_support_function,
                args.tolerance,
                args.max_iterations,
                save_path,
                batch_size=getattr(args, "batch_size", methods.BATCH_SIZE),
            )
    finally:
        explorer.info.update(
            exploration_time_s=time.time() - start,
            n_solves=len(explorer.records),
            final_gap=final_gap,
        )
        explorer.save(
            approximation=poly_approx,
            tolerance=args.tolerance,
            max_min_distance=final_gap,
        )
