"""
Exploration methods of pyoNearOpt on a NearOptimalExplorer:

- ORACLE (oracle): nearest-point solves, certified max. distance between the inner and
  the outer approximation
- batch ORACLE (batch_oracle): batches of support-function solves (in parallel with
  dac_offshore.near_optimal.workers), stopping on the largest gap of sampled directions

and the re-pricing questions as support directions (queued before the exploration).
"""

import json

import numpy as np
import pyomo.environ as pyo

from .variables import COST_AXES

# Re-pricing questions solved as support directions before the exploration
QUEUE = [
    {"xi": 0.5},
    {"xi": 0.8},
    {"xi": 1.2},
    {"xi": 1.5},
    {"xi": 2.0},
    {"pi": 0.5},
    {"pi": 1.5},
    {"kappa": 0.5},
    {"kappa": 0.8},
]
BATCH_SIZE = 4  # directions per batch iteration (= worker processes)


def approximation_solver(threads):
    """
    Solver of the max-min problem of ORACLE and of the support functions of the
    approximations
    """
    solver = pyo.SolverFactory("gurobi")
    if threads is not None:
        solver.options["Threads"] = threads
    solver.options["TimeLimit"] = 600
    solver.options["MIPGap"] = 0.05
    return solver


def explore_oracle(
    explorer, poly_approx, tolerance, max_iterations, threads, save_path
):
    """
    ORACLE with the nearest-point solves of the explorer (history in
    oracle_history.pkl, stop reason in the explorer info)

    :return: final max. distance between inner and outer approximation (certified)
    """
    from pyoNearOpt import oracle

    explorer.approximation = poly_approx  # inner points check the nearest-point solves
    algorithm = oracle(
        poly_approx=poly_approx,
        find_nearest_point=explorer.find_nearest_point,
        max_iterations=max_iterations,
        tol=tolerance,
        distance_solver=approximation_solver(threads),
        print_lv=1,
    )
    history = algorithm.refine_approximations()
    history.to_pickle(save_path / "oracle_history.pkl")
    explorer.info.update(
        stop_reason=algorithm.stop_reason, converged=bool(algorithm.converged)
    )
    return float(history["max_min_distance"].dropna().iloc[-1])


def explore_batch(
    explorer,
    poly_approx,
    batch_support_function,
    tolerance,
    max_iterations,
    save_path,
    batch_size=BATCH_SIZE,
    n_jobs=4,
):
    """
    batch_oracle: per iteration batch_size support directions (the largest sampled gap
    and a diverse fill), stopping when the largest gap of the sampled directions is below
    the tolerance (convergence_mode 'gap'). The bounds of the explorer are the bounding
    box, so it is not explored again. History in batch_history.json.

    :param batch_support_function: explorer.batch_support_function (one solve after
        another) or SupportPool.batch_support_function (parallel)
    :param int n_jobs: processes for the gap sampling of pyoNearOpt
    :return: largest gap of the sampled directions at the end (not a certificate)
    """
    from pyoNearOpt import batch_oracle

    algorithm = batch_oracle(
        batch_support_function=batch_support_function,
        poly_approx=poly_approx,
        strategy_mode="sampling",
        batch_size=batch_size,
        tolerance_explore=tolerance,
        convergence_mode="gap",
        use_bounding_box=False,
        n_jobs=n_jobs,
        seed_rng=0,
        history=True,
        print_lv=1,
    )
    _, iterations = algorithm.explore(max_iterations)

    gaps = [float(gap) for gap in algorithm.gap_history if np.isfinite(gap)]
    history = {
        "gap_history": gaps,
        "max_gap_history": [float(gap) for gap in algorithm.max_gap_history],
        "mean_gap_history": [float(gap) for gap in algorithm.mean_gap_history],
        "iterations": len(iterations),
        "batch_sizes": [int(row.get("batch_size_applied", 0)) for row in iterations],
        "sources": [list(row.get("batch_sources", [])) for row in iterations],
    }
    (save_path / "batch_history.json").write_text(json.dumps(history, indent=2))
    explorer.info.update(
        stop_reason=algorithm.stop_reason,
        converged=bool(algorithm.converged),
        iterations=len(iterations),
    )
    return gaps[-1] if gaps else None


# ----------------------------------------------------------- question queue
def question_direction(explorer, a_on, a_off, xi=1.0, pi=1.0, kappa=1.0):
    """
    Support direction (scaled space) whose maximiser is the re-priced optimum over the
    region: max d @ z with d = -(w * width), w the re-priced cost on the unscaled axes
    (dac_offshore.near_optimal.repricing.Exploration.weights)

    :param explorer: NearOptimalExplorer (names, scaling)
    :param a_on: cost of onshore DAC per unit capacity
    :param a_off: cost of offshore DAC per unit capacity
    :return: unit direction, shape (n,)
    """
    index = {
        axis: explorer.names.index(name)
        for axis, name in COST_AXES.items()
        if name in explorer.names
    }
    w = np.zeros(explorer.n_explore)
    w[index["cost"]] = 1.0
    w[index["S_on"]] += (kappa - 1) * a_on
    w[index["S_off"]] += (xi * kappa - 1) * a_off
    w[index["K_pipe"]] += pi - 1
    direction = -w * explorer.width
    return direction / np.linalg.norm(direction)


def queue_questions(poly_approx, batch_support_function, directions, batch_size):
    """
    Support solves in the question directions (in batches), added to the approximation
    as points and cuts
    """
    for start in range(0, len(directions), batch_size):
        batch = np.array(directions[start : start + batch_size])
        points, values = batch_support_function(batch)
        for direction, point, value in zip(batch, points, values):
            poly_approx.add_point(np.asarray(point, dtype=float))
            poly_approx.add_cut(np.asarray(direction, dtype=float), float(value))


def parse_queue(queue):
    """
    --queue: "default" (QUEUE), a JSON list of {"xi", "pi", "kappa"}, or empty (none)
    """
    if queue == "default":
        return QUEUE
    return json.loads(queue) if queue else []
