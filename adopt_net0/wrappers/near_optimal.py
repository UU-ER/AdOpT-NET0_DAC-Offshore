"""
Wrapper to explore the near-optimal space of an AdOpT model with pyoNearOpt
(https://github.com/evrenmturan/near_optimal_tools).

The explorer is used on a model that is already solved to optimality (e.g. with
:func:`~adopt_net0.modelhub.ModelHub._optimize_north_sea_dac`), so that all
constraints of that run (e.g. emission limits) stay active. It then

- adds a block ``near_optimal`` to the model with the exploration variables
  y_i (linear aggregates of the model, see
  :mod:`~adopt_net0.wrappers.exploration_variables`) and the near-optimal constraint
  var_npv <= f* + epsilon * abs(f*), where f* is the optimal var_npv, or
  var_npv <= cost_limit(model) with a custom linear cost limit (e.g. a cost cap
  that rises with the negative emissions),
- computes the range [lo_i, hi_i] of each exploration variable in the near-optimal
  region (2n solves), and scales the variables to z_i = (y_i - lo_i) / (hi_i - lo_i),
  so that the near-optimal region lies in the unit box and tolerances are fractions
  of the range of each variable,
- provides the callables of pyoNearOpt: :meth:`support_function` (probabilistic,
  heuristic, batch and HSJ methods) and :meth:`find_nearest_point` (ORACLE).

The model is solved with its own gurobi_persistent instance, so that changing the
objective or the trial point does not rebuild the model. Results are not written
with ModelHub.write_results, only the exploration variables of every solve are
recorded and can be saved with :meth:`save`.

The near-optimal region must be convex, i.e. the model must be an LP (no integer
variables or disjunctions), which is checked when the explorer is created.
"""

import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyomo.environ as pyo
from pyomo.gdp import Disjunct

from ..utilities import get_gurobi_parameters

log = logging.getLogger(__name__)

# re-solves of a nearest-point problem whose distance is provably wrong (numerics)
NEAREST_RETRY_OPTIONS = [{"NumericFocus": 3}, {"NumericFocus": 3, "Method": 1}]


