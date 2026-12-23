"""
Helpers of :class:`~adopt_net0.wrappers.near_optimal.NearOptimalExplorer`.

- checks and small numerical helpers (no explorer needed),
- the numerical safeguards of the ORACLE callback (functions of the explorer, used by
  :meth:`~adopt_net0.wrappers.near_optimal.NearOptimalExplorer.find_nearest_point` with
  ``validate_cuts``),
- the export of an approximation in the polytope format of the ZEN-garden MGA plugin.

The safeguards exist because the duals and nearest points of large unscaled AdOpT models
are not always accurate. They count their corrections in ``explorer.diagnostics``.
"""

import logging
from contextlib import contextmanager

import numpy as np
import pyomo.environ as pyo
from pyomo.gdp import Disjunct
from scipy.optimize import linprog

log = logging.getLogger(__name__)

# Re-solves of a nearest-point problem whose distance is provably wrong
NEAREST_POINT_RETRY_OPTIONS = [{"NumericFocus": 3}, {"NumericFocus": 3, "Method": 1}]
# Distances (scaled) below this count as zero: the trial point is in the region
ZERO_DISTANCE = 1e-6
# Two points closer than this (scaled, each coordinate) are the same for pyoNearOpt
SAME_POINT_TOL = 1e-2


# ------------------------------------------------------------------ helpers
def report(message, level=logging.INFO):
    """
    Prints a message and writes it to the log
    """
    print(message)
    log.log(level, message)


def is_above(value, reference):
    """
    True if value is above reference by more than the (relative) numerical tolerance
    """
    return value > reference + 1e-9 * max(1.0, abs(reference))


def is_same_point(z1, z2):
    """
    True if two scaled points are the same for pyoNearOpt
    """
    return np.allclose(z1, z2, atol=SAME_POINT_TOL, rtol=0)


def check_lp(model):
    """
    Checks that a model is an LP (no integer variables or disjunctions): the
    near-optimal region is only convex then

    :param model: pyomo model
    """
    integer_vars = [
        var.name
        for var in model.component_data_objects(pyo.Var, active=True)
        if not var.fixed and (var.is_integer() or var.is_binary())
    ]
    disjuncts = [
        disjunct.name
        for disjunct in model.component_data_objects(Disjunct, active=True)
    ]
    if integer_vars or disjuncts:
        raise ValueError(
            "The near-optimal region is only convex for an LP, but the model has "
            f"{len(integer_vars)} integer variables (e.g. {integer_vars[:3]}) and "
            f"{len(disjuncts)} disjuncts (e.g. {disjuncts[:3]})"
        )


@contextmanager
def temporary_solver_options(solver, options):
    """
    Sets solver options for the duration of a with block

    :param solver: pyomo solver
    :param dict options: option -> value
    """
    previous = {name: solver.options.get(name) for name in options}
    for name, value in options.items():
        solver.options[name] = value
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                solver.options.pop(name, None)
            else:
                solver.options[name] = value


def floor_support_values(directions, values, known_points):
    """
    Raises support values to the largest d @ z of known region points: the true support
    value cannot be lower, a lower value only comes from solver tolerances

    :param directions: np.ndarray of shape (k, n)
    :param values: support values, shape (k,)
    :param known_points: region points (scaled), shape (m, n)
    :return: corrected values, corrections (> 0 where a value was raised)
    """
    directions = np.atleast_2d(np.asarray(directions, dtype=float))
    floor = (np.asarray(known_points, dtype=float) @ directions.T).max(axis=0)
    values = np.asarray(values, dtype=float)
    return np.maximum(values, floor), floor - values


def inner_hull_distance(X, trial_point):
    """
    l-inf distance of a trial point to the convex hull of points X (scaled):
    min s with |trial - X^T lambda| <= s, sum lambda = 1, lambda >= 0

    :param X: points, shape (k, n)
    :param trial_point: shape (n,)
    :return: distance, nearest point of the hull (None, None if there are no points)
    """
    if X is None or len(X) == 0:
        return None, None
    X = np.asarray(X, dtype=float)
    k, n = X.shape
    c = np.zeros(k + 1)
    c[-1] = 1.0
    A_ub = np.vstack(
        [np.hstack([X.T, -np.ones((n, 1))]), np.hstack([-X.T, -np.ones((n, 1))])]
    )
    b_ub = np.concatenate([trial_point, -trial_point])
    A_eq = np.hstack([np.ones((1, k)), np.zeros((1, 1))])
    result = linprog(
        c,
        A_ub=A_ub,
        b_ub=b_ub,
        A_eq=A_eq,
        b_eq=[1.0],
        bounds=[(0, None)] * (k + 1),
        method="highs",
    )
    if result.status != 0:
        return None, None
    return float(result.fun), result.x[:k] @ X


def orient_cut_normal(normal, trial_point, z, distance):
    """
    Sign of the duals of the nearest-point problem: a subgradient of the l-inf norm at
    trial - z satisfies normal @ (trial - z) = distance

    :return: normal with the right sign
    """
    if distance <= ZERO_DISTANCE:
        return normal
    separation = float(normal @ (trial_point - z))
    if np.isclose(separation, -distance, rtol=1e-3, atol=1e-6):
        normal = -normal
        separation = -separation
    if not np.isclose(separation, distance, rtol=1e-2, atol=1e-5):
        log.warning(
            f"Dual of the nearest-point problem is not a subgradient: "
            f"normal @ (trial - z) = {separation}, distance = {distance}"
        )
    return normal


