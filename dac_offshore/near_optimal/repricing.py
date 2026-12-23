"""
Re-pricing of a saved near-optimal exploration (offshore_markup_from_near_optimal_space.md,
sections 6-11), without the model: from approximation.npz (inner points X and outer cuts
A z <= b, scaled), exploration_info.json (cost cap, DAC cost coefficients, rule 1 checks)
and points.csv.

The cost after a change of the cost factors is linear in the exploration variables y:

    C_phi(y) = C + (phi_on - 1) a_on S_on + (phi_off - 1) a_off S_off + (pi - 1) K_pipe

with phi_on = kappa and phi_off = xi * kappa (offshore DAC x xi on top of all DAC x
kappa, as the cost data is changed in the ground truth runs; the spec's additive form
(xi - 1) K_mark + (kappa - 1) K_DAC differs from it by (xi - 1)(kappa - 1) K_mark only
when both change).

Minimising it subject to Q(y) >= Q
- over the inner approximation (convex hull of the points found; real designs or mixes
  of them) gives an upper bound UB and its minimiser,
- over the outer approximation (A z <= b, contains the whole region) a lower bound LB.
If the re-priced optimum lies in the region, the direct re-optimisation lies in [LB, UB]
and UB - LB <= tol * sum_i |w_i| * range_i (ORACLE, l-inf tolerance in scaled space).

Scaling: y = offset + z * scale (offset = lo, scale = hi - lo, 1 for fixed variables).
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from .caps import cost_cap_from_dict

AXES = ("cost", "Q", "S_on", "S_off", "K_pipe", "Cu")
SOLVER_TOL = 1e-6  # relative tolerance of the LPs (and of the model solves)


@dataclass
class Exploration:
    """Saved exploration: scaled inner points X, outer cuts A z <= b, scaling, info"""

    names: list
    X: np.ndarray
    A: np.ndarray
    b: np.ndarray
    offset: np.ndarray
    scale: np.ndarray
    info: dict
    points: pd.DataFrame = None
    tolerance: float = None
    path: Path = None
    index: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path):
        path = Path(path)
        info = json.loads((path / "exploration_info.json").read_text())
        npz = np.load(path / "approximation.npz", allow_pickle=False)
        names = list(info["names"])
        lo = np.asarray(info["lo"], dtype=float)
        scale = (
            np.asarray(npz["scale"], dtype=float)
            if "scale" in npz
            else np.asarray(info["hi"]) - lo
        )
        offset = np.asarray(npz["offset"], dtype=float) if "offset" in npz else lo
        points = (
            pd.read_csv(path / "points.csv", index_col=0)
            if (path / "points.csv").exists()
            else None
        )
        tolerance = (
            float(npz["tolerance"]) if "tolerance" in npz else info.get("tolerance")
        )
        if "final_max_min_distance" in npz:
            # not converged: the achieved max. distance is the accuracy (ORACLE: certified;
            # batch: largest gap of the sampled directions, not a certificate)
            tolerance = max(tolerance or 0.0, float(npz["final_max_min_distance"]))
        exploration = cls(
            names=names,
            X=np.asarray(npz["X"], dtype=float),
            A=np.asarray(npz["A"], dtype=float),
            b=np.asarray(npz["b"], dtype=float),
            offset=offset,
            scale=scale,
            info=info,
            points=points,
            tolerance=tolerance,
            path=path,
        )
        exploration.index = {
            axis: names.index(name) for axis, name in info["cost_axes"].items()
        }
        return exploration

    # ------------------------------------------------------------------ scaling
    def unscale(self, z):
        return self.offset + np.asarray(z, dtype=float) * self.scale

    def scale_y(self, y):
        return (np.asarray(y, dtype=float) - self.offset) / self.scale

    @property
    def Y(self):
        """Inner points, unscaled"""
        return self.unscale(self.X)

    @property
    def cap(self):
        return cost_cap_from_dict(self.info["cap"])

    @property
    def has_q_axis(self):
        """False for an exploration at one target (Q >= q holds for every design)"""
        return "Q" in self.index

    @property
    def a_on(self):
        return float(self.info["a_on"])

    @property
    def a_off(self):
        return float(self.info["a_off"])

    def range(self, axis):
        i = self.index[axis]
        return float(self.info["hi"][i] - self.info["lo"][i])

    def value(self, y, axis):
        return float(np.asarray(y)[self.index[axis]])

    # ------------------------------------------------------------- objectives
    def weights(self, xi=1.0, pi=1.0, kappa=1.0):
        """Re-priced cost as weights on the unscaled exploration variables"""
        w = np.zeros(len(self.names))
        w[self.index["cost"]] = 1.0
        w[self.index["S_on"]] += (kappa - 1) * self.a_on
        w[self.index["S_off"]] += (xi * kappa - 1) * self.a_off
        w[self.index["K_pipe"]] += pi - 1
        return w

    def delta(self, w, tolerance=None):
        """Max. gap UB - LB of min w @ y (ORACLE tolerance) plus solver tolerance"""
        tolerance = self.tolerance if tolerance is None else tolerance
        width = np.asarray(self.info["hi"]) - np.asarray(self.info["lo"])
        cost = abs(self.info["cap"]["C_ref"]) + abs(self.info["cap"]["C_star_max"])
        return tolerance * float(np.abs(w) @ width) + SOLVER_TOL * cost

    def delta_cost(self, tolerance=None):
        """delta of the task: tol x range of the NPV axis (plus solver tolerance)"""
        tolerance = self.tolerance if tolerance is None else tolerance
        return tolerance * self.range("cost") + SOLVER_TOL * abs(
            self.info["cap"]["C_star_max"]
        )

    # ----------------------------------------------------------------- LPs
    def minimize_inner(self, w, q=None, eq=None, ub=None):
        """
        min w @ y over the inner approximation (convex combinations of the points)

        :param q: Q(y) >= q
        :param eq: dict axis -> value, y_axis == value
        :param ub: list of (weights, value): weights @ y <= value
        :return: value, y (None, None if infeasible)
        """
        Y = self.Y
        n = Y.shape[0]
        A_ub, b_ub = [], []
        if q is not None and self.has_q_axis:
            A_ub.append(-Y[:, self.index["Q"]])
            b_ub.append(-q)
        for weights, value in ub or []:
            A_ub.append(Y @ weights)
            b_ub.append(value)
        A_eq, b_eq = [np.ones(n)], [1.0]
        for axis, value in (eq or {}).items():
            A_eq.append(Y[:, self.index[axis]])
            b_eq.append(value)
        res = _linprog(Y @ w, A_ub, b_ub, A_eq, b_eq, (0, None), n)
        if res is None:
            return None, None
        y = res.x @ Y
        return float(w @ y), y

    def minimize_outer(self, w, q=None, eq=None, ub=None):
        """min w @ y over the outer approximation A z <= b (same arguments)"""
        n = len(self.names)
        # w @ y = w @ offset + (w * scale) @ z
        A_ub, b_ub = list(self.A), list(self.b)
        if q is not None and self.has_q_axis:
            row = np.zeros(n)
            row[self.index["Q"]] = -self.scale[self.index["Q"]]
            A_ub.append(row)
            b_ub.append(-(q - self.offset[self.index["Q"]]))
        for weights, value in ub or []:
            A_ub.append(weights * self.scale)
            b_ub.append(value - weights @ self.offset)
        A_eq, b_eq = [], []
        for axis, value in (eq or {}).items():
            row = np.zeros(n)
            row[self.index[axis]] = self.scale[self.index[axis]]
            A_eq.append(row)
            b_eq.append(value - self.offset[self.index[axis]])
        res = _linprog(w * self.scale, A_ub, b_ub, A_eq, b_eq, (None, None), n)
        if res is None:
            return None, None
        y = self.unscale(res.x)
        return float(w @ y), y

    def cap_slack(self, y):
        """cost cap at Q(y) minus C(y) (> 0: below the cap)"""
        q = self.value(y, "Q") if self.has_q_axis else None
        return float(self.cap.cap(q) - self.value(y, "cost"))


def _linprog(c, A_ub, b_ub, A_eq, b_eq, bounds, n):
    # objective scaled to O(1) for HiGHS, the value is computed from the solution
    norm = max(np.max(np.abs(c)), 1e-12)
    res = linprog(
        c / norm,
        A_ub=np.array(A_ub) if A_ub else None,
        b_ub=np.array(b_ub) if b_ub else None,
        A_eq=np.array(A_eq) if A_eq else None,
        b_eq=np.array(b_eq) if b_eq else None,
        bounds=[bounds] * n,
        method="highs",
        options={
            "primal_feasibility_tolerance": 1e-9,
            "dual_feasibility_tolerance": 1e-9,
        },
    )
    if res.status != 0:
        return None
    return res


# ------------------------------------------------------------------ rule 1 checks
RULE1_DIRECTION = {  # direction of a single cost factor -> rule 1 check
    ("xi", +1): "S_off_min",
    ("xi", -1): "S_off_max",
    ("pi", +1): "K_pipe_min",
    ("pi", -1): "K_pipe_max",
    ("kappa", -1): "K_DAC_max",
}


def rule1_status(exploration, q, direction, rel_tol=None):
    """
    Rule 1 for a direction at the rule 1 check target closest to q: feasible extreme and
    region extreme agree within tol x range of the axis (S_off, K_pipe or K_DAC)

    :return: dict (holds: True / False, or None if not checked at a target close to q)
    """
    checks = [
        c for c in exploration.info.get("rule1", []) if c["direction"] == direction
    ]
    if not checks:
        return {"holds": None, "reason": f"{direction} not checked"}
    check = min(checks, key=lambda c: abs(c["Q"] - q))
    if abs(check["Q"] - q) > 1e-6 * max(abs(q), 1.0):
        return {
            "holds": None,
            "reason": f"{direction} checked at Q = {check['Q']}, not at {q}",
            "check_Q": check["Q"],
        }
    tolerance = exploration.tolerance if rel_tol is None else rel_tol
    if direction.startswith("S_off"):
        width = exploration.range("S_off")
    elif direction.startswith("K_pipe"):
        width = exploration.range("K_pipe")
    else:
        width = exploration.a_on * exploration.range(
            "S_on"
        ) + exploration.a_off * exploration.range("S_off")
    gap = abs(check["feasible"] - check["region"])
    return {
        "holds": bool(
            gap <= tolerance * width + 1e-6 * max(abs(check["feasible"]), 1.0)
        ),
        "feasible": check["feasible"],
        "region": check["region"],
        "gap": gap,
        "allowed": tolerance * width,
    }


def _single_direction(xi, pi, kappa):
    changed = [
        (name, value)
        for name, value in (("xi", xi), ("pi", pi), ("kappa", kappa))
        if value != 1
    ]
    if len(changed) != 1:
        return None
    name, value = changed[0]
    return RULE1_DIRECTION.get((name, 1 if value > 1 else -1))


# ------------------------------------------------------------------- re-pricing
def reprice(exploration, q, xi=1.0, pi=1.0, kappa=1.0, cap_tol=None):
    """
    Minimum re-priced cost of the designs with Q(d) >= q

    :param cap_tol: the cap is binding at the minimiser if its slack is <= cap_tol
        (default: delta of the cost axis, tol x range(NPV))
    :return: dict with LB, UB, delta, the minimisers (axis values), the cap slack and the
        flags cap_binding (rule 3) and rule1 (if the direction was checked at q)
    """
    w = exploration.weights(xi, pi, kappa)
    ub, y_inner = exploration.minimize_inner(w, q=q)
    lb, y_outer = exploration.minimize_outer(w, q=q)
    if ub is None or lb is None:
        return {"q": q, "xi": xi, "pi": pi, "kappa": kappa, "feasible": False}
    cap_tol = exploration.delta_cost() if cap_tol is None else cap_tol
    slack_inner = exploration.cap_slack(y_inner)
    slack_outer = exploration.cap_slack(y_outer)
    direction = _single_direction(xi, pi, kappa)
    rule1 = (
        rule1_status(exploration, q, direction)
        if direction
        else {"holds": None, "reason": "no single direction"}
    )
    result = {
        "q": q,
        "xi": xi,
        "pi": pi,
        "kappa": kappa,
        "feasible": True,
        "LB": lb,
        "UB": ub,
        "gap": ub - lb,
        "delta": exploration.delta(w),
        "delta_cost": exploration.delta_cost(),
        "inner": axes_dict(exploration, y_inner),
        "outer": axes_dict(exploration, y_outer),
        "cap_slack_inner": slack_inner,
        "cap_slack_outer": slack_outer,
        "cap_binding": bool(slack_inner <= cap_tol),
        "rule1_direction": direction,
        "rule1": rule1,
    }
    result["exact_flag"] = bool(rule1.get("holds")) or not result["cap_binding"]
    return result


def axes_dict(exploration, y):
    return {axis: exploration.value(y, axis) for axis in exploration.index}


def near_optimal_range(
    exploration, q, axis, xi=1.0, pi=1.0, kappa=1.0, margin=0.0, which="inner"
):
    """
    Range (min, max) of an axis among the designs with Q >= q whose re-priced cost is
    within margin of the re-priced minimum (over the inner or outer approximation)
    """
    w = exploration.weights(xi, pi, kappa)
    minimize = (
        exploration.minimize_inner if which == "inner" else exploration.minimize_outer
    )
    best, _ = minimize(w, q=q)
    if best is None:
        return None, None
    e = np.zeros(len(exploration.names))
    e[exploration.index[axis]] = 1.0
    bound = [(w, best + margin + 1e-7 * abs(best))]
    lo, _ = minimize(e, q=q, ub=bound)
    hi, _ = minimize(-e, q=q, ub=bound)
    return lo, (None if hi is None else -hi)


def lower_edge(exploration, q, x_grid):
    """
    C1(x, q): cheapest design (at input prices) with S_off = x and Q >= q, from the inner
    (upper bound) and outer approximation (lower bound)

    :return: DataFrame x, C1_inner, C1_outer (NaN where x is outside the approximation)
    """
    w = exploration.weights()
    rows = []
    for x in x_grid:
        inner, _ = exploration.minimize_inner(w, q=q, eq={"S_off": x})
        outer, _ = exploration.minimize_outer(w, q=q, eq={"S_off": x})
        rows.append(
            {
                "x": x,
                "C1_inner": np.nan if inner is None else inner,
                "C1_outer": np.nan if outer is None else outer,
            }
        )
    return pd.DataFrame(rows)


def _edge_slope(exploration, q, x, dx, which):
    """(C1(x + dx) - C1(x)) / dx on the inner or outer approximation"""
    w = exploration.weights()
    minimize = (
        exploration.minimize_inner if which == "inner" else exploration.minimize_outer
    )
    c0, _ = minimize(w, q=q, eq={"S_off": x})
    c1, _ = minimize(w, q=q, eq={"S_off": x + dx})
    if c0 is None or c1 is None:
        return None
    return (c1 - c0) / dx


def break_even(exploration, q, x_a, x_b, which="inner"):
    """xi at which the cheapest designs with S_off = x_a and x_b cost the same (spec 7a)"""
    w = exploration.weights()
    minimize = (
        exploration.minimize_inner if which == "inner" else exploration.minimize_outer
    )
    c_a, _ = minimize(w, q=q, eq={"S_off": x_a})
    c_b, _ = minimize(w, q=q, eq={"S_off": x_b})
    if c_a is None or c_b is None:
        return None
    return 1 + (c_a - c_b) / (exploration.a_off * (x_b - x_a))


def xi_first_sat(exploration, q, which="inner", rel_dx=0.05):
    """
    xi_first = 1 - C1'(0+) / a_off and xi_sat = 1 - C1'(x_max-) / a_off from the lower
    edge (spec 7b), with x_max the largest S_off of the approximation at q
    """
    e = np.zeros(len(exploration.names))
    e[exploration.index["S_off"]] = 1.0
    minimize = (
        exploration.minimize_inner if which == "inner" else exploration.minimize_outer
    )
    x_min, _ = minimize(e, q=q)
    x_max, _ = minimize(-e, q=q)
    x_max = -x_max
    dx = rel_dx * (x_max - x_min)
    slope_first = _edge_slope(exploration, q, x_min, dx, which)
    slope_sat = _edge_slope(exploration, q, x_max - dx, dx, which)
    return {
        "x_min": x_min,
        "x_max": x_max,
        "xi_first": (
            None if slope_first is None else 1 - slope_first / exploration.a_off
        ),
        "xi_sat": None if slope_sat is None else 1 - slope_sat / exploration.a_off,
    }


def offshore_vs_markup(exploration, q, xi_grid, margin=None):
    """
    Optimal offshore capacity against xi (both sides of 1) with the near-optimal S_off
    range within margin of the re-priced optimum (default margin: delta of the cost axis)
    (spec 7c, 7d)
    """
    margin = exploration.delta_cost() if margin is None else margin
    rows = []
    for xi in xi_grid:
        r = reprice(exploration, q, xi=xi)
        lo, hi = near_optimal_range(exploration, q, "S_off", xi=xi, margin=margin)
        lo_o, hi_o = near_optimal_range(
            exploration, q, "S_off", xi=xi, margin=margin, which="outer"
        )
        rows.append(
            {
                "xi": xi,
                "S_off_inner": r["inner"]["S_off"],
                "S_off_outer": r["outer"]["S_off"],
                "S_off_range_lo": lo,
                "S_off_range_hi": hi,
                "S_off_range_outer_lo": lo_o,
                "S_off_range_outer_hi": hi_o,
                "LB": r["LB"],
                "UB": r["UB"],
                "cap_binding": r["cap_binding"],
                "rule1": r["rule1"].get("holds"),
                "exact_flag": r["exact_flag"],
            }
        )
    return pd.DataFrame(rows)


def dac_cost_scan(exploration, q, kappa_grid, margin=None, rel_threshold=0.01):
    """
    DAC capacity S_on + S_off and curtailment Cu at the re-priced optimum for each kappa
    (spec section 9), with the Cu range within margin, and kappa*: the highest kappa at
    which the DAC capacity exceeds its value at kappa = 1 by more than rel_threshold
    """
    margin = exploration.delta_cost() if margin is None else margin
    rows = []
    for kappa in kappa_grid:
        r = reprice(exploration, q, kappa=kappa)
        cu_lo, cu_hi = near_optimal_range(
            exploration, q, "Cu", kappa=kappa, margin=margin
        )
        rows.append(
            {
                "kappa": kappa,
                "S_dac": r["inner"]["S_on"] + r["inner"]["S_off"],
                "S_dac_outer": r["outer"]["S_on"] + r["outer"]["S_off"],
                "Cu": r["inner"]["Cu"],
                "Cu_lo": cu_lo,
                "Cu_hi": cu_hi,
                "LB": r["LB"],
                "UB": r["UB"],
                "cap_binding": r["cap_binding"],
                "exact_flag": r["exact_flag"],
            }
        )
    df = pd.DataFrame(rows)
    base = reprice(exploration, q)
    s_base = base["inner"]["S_on"] + base["inner"]["S_off"]
    oversized = df[df["S_dac"] > (1 + rel_threshold) * s_base]
    kappa_star = float(oversized["kappa"].max()) if not oversized.empty else None
    return df, kappa_star, s_base