class NearOptimalExplorer:
    """
    Explores the near-optimal space of a solved AdOpT model with pyoNearOpt

    :param model_hub: ModelHub, constructed and solved to optimality
    :param dict exploration_variables: name -> exploration variable, as
        :class:`~adopt_net0.wrappers.exploration_variables.Term` (or any function
        model_hub -> linear pyomo expression)
    :param float epsilon: allowed relative cost increase (e.g. 0.05)
    :param float cost_optimum: optimal var_npv, default: value of var_npv in the model
    :param dict solver_options: gurobi options overwriting the ones of the config
    :param save_path: folder to save the records to after every solve, default: none
    :param float fixed_tol: an exploration variable with a smaller range (unscaled,
        or below 1e-6 relative) in the near-optimal region is considered fixed
    :param bool tee: print the solver output
    :param str cost_variable: name of the exploration variable that is var_npv, it is
        saved as the cost axis 'net_present_cost' in approximation.npz
    :param dict units: name -> unit of the exploration variables, saved in
        approximation.npz
    :param cost_limit: function model -> linear pyomo expression, the near-optimal
        constraint is then var_npv <= cost_limit(model) instead of
        var_npv <= f* + epsilon * abs(f*) (epsilon is then only saved)
    :param dict info: further information saved in exploration_info.json (e.g. the
        definition of cost_limit), must be JSON serializable
    :param bool validate_cuts: check every ORACLE cut with one support-function solve in
        the direction of the cut and move it out to the supporting hyperplane if it cuts
        off part of the region (cuts from inexact duals are otherwise invalid)
    """

    def __init__(
        self,
        model_hub,
        exploration_variables: dict,
        epsilon: float,
        cost_optimum: float = None,
        solver_options: dict = None,
        save_path=None,
        tee: bool = False,
        fixed_tol: float = 1e-3,
        cost_variable: str = None,
        units: dict = None,
        cost_limit=None,
        info: dict = None,
        validate_cuts: bool = False,
    ):
        self.model_hub = model_hub
        self.model = model_hub.model[model_hub.info_solving_algorithms["aggregation_model"]]
        self.names = list(exploration_variables.keys())
        self.n_explore = len(self.names)
        self.epsilon = epsilon
        self.save_path = Path(save_path) if save_path is not None else None
        self.tee = tee
        self.fixed_tol = fixed_tol
        self.validate_cuts = validate_cuts
        # pyoNearOpt approximation (set before ORACLE): its inner points bound the distance
        # of a trial point to the region, which checks the nearest-point solves
        self.approximation = None
        self.nearest_retries = []  # (reported distance, inner-hull distance, distance used, fallback)
        self.separation_fallbacks = []  # separation of the cuts in the direction trial - z
        self._last_z = None
        self.repeated_points = 0  # nearest points replaced because they repeated
        self.cut_corrections = []  # (iteration of find_nearest_point, correction of b, scaled)
        self.support_corrections = []  # support values raised to the known inner points (batch)
        if cost_variable is not None and cost_variable not in self.names:
            raise ValueError(f"Cost variable {cost_variable} is not an exploration variable")
        self.cost_variable = cost_variable
        self.units = units
        self.info = dict(info or {})

        self._check_linear()

        if cost_optimum is None:
            cost_optimum = self.model.var_npv.value
            if cost_optimum is None:
                raise ValueError("Model is not solved, solve it first or pass cost_optimum")
        self.cost_optimum = cost_optimum
        # constant cost limit, or the expression of a custom one
        self.cost_limit_function = cost_limit
        if cost_limit is None:
            self.cost_limit = cost_optimum + epsilon * abs(cost_optimum)
        else:
            self.cost_limit = cost_limit(self.model)

        # exploration variables at the optimum (NaN if the model has no solution, e.g. in
        # a worker process that only solves support functions)
        self.expressions = [term(model_hub) for term in exploration_variables.values()]
        for name, term in exploration_variables.items():
            log.info(f"Exploration variable {name}: {term}")
        values = [pyo.value(expr, exception=False) for expr in self.expressions]
        self.y_optimum = np.array([np.nan if v is None else v for v in values], dtype=float)

        # scaling, set by compute_bounds or set_bounds
        self.lo = None
        self.hi = None

        # exploration variables of all solves, starting with the optimum
        self.records = [self.y_optimum]

        # objectives of the model are replaced by the ones of the explorer
        self._deactivated_objectives = list(
            self.model.component_data_objects(pyo.Objective, active=True)
        )
        for objective in self._deactivated_objectives:
            objective.deactivate()

        self._build_block()
        self._define_solver(solver_options)

    # ------------------------------------------------------------------ setup
    def _check_linear(self):
        """The near-optimal region is only convex if the model is an LP"""
        integer_vars = [
            var.name
            for var in self.model.component_data_objects(pyo.Var, active=True)
            if not var.fixed and (var.is_integer() or var.is_binary())
        ]
        disjuncts = [
            dis.name
            for dis in self.model.component_data_objects(Disjunct, active=True)
        ]
        if integer_vars or disjuncts:
            raise ValueError(
                "The near-optimal region is only convex for an LP, but the model has "
                f"{len(integer_vars)} integer variables (e.g. {integer_vars[:3]}) and "
                f"{len(disjuncts)} disjuncts (e.g. {disjuncts[:3]})"
            )

    def _build_block(self):
        model = self.model
        if model.find_component("near_optimal"):
            model.del_component(model.near_optimal)
        b = model.near_optimal = pyo.Block()
        b.set_explore = pyo.RangeSet(0, self.n_explore - 1)

        # exploration variables (unscaled)
        b.var_y = pyo.Var(b.set_explore)

        def init_y(const, i):
            return b.var_y[i] == self.expressions[i]

        b.const_y = pyo.Constraint(b.set_explore, rule=init_y)

        # near-optimal constraint (before set_instance, so the persistent solver has it)
        b.const_cost = pyo.Constraint(expr=model.var_npv <= self.cost_limit)
        self.cost_cap_active = True

        # nearest point problem: min t, -t <= delta_i <= t,
        # delta_i = trial_i - z_i (constraints defined once the scaling is known)
        b.var_t = pyo.Var(within=pyo.NonNegativeReals)
        b.var_delta = pyo.Var(b.set_explore)
        b.const_t_pos = pyo.Constraint(
            b.set_explore, rule=lambda const, i: b.var_delta[i] <= b.var_t
        )
        b.const_t_neg = pyo.Constraint(
            b.set_explore, rule=lambda const, i: -b.var_delta[i] <= b.var_t
        )
        b.objective = pyo.Objective(expr=model.var_npv)

        self.block = b
        self._load_vars = (
            [b.var_y[i] for i in b.set_explore]
            + [b.var_delta[i] for i in b.set_explore]
            + [b.var_t]
        )

    def _define_solver(self, solver_options):
        solveroptions = json.loads(
            json.dumps(self.model_hub.data.model_config["solveroptions"], default=str)
        )
        solveroptions["solver"]["value"] = "gurobi_persistent"
        # crossover as in the config: barrier without crossover also gives optimal
        # duals (cuts of ORACLE), crossover is expensive for large models
        self.solver = get_gurobi_parameters(solveroptions)
        for option, value in (solver_options or {}).items():
            self.solver.options[option] = value

        log_msg = "Near-optimal exploration: passing model to gurobi_persistent"
        print(log_msg)
        log.info(log_msg)
        start = time.time()
        self.solver.set_instance(self.model)
        log_msg = f"Model passed to gurobi_persistent in {round(time.time() - start)} s"
        print(log_msg)
        log.info(log_msg)

    def set_cost_cap(self, active: bool):
        """
        Switches the near-optimal constraint on or off (in the persistent solver), e.g.
        to compute extremes of the feasible set without the cost cap
        """
        if active == self.cost_cap_active:
            return
        if active:
            self.block.const_cost.activate()
            self.solver.add_constraint(self.block.const_cost)
        else:
            self.solver.remove_constraint(self.block.const_cost)
            self.block.const_cost.deactivate()
        self.cost_cap_active = active

    def add_constraint(self, name: str, expr):
        """
        Adds a constraint to the explorer block and the persistent solver (replaces a
        constraint of the same name)
        """
        self.remove_constraint(name)
        self.block.add_component(name, pyo.Constraint(expr=expr))
        self.solver.add_constraint(self.block.component(name))

    def remove_constraint(self, name: str):
        """Removes a constraint added with :meth:`add_constraint` (if it exists)"""
        constraint = self.block.component(name)
        if constraint is not None:
            self.solver.remove_constraint(constraint)
            self.block.del_component(constraint)

    def optimize(self, objective_expr, sense=pyo.minimize, kind="custom", record=True):
        """
        Optimizes any linear expression of the model in the near-optimal region (or in
        the feasible set if the cost cap is switched off)

        :param objective_expr: linear pyomo expression
        :param sense: pyo.minimize or pyo.maximize
        :param str kind: shown in logs
        :param bool record: add the exploration variables to the records (points of
            the initial approximation and points.csv); not for points outside the
            near-optimal region
        :return: value of the objective, exploration variables (unscaled)
        """
        if record and not self.cost_cap_active:
            raise ValueError("Points without the cost cap are not near-optimal, use record=False")
        y = self._solve(objective_expr, sense, kind, record=record, load_all=True)
        return pyo.value(objective_expr), y

    def restore(self):
        """Removes the explorer from the model and reactivates the model objectives"""
        self.model.del_component(self.model.near_optimal)
        for objective in self._deactivated_objectives:
            objective.activate()

    # ---------------------------------------------------------------- scaling
    def set_bounds(self, lo, hi):
        """
        Sets the range of the exploration variables, used to scale them to [0, 1]

        :param lo: lower bounds (unscaled)
        :param hi: upper bounds (unscaled)
        """
        self.lo = np.asarray(lo, dtype=float)
        self.hi = np.asarray(hi, dtype=float)
        width = self.hi - self.lo
        # a range within the solver tolerances is noise, scaling it to [0, 1] would
        # make the exploration chase the noise
        is_fixed = width <= np.maximum(self.fixed_tol, 1e-6 * np.abs(self.hi))
        for name, w in zip(np.array(self.names)[is_fixed], width[is_fixed]):
            log_msg = (f"{name} has the same value in the whole near-optimal region "
                       f"(range {w}), it is not scaled")
            log.warning(log_msg)
        self.width = np.where(is_fixed, 1.0, width)
        self._build_nearest_point_constraints()

    def compute_bounds(self):
        """
        Computes the range of each exploration variable in the near-optimal region
        (min and max of each variable) and sets the scaling

        :return: lo, hi (unscaled)
        """
        b = self.block
        lo = np.zeros(self.n_explore)
        hi = np.zeros(self.n_explore)
        for i, name in enumerate(self.names):
            for sense, bounds in [(pyo.minimize, lo), (pyo.maximize, hi)]:
                label = "min" if sense == pyo.minimize else "max"
                y = self._solve(b.var_y[i], sense, kind=f"bound_{label}")
                bounds[i] = y[i]
                print(f"Near-optimal range: {label} {name} = {y[i]}")
        self.set_bounds(lo, hi)
        return lo, hi

    def scale(self, y):
        """Scaled exploration variables z = (y - lo) / (hi - lo)"""
        return (np.asarray(y, dtype=float) - self.lo) / self.width

    def unscale(self, z):
        """Unscaled exploration variables y = lo + z * (hi - lo)"""
        return self.lo + np.asarray(z, dtype=float) * self.width

    def _build_nearest_point_constraints(self):
        # delta_i + z_i == trial_i, written as delta_i + y_i / w_i - trial_i == lo_i / w_i.
        # The trial point is a variable with lb = ub (mutable parameters and fixed
        # variables are not updated in the constraints by the persistent solver), the
        # dual of the constraint is then d t* / d trial_i
        b = self.block
        if b.find_component("const_nearest"):
            for i in b.set_explore:
                self.solver.remove_constraint(b.const_nearest[i])
            b.del_component(b.const_nearest)
        if not b.find_component("var_trial"):
            b.var_trial = pyo.Var(b.set_explore, bounds=(0, 0))
            for i in b.set_explore:
                self.solver.add_var(b.var_trial[i])
        b.const_nearest = pyo.Constraint(
            b.set_explore,
            rule=lambda const, i: b.var_delta[i]
            + b.var_y[i] / float(self.width[i])
            - b.var_trial[i]
            == float(self.lo[i] / self.width[i]),
        )
        for i in b.set_explore:
            self.solver.add_constraint(b.const_nearest[i])

    def initial_approximation(self, use_bigM=False, solver=None, print_lv=1):
        """
        Initial approximation for pyoNearOpt: the box of the scaled bounds (the unit
        box, [0, range] for fixed variables; exact if compute_bounds was used) and all
        points found so far

        :param bool use_bigM: big-M formulation of the max-min problem of ORACLE (False:
            SOS1 constraints)
        :param solver: pyomo LP solver of the approximation (support functions of the
            inner and outer approximation; default: gurobi)
        :param int print_lv: verbosity of pyoNearOpt
        :return: pyoNearOpt approximation
        """
        from pyoNearOpt import approximation

        self._check_scaled()
        n = self.n_explore
        points = [self.scale(y) for y in self.records if np.all(np.isfinite(y))]
        upper = self.scale(self.hi)
        X = np.unique(np.clip(np.array(points), 0.0, upper), axis=0)
        return approximation(
            A=np.vstack([np.eye(n), -np.eye(n)]),
            b=np.hstack([upper, np.zeros(n)]),
            X=X,
            name_list=self.names,
            use_bigM=use_bigM,
            print_lv=print_lv,
            lp_solver=solver if solver is not None else pyo.SolverFactory("gurobi"),
        )

    def _check_scaled(self):
        if self.lo is None:
            raise RuntimeError("Call compute_bounds or set_bounds first")

    # -------------------------------------------------------------- callbacks
    def support_function(self, direction):
        """
        Furthest near-optimal point in a direction (scaled space)

        :param direction: np.ndarray of shape (n,)
        :return: z, direction @ z
        """
        self._check_scaled()
        b = self.block
        direction = np.asarray(direction, dtype=float)
        objective = sum(
            float(direction[i] / self.width[i]) * b.var_y[i]
            for i in b.set_explore
            if direction[i] != 0
        )
        y = self._solve(objective, pyo.maximize, kind="support")
        z = self.scale(y)
        return z, float(direction @ z)

    def batch_support_function(self, directions):
        """
        Support function for a batch of directions, solved one after another (for parallel
        solves see dac_offshore.near_optimal_workers.SupportPool)
        """
        results = [self.support_function(direction) for direction in directions]
        points = np.array([r[0] for r in results])
        return points, self.floor_support_values(directions, points, np.array([r[1] for r in results]))

    def floor_support_values(self, directions, points, values):
        """
        Support values of a batch, raised to the largest d @ z of the known near-optimal points
        (inner points and the points of the batch): the true support value cannot be lower, a
        lower value only comes from solver tolerances and would give a cut that removes
        inner points (pyoNearOpt rejects it). Corrections are saved (support_corrections).
        """
        directions = np.atleast_2d(np.asarray(directions, dtype=float))
        known = np.asarray(points, dtype=float)
        if self.approximation is not None and len(self.approximation.X):
            known = np.vstack([np.asarray(self.approximation.X, dtype=float), known])
        floor = (known @ directions.T).max(axis=0)
        values = np.asarray(values, dtype=float)
        corrections = floor - values
        for correction in corrections[corrections > 0]:
            self.support_corrections.append(float(correction))
            log.info(f"Support value raised by {correction:.3e} (scaled) to keep the inner points")
        return np.maximum(values, floor)

    def find_nearest_point(self, trial_point):
        """
        Nearest near-optimal point (l-inf norm) to a trial point (scaled space) and
        a plane separating the trial point from the near-optimal region

        The distance t*(trial) is convex in the trial point and the dual mu of
        delta + z = trial is a subgradient, so for all near-optimal z (t*(z) = 0):
        mu @ z <= mu @ trial - t*

        :param trial_point: np.ndarray of shape (n,)
        :return: z_feas, dist, mu_cut, b_cut, output_flag
        """
        self._check_scaled()
        b = self.block
        trial_point = np.asarray(trial_point, dtype=float)
        for i in b.set_explore:
            b.var_trial[i].setlb(float(trial_point[i]))
            b.var_trial[i].setub(float(trial_point[i]))
            self.solver.update_var(b.var_trial[i])

        y, dist, mu = self._nearest_attempt("nearest")
        fallback = False
        inner_dist, inner_point = self._inner_distance(trial_point)
        tol = 1e-6 + 1e-4 * (inner_dist or 0.0)
        if inner_dist is not None and dist > inner_dist + tol:
            # the inner points are near-optimal, so the distance to the region cannot be
            # larger: the solve is numerically wrong. Re-solve with more robust settings and
            # keep the best attempt
            reported = dist
            for options in NEAREST_RETRY_OPTIONS:
                previous = {name: self.solver.options.get(name) for name in options}
                for name, value in options.items():
                    self.solver.options[name] = value
                try:
                    attempt = self._nearest_attempt(f"nearest retry {options}")
                finally:
                    for name, value in previous.items():
                        if value is None:
                            self.solver.options.pop(name, None)
                        else:
                            self.solver.options[name] = value
                if attempt[1] < dist:
                    y, dist, mu = attempt
                if dist <= inner_dist + tol:
                    break
            fallback = dist > inner_dist + tol
            if fallback:
                # nearest point of the inner hull: a convex combination of near-optimal
                # points, so a near-optimal point at distance inner_dist (the cut is
                # still checked by validate_cuts)
                y, dist = self.unscale(inner_point), inner_dist
            self.nearest_retries.append((reported, inner_dist, dist, bool(fallback)))
            log_msg = (f"Nearest-point solve gave distance {reported}, more than the distance "
                       f"{inner_dist} to the inner approximation; used {dist}"
                       + (" (nearest inner point)" if fallback else " (re-solve)"))
            log.warning(log_msg)
            print(log_msg)
        z_feas = self.scale(y)
        # the sign convention of the duals is checked with mu @ (trial - z) = t*
        # (holds for a subgradient of the l-inf norm at delta = trial - z)
        separation = float(mu @ (trial_point - z_feas))
        if dist > 1e-6:
            if np.isclose(separation, -dist, rtol=1e-3, atol=1e-6):
                mu = -mu
                separation = -separation
            if not np.isclose(separation, dist, rtol=1e-2, atol=1e-5):
                log.warning(
                    f"Dual of the nearest-point problem is not a subgradient: "
                    f"mu @ (trial - z) = {separation}, t* = {dist}"
                )
        b_cut = float(mu @ trial_point - dist)
        if self.validate_cuts and dist > 1e-6:
            # the support function in the direction mu is the tightest valid cut with this
            # normal; the dual cut is only valid if it is not below it
            _, support = self.support_function(mu)
            correction = support - b_cut
            self.cut_corrections.append(float(correction))
            if correction > 1e-9 * max(1.0, abs(b_cut)):
                log_msg = (f"Cut from the duals cuts off part of the region by {correction:.3e} "
                           f"(scaled), moved to the supporting hyperplane")
                log.warning(log_msg)
                print(log_msg)
                b_cut = support
            if mu @ trial_point <= b_cut + 1e-9 * max(1.0, abs(b_cut)):
                # the (corrected) cut does not separate the trial point: cut in the direction
                # from the best known region point to the trial point instead, and add its
                # support point to the inner approximation
                direction = trial_point - z_feas
                z_support, support = self.support_function(direction)
                self.separation_fallbacks.append(float(direction @ trial_point - support))
                if direction @ trial_point > support + 1e-9 * max(1.0, abs(support)):
                    mu, b_cut = direction, support
                if self.approximation is not None:
                    self.approximation.add_point(z_support)
                if fallback:
                    # a new near-optimal point, so that ORACLE does not see the same point again
                    z_feas = z_support
                log_msg = (f"Dual cut does not separate the trial point, cut in the direction "
                           f"trial - z instead (separation {self.separation_fallbacks[-1]:.3e})")
                log.warning(log_msg)
                print(log_msg)
        if (self.validate_cuts and self._last_z is not None and dist > 1e-6
                and np.allclose(self._last_z, z_feas, atol=1e-2, rtol=0)):
            # pyoNearOpt stops if the same point comes back; return the (near-optimal)
            # support point of the cut instead, which is new information for the inner set
            z_support, _ = self.support_function(mu)
            if not np.allclose(self._last_z, z_support, atol=1e-2, rtol=0):
                self.repeated_points += 1
                z_feas = z_support
        self._last_z = z_feas
        return z_feas, dist, mu, b_cut, 0

    def _inner_distance(self, trial_point):
        """l-inf distance of a trial point (scaled) to the convex hull of the inner points"""
        if self.approximation is None or len(self.approximation.X) == 0:
            return None, None
        from scipy.optimize import linprog

        X = np.asarray(self.approximation.X, dtype=float)
        k, n = X.shape
        # variables: lambda (k), s; |trial - X^T lambda| <= s, sum lambda = 1
        c = np.zeros(k + 1)
        c[-1] = 1.0
        A_ub = np.vstack([np.hstack([X.T, -np.ones((n, 1))]), np.hstack([-X.T, -np.ones((n, 1))])])
        b_ub = np.concatenate([trial_point, -trial_point])
        A_eq = np.hstack([np.ones((1, k)), np.zeros((1, 1))])
        res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=[1.0],
                      bounds=[(0, None)] * (k + 1), method="highs")
        if res.status != 0:
            return None, None
        return float(res.fun), res.x[:k] @ X

    def _nearest_attempt(self, kind):
        """Nearest-point solve: exploration variables, distance and duals"""
        b = self.block
        y = self._solve(b.var_t, pyo.minimize, kind=kind)
        dist = max(float(b.var_t.value), 0.0)
        mu = np.array(
            [self.solver.get_linear_constraint_attr(b.const_nearest[i], "Pi") for i in b.set_explore],
            dtype=float,
        )
        return y, dist, mu

    # ---------------------------------------------------------------- solving
    def _solve(self, objective_expr, sense, kind, record=True, load_all=False):
        """
        Solves the model with an objective and records the exploration variables

        :param bool load_all: load the values of all variables, not only the ones of the
            explorer (e.g. to evaluate other expressions at the solution)
        """
        b = self.block
        b.del_component(b.objective)
        b.objective = pyo.Objective(expr=objective_expr, sense=sense)
        self.solver.set_objective(b.objective)

        start = time.time()
        results = self.solver.solve(tee=self.tee, load_solutions=False)
        solve_time = time.time() - start
        termination = results.solver.termination_condition
        if termination != pyo.TerminationCondition.optimal:
            raise RuntimeError(
                f"Near-optimal exploration ({kind}): solver terminated with {termination}"
            )
        self.solver.load_vars() if load_all else self.solver.load_vars(self._load_vars)

        y = np.array([b.var_y[i].value for i in b.set_explore], dtype=float)
        if record:
            self.records.append(y)
            self._save()
        log_msg = f"Near-optimal exploration ({kind}) solved in {round(solve_time)} s"
        print(log_msg)
        log.info(log_msg)
        return y

    # ---------------------------------------------------------------- records
    def records_to_dataframe(self):
        """
        :return: exploration variables (unscaled) of all solves, the first row is the
            optimum
        """
        return pd.DataFrame(self.records, columns=self.names)

    def save(self, save_path=None, approximation=None, tolerance=None, max_min_distance=None):
        """
        Saves the exploration variables of all solves (points.csv) and optionally a
        pyoNearOpt approximation (approximation.npz)

        :param save_path: folder, default: save_path of the explorer
        :param approximation: pyoNearOpt approximation
        :param float tolerance: tolerance of the exploration (saved with the approximation)
        :param float max_min_distance: final max. distance between inner and outer
            approximation (ORACLE), saved with the approximation
        """
        save_path = Path(save_path) if save_path is not None else self.save_path
        if save_path is None:
            raise ValueError("No save path given")
        save_path.mkdir(parents=True, exist_ok=True)
        self.records_to_dataframe().to_csv(save_path / "points.csv", index_label="solve")
        info = {
            "names": self.names,
            "epsilon": self.epsilon,
            "lo": None if self.lo is None else self.lo.tolist(),
            "hi": None if self.hi is None else self.hi.tolist(),
            "cost_optimum": float(self.cost_optimum),
            "cut_corrections": self.cut_corrections,
            "support_corrections": self.support_corrections,
            "nearest_retries": self.nearest_retries,
            "separation_fallbacks": self.separation_fallbacks,
            "repeated_points": self.repeated_points,
            "cost_limit": (float(self.cost_limit) if self.cost_limit_function is None
                           else str(self.cost_limit)),
            **self.info,
        }
        (save_path / "exploration_info.json").write_text(json.dumps(info, indent=2))
        if approximation is not None:
            np.savez(
                save_path / "approximation.npz",
                **self._approximation_arrays(approximation, tolerance, max_min_distance),
            )

    def _approximation_arrays(self, approximation, tolerance, max_min_distance):
        """
        Approximation in the polytope format of the ZEN-garden MGA plugin
        (zen_garden_plugins/mga/polytope_io.py): the cost axis is named
        'net_present_cost', z_star / u_star are the optimum (scaled / unscaled) of the
        other variables, physical = scaled * scale + offset
        """
        arrays = dict(A=approximation.A, b=approximation.b, X=approximation.X)
        names = list(self.names)
        if self.cost_variable is None:
            arrays["name_list"] = np.array(names)
            return arrays
        k = names.index(self.cost_variable)
        names[k] = "net_present_cost"
        others = [i for i in range(self.n_explore) if i != k]
        arrays["name_list"] = np.array(names)
        if self.lo is not None:
            arrays.update(
                z_star=self.scale(self.y_optimum)[others],
                u_star=self.y_optimum[others],
                scale=self.width,
                offset=self.lo,
                bounds_phys=np.column_stack([self.lo, self.hi]),
            )
        arrays.update(
            z_star_phys=self.y_optimum,
            c_star=float(self.cost_optimum),
            epsilon=float(self.epsilon),
            n_initial_rows=2 * self.n_explore,
        )
        if self.units is not None:
            arrays["units"] = np.array([self.units.get(name, "") for name in self.names])
        if tolerance is not None:
            arrays["tolerance"] = float(tolerance)
        if max_min_distance is not None:
            arrays["final_max_min_distance"] = float(max_min_distance)
            if tolerance is not None:
                arrays["converged"] = bool(max_min_distance < tolerance)
        return arrays

    def _save(self):
        # after every solve, so that long runs can be inspected and are not lost
        if self.save_path is not None:
            self.save()