# -------------------------------------------------------- ORACLE safeguards
def checked_nearest_point(explorer, trial_point):
    """
    Nearest-point solve, checked against the distance to the inner approximation

    The inner points are region points, so the distance to the region cannot be larger
    than the distance to their convex hull. A larger distance means the solve is
    numerically wrong: it is re-solved with more robust settings (keeping the best
    attempt), and as a last resort the nearest point of the inner hull is used (a convex
    combination of region points, so a region point).

    :return: y (unscaled), distance, duals, True if the nearest inner-hull point is used
    """
    y, distance, duals = explorer._solve_nearest_point("nearest")
    X = None if explorer.approximation is None else explorer.approximation.X
    inner_distance, inner_point = inner_hull_distance(X, trial_point)
    if inner_distance is None:
        return y, distance, duals, False
    tolerance = 1e-6 + 1e-4 * inner_distance
    if distance <= inner_distance + tolerance:
        return y, distance, duals, False

    reported = distance
    for options in NEAREST_POINT_RETRY_OPTIONS:
        with temporary_solver_options(explorer.solver, options):
            attempt = explorer._solve_nearest_point(f"nearest retry {options}")
        if attempt[1] < distance:
            y, distance, duals = attempt
        if distance <= inner_distance + tolerance:
            break
    on_inner_hull = distance > inner_distance + tolerance
    if on_inner_hull:
        y, distance = explorer.unscale(inner_point), inner_distance

    explorer.diagnostics["nearest_retries"].append(
        (reported, inner_distance, distance, bool(on_inner_hull))
    )
    report(
        f"Nearest-point solve gave distance {reported}, more than the distance "
        f"{inner_distance} to the inner approximation; used {distance}"
        + (" (nearest inner point)" if on_inner_hull else " (re-solve)"),
        level=logging.WARNING,
    )
    return y, distance, duals, on_inner_hull


def validated_cut(explorer, normal, rhs):
    """
    The support function in the direction of the cut is the tightest valid cut with this
    normal: a cut from inexact duals below it cuts off part of the region and is moved
    out to it

    :return: right-hand side of the valid cut
    """
    _, support = explorer.support_function(normal)
    correction = support - rhs
    explorer.diagnostics["cut_corrections"].append(float(correction))
    if is_above(support, rhs):
        report(
            f"Cut from the duals cuts off part of the region by {correction:.3e} "
            f"(scaled), moved to the supporting hyperplane",
            level=logging.WARNING,
        )
        return support
    return rhs


def separating_cut(explorer, trial_point, z, normal, rhs):
    """
    A cut that separates the trial point when the validated dual cut does not: any
    direction d with d @ trial > max over the region of d @ z gives one, here
    d = trial - z. Its support point is added to the inner approximation.

    :return: normal, right-hand side, support point
    """
    direction = trial_point - z
    z_support, support = explorer.support_function(direction)
    separation = float(direction @ trial_point - support)
    explorer.diagnostics["separation_fallbacks"].append(separation)
    if is_above(direction @ trial_point, support):
        normal, rhs = direction, support
    if explorer.approximation is not None:
        explorer.approximation.add_point(z_support)
    report(
        f"Dual cut does not separate the trial point, cut in the direction trial - z "
        f"instead (separation {separation:.3e})",
        level=logging.WARNING,
    )
    return normal, rhs, z_support


def replace_repeated_point(explorer, z, normal, last_z):
    """
    pyoNearOpt stops if the same nearest point comes back: return the support point of
    the cut instead, a region point that is new information for the inner set

    :return: z, or the support point if z repeats last_z
    """
    if last_z is None or not is_same_point(last_z, z):
        return z
    z_support, _ = explorer.support_function(normal)
    if is_same_point(last_z, z_support):
        return z
    explorer.diagnostics["repeated_points"] += 1
    return z_support


# ------------------------------------------------------------------- export
def approximation_arrays(
    explorer, approximation, tolerance=None, max_min_distance=None
):
    """
    Approximation in the polytope format of the ZEN-garden MGA plugin
    (zen_garden_plugins/mga/polytope_io.py): the cost axis is named 'net_present_cost',
    z_star / u_star are the optimum (scaled / unscaled) of the other variables,
    physical = scaled * scale + offset

    :param explorer: NearOptimalExplorer (names, scaling, optimum)
    :param approximation: pyoNearOpt approximation
    :param float tolerance: tolerance of the exploration
    :param float max_min_distance: final max. distance between inner and outer
        approximation
    :return: dict of arrays for np.savez
    """
    arrays = dict(A=approximation.A, b=approximation.b, X=approximation.X)
    names = list(explorer.names)
    if explorer.cost_variable is None:
        arrays["name_list"] = np.array(names)
        return arrays

    k = names.index(explorer.cost_variable)
    names[k] = "net_present_cost"
    others = [i for i in range(explorer.n_explore) if i != k]
    arrays["name_list"] = np.array(names)
    if explorer.lo is not None:
        arrays.update(
            z_star=explorer.scale(explorer.y_optimum)[others],
            u_star=explorer.y_optimum[others],
            scale=explorer.width,
            offset=explorer.lo,
            bounds_phys=np.column_stack([explorer.lo, explorer.hi]),
        )
    arrays.update(
        z_star_phys=explorer.y_optimum,
        c_star=float(explorer.cost_optimum),
        epsilon=float(explorer.epsilon),
        n_initial_rows=2 * explorer.n_explore,
    )
    if explorer.units is not None:
        arrays["units"] = np.array(
            [explorer.units.get(name, "") for name in explorer.names]
        )
    if tolerance is not None:
        arrays["tolerance"] = float(tolerance)
    if max_min_distance is not None:
        arrays["final_max_min_distance"] = float(max_min_distance)
        if tolerance is not None:
            arrays["converged"] = bool(max_min_distance < tolerance)
    return arrays
