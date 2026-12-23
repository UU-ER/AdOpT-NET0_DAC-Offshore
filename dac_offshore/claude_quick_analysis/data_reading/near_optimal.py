"""
Reads a near-optimal exploration (adopt_net0.wrappers.NearOptimalExplorer, saved in
near_optimal_eps<epsilon>_<method>) and computes its geometry with scipy only (no
pyoNearOpt needed).

Files of an exploration:
- points.csv: exploration variables of all solves (unscaled, first row: optimum)
- exploration_info.json: names, epsilon and range [lo, hi] of the variables
- approximation.npz: inner approximation (convex hull of the points X) and outer
  approximation (A z <= b), both in the scaled space z = (y - lo) / (hi - lo)
- oracle_history.pkl / probabilistic_history.json: convergence of the exploration

The true near-optimal region lies between the inner and the outer approximation.
"""
import json
import pickle
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.spatial import ConvexHull, HalfspaceIntersection


@dataclass
class NearOptimalSpace:
    path: Path
    names: list
    epsilon: float
    lo: np.ndarray
    hi: np.ndarray
    points: pd.DataFrame  # unscaled, first row: optimum
    X: np.ndarray  # inner approximation, scaled
    A: np.ndarray  # outer approximation A z <= b, scaled
    b: np.ndarray
    history: pd.DataFrame = None
    fixed_tol: float = 1e-3
    _outer_vertices: np.ndarray = field(default=None, repr=False)

    # ------------------------------------------------------------- scaling
    @property
    def width(self):
        # as NearOptimalExplorer.set_bounds: variables without range are not scaled
        width = self.hi - self.lo
        is_fixed = width <= np.maximum(self.fixed_tol, 1e-6 * np.abs(self.hi))
        return np.where(is_fixed, 1.0, width)

    def scale(self, y):
        return (np.asarray(y, dtype=float) - self.lo) / self.width

    def unscale(self, z):
        return self.lo + np.asarray(z, dtype=float) * self.width

    def index(self, name):
        return self.names.index(name)

    @property
    def optimum(self):
        """Exploration variables at the cost optimum (unscaled)"""
        return self.points.iloc[0][self.names].to_numpy(dtype=float)

    # ------------------------------------------------------------ geometry
    @property
    def inner_vertices(self):
        """Vertices of the inner approximation (scaled)"""
        return _hull_vertices(self.X)

    @property
    def outer_vertices(self):
        """Vertices of the outer approximation (scaled), from the halfspaces"""
        if self._outer_vertices is None:
            self._outer_vertices = polytope_vertices(self.A, self.b)
        return self._outer_vertices

    def halfspaces(self, approximation="inner"):
        """A, b of an approximation as {z: A z <= b} (scaled)"""
        if approximation == "outer":
            return self.A, self.b
        equations = ConvexHull(self.X).equations  # normal @ z + offset <= 0
        return equations[:, :-1], -equations[:, -1]

    def vertices(self, approximation="inner", cost=None, cost_limit=None):
        """
        Vertices of an approximation (scaled), optionally cut at cost <= cost_limit
        (unscaled), i.e. the near-optimal region for a smaller epsilon
        """
        if cost is None or cost_limit is None:
            return self.inner_vertices if approximation == "inner" else self.outer_vertices
        A, b = self.halfspaces(approximation)
        k = self.index(cost)
        A = np.vstack([A, np.eye(len(self.names))[k]])
        b = np.append(b, (cost_limit - self.lo[k]) / self.width[k])
        return polytope_vertices(A, b)

    def volumes(self):
        """Volume of the inner and outer approximation (scaled space, unit box = 1)"""
        return _volume(self.X), _volume(self.outer_vertices)

    def max_violation(self):
        """max(A x - b) over the points of the inner approximation, should be ~0"""
        return float((self.X @ self.A.T - self.b).max())

    def projection(self, i, j, approximation="inner", cost=None, cost_limit=None, unscaled=True):
        """
        Projection of an approximation (optionally cut at cost <= cost_limit) onto
        variables i, j as a closed polygon

        :return: array (k, 2), counter-clockwise
        """
        vertices = self.vertices(approximation, cost, cost_limit)
        if unscaled:
            vertices = self.unscale(vertices)
        return _polygon(vertices[:, [i, j]])

    def ranges(self, cost=None, cost_limit=None, approximation="inner"):
        """
        Min and max of each variable in an approximation, optionally only where the
        cost variable is at most cost_limit (unscaled)

        :return: DataFrame (variable -> min, max), unscaled
        """
        extra_A, extra_b = None, None
        if cost is not None and cost_limit is not None:
            k = self.index(cost)
            extra_A = np.eye(len(self.names))[k]
            extra_b = float((cost_limit - self.lo[k]) / self.width[k])
        rows = {}
        for i, name in enumerate(self.names):
            values = [self._optimize(i, sense, approximation, extra_A, extra_b) for sense in (1, -1)]
            rows[name] = {"min": values[0], "max": values[1]}
        result = pd.DataFrame(rows).T
        return result.apply(lambda col: self.lo + col.to_numpy() * self.width)

    def _optimize(self, i, sense, approximation, extra_A, extra_b):
        """min (sense=1) or max (sense=-1) of z_i over an approximation"""
        n = len(self.names)
        if approximation == "outer":
            A_ub, b_ub = self.A, self.b
            if extra_A is not None:
                A_ub, b_ub = np.vstack([A_ub, extra_A]), np.append(b_ub, extra_b)
            c = sense * np.eye(n)[i]
            res = linprog(c, A_ub=A_ub, b_ub=b_ub, bounds=[(None, None)] * n)
            return res.x[i] if res.success else np.nan
        # inner: z = X^T lambda, lambda >= 0, sum lambda = 1
        X = self.X
        c = sense * X[:, i]
        A_ub = (extra_A @ X.T)[None, :] if extra_A is not None else None
        b_ub = [extra_b] if extra_A is not None else None
        res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=np.ones((1, len(X))), b_eq=[1.0],
                      bounds=[(0, None)] * len(X))
        return float(res.x @ X[:, i]) if res.success else np.nan

    def cost_slices(self, cost="NPV", levels=None):
        """
        Range of each variable at increasing cost limits, from the inner (achievable)
        and the outer (upper bound) approximation

        :param levels: relative cost increase above the optimum, default 0..epsilon
        :return: long DataFrame (level, cost_limit, variable, approximation, min, max)
        """
        if levels is None:
            levels = np.linspace(0, self.epsilon, 9)
        optimum_cost = self.optimum[self.index(cost)]
        frames = []
        for level in levels:
            limit = optimum_cost + level * abs(optimum_cost)
            for approximation in ("inner", "outer"):
                r = self.ranges(cost, limit, approximation).rename_axis("variable").reset_index()
                r.insert(0, "approximation", approximation)
                r.insert(0, "cost_limit", limit)
                r.insert(0, "level", level)
                frames.append(r)
        return pd.concat(frames, ignore_index=True)


