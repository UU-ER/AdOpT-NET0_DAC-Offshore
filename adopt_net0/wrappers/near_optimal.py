"""
Near-optimal exploration of an AdOpT model with pyoNearOpt
(https://github.com/evrenmturan/near_optimal_tools).

The explorer works on a model that is constructed and, usually, solved to optimality
(e.g. with :func:`~adopt_net0.modelhub.ModelHub._optimize_north_sea_dac`), so that all
constraints of that run (e.g. emission limits) stay active. It

- adds a block ``near_optimal`` to the model with the exploration variables y_i
  (linear aggregates of the model, see :mod:`~adopt_net0.wrappers.exploration_variables`)
  and the cost limit, which defines the near-optimal region:

  - var_npv <= f* + epsilon * abs(f*), with f* the optimal var_npv (default), or
  - var_npv <= cost_limit(model), any linear expression (e.g. a cost cap that rises with
    the negative emissions),

- computes the range [lo_i, hi_i] of each exploration variable in the region (2n solves)
  and scales the variables to z_i = (y_i - lo_i) / (hi_i - lo_i). The region then lies
  in the unit box and tolerances are fractions of the range of each variable,
- provides the callbacks of pyoNearOpt:

  - :meth:`support_function` and :meth:`batch_support_function`: furthest point of the
    region in a direction (support-function methods, e.g. batch_oracle),
  - :meth:`find_nearest_point`: nearest point of the region to a trial point and a
    separating cut (ORACLE).

The model is solved with its own gurobi_persistent instance: changing the objective or
the trial point does not rebuild the model. Results are not written with
ModelHub.write_results; the exploration variables of every solve are recorded and saved
with :meth:`save`.

The region must be convex, i.e. the model must be an LP (no integer variables or
disjunctions). This is checked when the explorer is created.

Numerical safeguards (in :mod:`~adopt_net0.wrappers.near_optimal_utilities`, counted in
:attr:`NearOptimalExplorer.diagnostics` and saved in exploration_info.json):

- support values below a known region point are raised to it,
- with ``validate_cuts`` (ORACLE): nearest-point solves are checked against the inner
  approximation, cuts from the duals are moved to the supporting hyperplane, a cut in the
  direction trial - z is used if the dual cut does not separate, and a repeated nearest
  point is replaced by a new support point.
"""

import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyomo.environ as pyo

from ..utilities import get_gurobi_parameters
from . import near_optimal_utilities as utils

log = logging.getLogger(__name__)