def load(path, fixed_tol=1e-3):
    """Reads an exploration folder (near_optimal_eps<epsilon>_<method>)"""
    path = Path(path)
    info = json.loads((path / "exploration_info.json").read_text())
    points = pd.read_csv(path / "points.csv")
    approximation = np.load(path / "approximation.npz", allow_pickle=False)
    history = None
    if (path / "oracle_history.pkl").exists():
        with open(path / "oracle_history.pkl", "rb") as f:
            history = pickle.load(f)
    elif (path / "probabilistic_history.json").exists():
        history = pd.DataFrame(json.loads((path / "probabilistic_history.json").read_text()))
    return NearOptimalSpace(
        path=path,
        names=list(info["names"]),
        epsilon=info["epsilon"],
        lo=np.asarray(info["lo"], dtype=float),
        hi=np.asarray(info["hi"], dtype=float),
        points=points,
        X=approximation["X"],
        A=approximation["A"],
        b=approximation["b"],
        history=history,
        fixed_tol=fixed_tol,
    )


def polytope_vertices(A, b):
    """Vertices of {z: A z <= b} (bounded, full-dimensional)"""
    interior = chebyshev_center(A, b)
    halfspaces = np.hstack([A, -b[:, None]])
    vertices = HalfspaceIntersection(halfspaces, interior).intersections
    return np.unique(np.round(vertices, 12), axis=0)


def chebyshev_center(A, b):
    """Center of the largest ball in {z: A z <= b}"""
    n = A.shape[1]
    norms = np.linalg.norm(A, axis=1)
    res = linprog(np.r_[np.zeros(n), -1.0], A_ub=np.hstack([A, norms[:, None]]), b_ub=b,
                  bounds=[(None, None)] * n + [(0, None)])
    if not res.success or res.x[-1] <= 1e-9:
        raise ValueError("Outer approximation has no interior")
    return res.x[:n]


def _hull_vertices(points):
    try:
        return points[ConvexHull(points).vertices]
    except Exception:  # lower-dimensional point set
        return points


def _volume(points):
    try:
        return ConvexHull(points).volume
    except Exception:
        return 0.0


def _polygon(points_2d):
    try:
        hull = ConvexHull(points_2d)
        polygon = points_2d[hull.vertices]
    except Exception:  # degenerate projection (line or point)
        polygon = points_2d[np.lexsort(points_2d.T[::-1])]
    return np.vstack([polygon, polygon[:1]])


def pairs(names):
    """All pairs (i, j), i < j"""
    return list(combinations(range(len(names)), 2))