class NearOptimalExplorer:
    """
    Explores the near-optimal space of an AdOpT model with pyoNearOpt

    :param model_hub: ModelHub, constructed (and usually solved to optimality)
    :param dict exploration_variables: name -> exploration variable, as
        :class:`~adopt_net0.wrappers.exploration_variables.Term` (or any function
        model_hub -> linear pyomo expression)
    :param float epsilon: allowed relative cost increase (e.g. 0.05)
    :param float cost_optimum: optimal var_npv, default: value of var_npv in the model
    :param dict solver_options: gurobi options overwriting the ones of the config
    :param save_path: folder to save the records to after every solve, default: none
    :param bool tee: print the solver output
    :param float fixed_tol: an exploration variable with a smaller range in the region
        (absolute, or below 1e-6 relative) is considered fixed and is not scaled
    :param str cost_variable: name of the exploration variable that is var_npv, saved as
        the cost axis 'net_present_cost' in approximation.npz
    :param dict units: name -> unit of the exploration variables, saved in
        approximation.npz
    :param cost_limit: function model -> linear pyomo expression; the cost limit is then
        var_npv <= cost_limit(model) instead of var_npv <= f* + epsilon * abs(f*)
        (epsilon is then only saved)
    :param dict info: further information saved in exploration_info.json (e.g. the
        definition of cost_limit), must be JSON serializable
    :param bool validate_cuts: apply the ORACLE safeguards of find_nearest_point (cuts
        from inexact duals are otherwise invalid)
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
        self.model = model_hub.model[
            model_hub.info_solving_algorithms["aggregation_model"]
        ]
        self.names = list(exploration_variables.keys())
        self.n_explore = len(self.names)
        self.epsilon = epsilon
        self.save_path = Path(save_path) if save_path is not None else None
        self.tee = tee
        self.fixed_tol = fixed_tol
        self.validate_cuts = validate_cuts
        self.units = units
        self.info = dict(info or {})

        if cost_variable is not None and cost_variable not in self.names:
            raise ValueError(
                f"Cost variable {cost_variable} is not an exploration variable"
            )
        self.cost_variable = cost_variable

        utils.check_lp(self.model)

        # Cost limit
        if cost_optimum is None:
            cost_optimum = self.model.var_npv.value
            if cost_optimum is None:
                raise ValueError(
                    "Model is not solved, solve it first or pass cost_optimum"
                )
        self.cost_optimum = cost_optimum
        self.cost_limit_function = cost_limit
        if cost_limit is None:
            self.cost_limit = cost_optimum + epsilon * abs(cost_optimum)
        else:
            self.cost_limit = cost_limit(self.model)

        # Exploration variables at the optimum (NaN without a solution, e.g. in a worker
        # process that only solves support functions)
        self.expressions = [term(model_hub) for term in exploration_variables.values()]
        for name, term in exploration_variables.items():
            log.info(f"Exploration variable {name}: {term}")
        values = [pyo.value(expr, exception=False) for expr in self.expressions]
        self.y_optimum = np.array(
            [np.nan if value is None else value for value in values], dtype=float
        )

        # Scaling, set by compute_bounds or set_bounds
        self.lo = None
        self.hi = None
        self.width = None

        # Exploration variables of all solves (unscaled), starting with the optimum
        self.records = [self.y_optimum]

        # pyoNearOpt approximation, set by the caller: its points are known region points
        # (used by floor_support_values and the safeguards of find_nearest_point)
        self.approximation = None
        self.diagnostics = {
            "cut_corrections": [],  # correction of the right-hand side of dual cuts
            "support_corrections": [],  # support values raised to known region points
            "nearest_retries": [],  # (reported, inner-hull, used distance, fallback)
            "separation_fallbacks": [],  # separation of the cuts in direction trial - z
            "repeated_points": 0,  # nearest points replaced because they repeated
        }
        self._last_nearest_point = None

        # The objectives of the model are replaced by the ones of the explorer
        for objective in self.model.component_data_objects(pyo.Objective, active=True):
            objective.deactivate()

        self._construct_block()
        self._define_solver(solver_options)

    # ------------------------------------------------------------------ setup
    def _construct_block(self):
        """
        Adds the block near_optimal to the model:

        - var_explore[i] == exploration variable i (unscaled)
        - const_cost_limit: var_npv <= cost limit
        - the nearest-point problem of ORACLE: min var_distance with
          -var_distance <= var_deviation[i] <= var_distance and (once the scaling is
          known) var_deviation[i] = trial point[i] - z[i]
        """
        model = self.model
        if model.find_component("near_optimal"):
            model.del_component(model.near_optimal)
        b = model.near_optimal = pyo.Block()
        b.set_explore = pyo.RangeSet(0, self.n_explore - 1)

        # Exploration variables
        b.var_explore = pyo.Var(b.set_explore)

        def init_explore(const, i):
            return b.var_explore[i] == self.expressions[i]

        b.const_explore = pyo.Constraint(b.set_explore, rule=init_explore)

        # Cost limit (before set_instance, so that the persistent solver has it)
        b.const_cost_limit = pyo.Constraint(expr=model.var_npv <= self.cost_limit)
        self.cost_cap_active = True

        # Nearest-point problem (l-inf distance)
        b.var_distance = pyo.Var(within=pyo.NonNegativeReals)
        b.var_deviation = pyo.Var(b.set_explore)

        def init_distance_upper(const, i):
            return b.var_deviation[i] <= b.var_distance

        def init_distance_lower(const, i):
            return -b.var_deviation[i] <= b.var_distance

        b.const_distance_upper = pyo.Constraint(b.set_explore, rule=init_distance_upper)
        b.const_distance_lower = pyo.Constraint(b.set_explore, rule=init_distance_lower)

        b.objective = pyo.Objective(expr=model.var_npv)

        self.block = b
        self._explorer_vars = (
            [b.var_explore[i] for i in b.set_explore]
            + [b.var_deviation[i] for i in b.set_explore]
            + [b.var_distance]
        )

    def _construct_trial_point_constraints(self):
        """
        Nearest-point problem: var_deviation[i] + z[i] == trial point[i], written as
        var_deviation[i] + y[i] / width[i] - var_trial_point[i] == lo[i] / width[i]

        The trial point is a variable with lb = ub (the persistent solver does not update
        mutable parameters or fixed variables in constraints). The dual of the constraint
        is then d distance* / d trial point[i].
        """
        b = self.block
        if b.find_component("const_trial_point"):
            for i in b.set_explore:
                self.solver.remove_constraint(b.const_trial_point[i])
            b.del_component(b.const_trial_point)
        if not b.find_component("var_trial_point"):
            b.var_trial_point = pyo.Var(b.set_explore, bounds=(0, 0))
            for i in b.set_explore:
                self.solver.add_var(b.var_trial_point[i])

        def init_trial_point(const, i):
            return b.var_deviation[i] + b.var_explore[i] / float(
                self.width[i]
            ) - b.var_trial_point[i] == float(self.lo[i] / self.width[i])

        b.const_trial_point = pyo.Constraint(b.set_explore, rule=init_trial_point)
        for i in b.set_explore:
            self.solver.add_constraint(b.const_trial_point[i])

    def _define_solver(self, solver_options):
        """
        gurobi_persistent with the solver options of the config and solver_options.
        Barrier without crossover gives inexact duals on large unscaled models, so
        ORACLE cuts should be validated (validate_cuts) or crossover switched on.
        """
        solveroptions = json.loads(
            json.dumps(self.model_hub.data.model_config["solveroptions"], default=str)
        )
        solveroptions["solver"]["value"] = "gurobi_persistent"
        self.solver = get_gurobi_parameters(solveroptions)
        for option, value in (solver_options or {}).items():
            self.solver.options[option] = value

        utils.report("Near-optimal exploration: passing model to gurobi_persistent")
        start = time.time()
        self.solver.set_instance(self.model)
        utils.report(
            f"Model passed to gurobi_persistent in {round(time.time() - start)} s"
        )

    def set_optimum(self, cost_optimum, y):
        """
        Sets the optimum (e.g. solved by the explorer on a model that was not solved
        before): the first record and the optimum saved with the approximation

        :param float cost_optimum: optimal var_npv
        :param y: exploration variables at the optimum (unscaled)
        """
        self.cost_optimum = float(cost_optimum)
        self.y_optimum = np.asarray(y, dtype=float)
        self.records[0] = self.y_optimum
        if self.save_path is not None:
            self.save()

    # ----------------------------------------------------------------- region
    def set_cost_cap(self, active: bool):
        """
        Switches the cost limit on or off (in the persistent solver), e.g. to compute
        extremes of the feasible set without it

        :param bool active: cost limit on (near-optimal region) or off (feasible set)
        """
        if active == self.cost_cap_active:
            return
        constraint = self.block.const_cost_limit
        if active:
            constraint.activate()
            self.solver.add_constraint(constraint)
        else:
            self.solver.remove_constraint(constraint)
            constraint.deactivate()
        self.cost_cap_active = active

    def add_constraint(self, name: str, expr):
        """
        Adds a constraint to the explorer block and the persistent solver (replaces a
        constraint of the same name)

        :param str name: name of the constraint in the block
        :param expr: pyomo relational expression
        """
        self.remove_constraint(name)
        self.block.add_component(name, pyo.Constraint(expr=expr))
        self.solver.add_constraint(self.block.component(name))

    def remove_constraint(self, name: str):
        """
        Removes a constraint added with :meth:`add_constraint` (if it exists)

        :param str name: name of the constraint in the block
        """
        constraint = self.block.component(name)
        if constraint is not None:
            self.solver.remove_constraint(constraint)
            self.block.del_component(constraint)

    # ---------------------------------------------------------------- scaling
    def compute_bounds(self, lower=None, upper=None):
        """
        Computes the range of each exploration variable in the near-optimal region (min
        and max of each variable) and sets the scaling

        Known bounds are not solved: lower / upper give a value per exploration variable
        (name -> value). A known bound must contain the region (e.g. 0 for a nonnegative
        variable, the cost cap for the cost); if it is not tight, the box is only larger.

        :param dict lower: name -> known lower bound
        :param dict upper: name -> known upper bound
        :return: lo, hi (unscaled)
        """
        lower, upper = lower or {}, upper or {}
        b = self.block
        lo = np.zeros(self.n_explore)
        hi = np.zeros(self.n_explore)
        for i, name in enumerate(self.names):
            if name in lower:
                lo[i] = lower[name]
            else:
                lo[i] = self._solve(b.var_explore[i], pyo.minimize, kind="bound_min")[i]
            if name in upper:
                hi[i] = upper[name]
            else:
                hi[i] = self._solve(b.var_explore[i], pyo.maximize, kind="bound_max")[i]
            print(f"Near-optimal range: {name} in [{lo[i]}, {hi[i]}]")
        self.set_bounds(lo, hi)
        return lo, hi

    def set_bounds(self, lo, hi):
        """
        Sets the range of the exploration variables, used to scale them to [0, 1]

        A range within the solver tolerances is noise: such a variable is not scaled
        (width 1), otherwise the exploration would chase the noise.

        :param lo: lower bounds (unscaled)
        :param hi: upper bounds (unscaled)
        """
        self.lo = np.asarray(lo, dtype=float)
        self.hi = np.asarray(hi, dtype=float)
        width = self.hi - self.lo
        is_fixed = width <= np.maximum(self.fixed_tol, 1e-6 * np.abs(self.hi))
        for name, w in zip(np.array(self.names)[is_fixed], width[is_fixed]):
            log.warning(
                f"{name} has the same value in the whole near-optimal region "
                f"(range {w}), it is not scaled"
            )
        self.width = np.where(is_fixed, 1.0, width)
        self._construct_trial_point_constraints()

    def scale(self, y):
        """
        Scaled exploration variables z = (y - lo) / (hi - lo)
        """
        return (np.asarray(y, dtype=float) - self.lo) / self.width

    def unscale(self, z):
        """
        Unscaled exploration variables y = lo + z * (hi - lo)
        """
        return self.lo + np.asarray(z, dtype=float) * self.width

    def _check_scaled(self):
        if self.lo is None:
            raise RuntimeError("Call compute_bounds or set_bounds first")

    def initial_approximation(self, use_bigM=False, solver=None, print_lv=1):
        """
        Initial approximation for pyoNearOpt: the box of the scaled bounds (the unit box,
        [0, range] for fixed variables; exact if compute_bounds was used) and all points
        found so far

        :param bool use_bigM: big-M formulation of the max-min problem of ORACLE (False:
            SOS1 constraints)
        :param solver: pyomo LP solver of the approximation (support functions of the
            inner and outer approximation), default: gurobi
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

    # -------------------------------------------------------------- callbacks
    def optimize(self, objective_expr, sense=pyo.minimize, kind="custom", record=True):
        """
        Optimizes any linear expression of the model in the near-optimal region (or in
        the feasible set if the cost limit is switched off)

        :param objective_expr: linear pyomo expression
        :param sense: pyo.minimize or pyo.maximize
        :param str kind: shown in logs
        :param bool record: add the exploration variables to the records (points of the
            initial approximation and points.csv); not for points outside the region
        :return: value of the objective, exploration variables (unscaled)
        """
        if record and not self.cost_cap_active:
            raise ValueError(
                "Points without the cost limit are not near-optimal, use record=False"
            )
        y = self._solve(objective_expr, sense, kind, record=record, load_all=True)
        return pyo.value(objective_expr), y

    def support_function(self, direction):
        """
        Furthest point of the near-optimal region in a direction (scaled space)

        :param direction: np.ndarray of shape (n,)
        :return: z, direction @ z
        """
        self._check_scaled()
        b = self.block
        direction = np.asarray(direction, dtype=float)
        objective = sum(
            float(direction[i] / self.width[i]) * b.var_explore[i]
            for i in b.set_explore
            if direction[i] != 0
        )
        y = self._solve(objective, pyo.maximize, kind="support")
        z = self.scale(y)
        return z, float(direction @ z)

    def batch_support_function(self, directions):
        """
        Support function for a batch of directions, solved one after another (for
        parallel solves see dac_offshore.near_optimal.workers.SupportPool)

        :param directions: np.ndarray of shape (k, n)
        :return: points (k, n), support values (k,)
        """
        results = [self.support_function(direction) for direction in directions]
        points = np.array([z for z, _ in results])
        values = np.array([value for _, value in results])
        return points, self.floor_support_values(directions, points, values)

    def floor_support_values(self, directions, points, values):
        """
        Raises the support values of a batch to the largest d @ z of the known region
        points (the approximation's inner points and the points of the batch). A lower
        value would give a cut that removes known region points, which pyoNearOpt
        rejects.

        :param directions: np.ndarray of shape (k, n)
        :param points: support points of the batch, shape (k, n)
        :param values: support values of the batch, shape (k,)
        :return: corrected support values
        """
        known_points = np.asarray(points, dtype=float)
        if self.approximation is not None and len(self.approximation.X):
            known_points = np.vstack([self.approximation.X, known_points])
        values, corrections = utils.floor_support_values(
            directions, values, known_points
        )
        for correction in corrections[corrections > 0]:
            self.diagnostics["support_corrections"].append(float(correction))
            log.info(f"Support value raised by {correction:.3e} (scaled)")
        return values

    def find_nearest_point(self, trial_point):
        """
        Nearest point of the near-optimal region (l-inf norm) to a trial point (scaled
        space) and a cut separating the trial point from the region (ORACLE)

        The distance d*(trial) is convex in the trial point and the dual mu of
        const_trial_point is a subgradient, so mu @ z <= mu @ trial - d* holds for every
        z in the region (d*(z) = 0). With validate_cuts, the safeguards of
        near_optimal_utilities are applied.

        :param trial_point: np.ndarray of shape (n,)
        :return: z (nearest point), distance, normal and right-hand side of the cut,
            output flag (0)
        """
        self._check_scaled()
        trial_point = np.asarray(trial_point, dtype=float)
        self._set_trial_point(trial_point)

        if self.validate_cuts:
            y, distance, normal, on_inner_hull = utils.checked_nearest_point(
                self, trial_point
            )
        else:
            y, distance, normal = self._solve_nearest_point("nearest")
            on_inner_hull = False
        z = self.scale(y)
        normal = utils.orient_cut_normal(normal, trial_point, z, distance)
        rhs = float(normal @ trial_point - distance)

        if self.validate_cuts and distance > utils.ZERO_DISTANCE:
            rhs = utils.validated_cut(self, normal, rhs)
            if not utils.is_above(normal @ trial_point, rhs):
                normal, rhs, z_support = utils.separating_cut(
                    self, trial_point, z, normal, rhs
                )
                if on_inner_hull:
                    # a new region point, so that ORACLE does not see the same point again
                    z = z_support
            z = utils.replace_repeated_point(self, z, normal, self._last_nearest_point)

        self._last_nearest_point = z
        return z, distance, normal, rhs, 0

    def _set_trial_point(self, trial_point):
        b = self.block
        for i in b.set_explore:
            b.var_trial_point[i].setlb(float(trial_point[i]))
            b.var_trial_point[i].setub(float(trial_point[i]))
            self.solver.update_var(b.var_trial_point[i])

    def _solve_nearest_point(self, kind):
        """
        Solves the nearest-point problem

        :return: exploration variables (unscaled), distance, duals of const_trial_point
        """
        b = self.block
        y = self._solve(b.var_distance, pyo.minimize, kind=kind)
        distance = max(float(b.var_distance.value), 0.0)
        duals = np.array(
            [
                self.solver.get_linear_constraint_attr(b.const_trial_point[i], "Pi")
                for i in b.set_explore
            ],
            dtype=float,
        )
        return y, distance, duals

    # ---------------------------------------------------------------- solving
    def _solve(self, objective_expr, sense, kind, record=True, load_all=False):
        """
        Solves the model with an objective and records the exploration variables

        :param objective_expr: linear pyomo expression
        :param sense: pyo.minimize or pyo.maximize
        :param str kind: shown in logs and errors
        :param bool record: add the exploration variables to the records
        :param bool load_all: load the values of all variables, not only the ones of the
            explorer (e.g. to evaluate other expressions at the solution)
        :return: exploration variables (unscaled)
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
        if load_all:
            self.solver.load_vars()
        else:
            self.solver.load_vars(self._explorer_vars)

        y = np.array([b.var_explore[i].value for i in b.set_explore], dtype=float)
        if record:
            self.record(y)
        utils.report(
            f"Near-optimal exploration ({kind}) solved in {round(solve_time)} s"
        )
        return y

    # ---------------------------------------------------------------- results
    def record(self, y):
        """
        Adds a region point (unscaled exploration variables) to the records and saves
        them, so that long runs can be inspected and are not lost

        :param y: exploration variables (unscaled), e.g. of a solve in a worker process
        """
        self.records.append(np.asarray(y, dtype=float))
        if self.save_path is not None:
            self.save()

    def save(
        self, save_path=None, approximation=None, tolerance=None, max_min_distance=None
    ):
        """
        Saves the exploration variables of all solves (points.csv, the first row is the
        optimum), the information of the exploration (exploration_info.json) and
        optionally a pyoNearOpt approximation (approximation.npz)

        :param save_path: folder, default: save_path of the explorer
        :param approximation: pyoNearOpt approximation
        :param float tolerance: tolerance of the exploration (saved with the
            approximation)
        :param float max_min_distance: final max. distance between inner and outer
            approximation, saved with the approximation
        """
        save_path = Path(save_path) if save_path is not None else self.save_path
        if save_path is None:
            raise ValueError("No save path given")
        save_path.mkdir(parents=True, exist_ok=True)

        points = pd.DataFrame(self.records, columns=self.names)
        points.to_csv(save_path / "points.csv", index_label="solve")

        if self.cost_limit_function is None:
            cost_limit = float(self.cost_limit)
        else:
            cost_limit = str(self.cost_limit)
        info = {
            "names": self.names,
            "epsilon": self.epsilon,
            "lo": None if self.lo is None else self.lo.tolist(),
            "hi": None if self.hi is None else self.hi.tolist(),
            "cost_optimum": float(self.cost_optimum),
            **self.diagnostics,
            "cost_limit": cost_limit,
            **self.info,
        }
        (save_path / "exploration_info.json").write_text(json.dumps(info, indent=2))

        if approximation is not None:
            arrays = utils.approximation_arrays(
                self, approximation, tolerance, max_min_distance
            )
            np.savez(save_path / "approximation.npz", **arrays)
