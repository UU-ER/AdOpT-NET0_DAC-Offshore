"""
Explores the near-optimal space of the DAC scenario around the cost-optimal system
without DAC (No_DAC baseline) with pyoNearOpt (adopt_net0.wrappers.NearOptimalExplorer).

1. Optimum: the baseline design, solved in the DAC model with all components that are
   not in the No_DAC input data (DAC, heat pumps, CO2 storage, CO2 pipeline) fixed to
   size 0. This is the same LP as the baseline run (same objective with storage and
   flow penalties, same typical days), so npv* is the baseline cost. It is compared with the baseline run
   if its Summary.xlsx is found. Results are written as usual.
2. Near-optimal region: the DAC model (components unfixed) with
   - positive emissions <= baseline emissions (as in the emission-target runs)
   - npv <= (1 + epsilon) * npv*
   There is no negative-emission target, negative emissions are explored.
3. Exploration variables (EXPLORATION_VARIABLES, see
   adopt_net0.wrappers.exploration_variables for how to define others):
   - DAC onshore capacity (sum of var_size of DAC_Adsorption_onshore at all nodes)
   - DAC offshore capacity (sum of var_size of DAC_Adsorption_offshore at all nodes)
   - Battery investment cost (sum of annualized var_capex of all batteries)
   - Grid investment cost (sum of annualized var_capex of all electricity networks)
   - Curtailment (annual electricity): generic production (para_production_profile -
     var_generic_production) and RES technologies (capfactor * rated capacity *
     var_size - output)
   - NPV (var_npv, at most (1 + epsilon) * npv*)
   - Negative emissions (var_emissions_neg)
   Existing technologies and networks are included, their var_capex is 0.
   They are scaled to [0, 1] with their range in the near-optimal region (2n solves),
   the tolerance is therefore a fraction of the range of each variable.
4. Exploration with ORACLE (nearest-point problem, guaranteed max. distance between
   inner and outer approximation) or batch_oracle (batches of support-function solves,
   in parallel worker processes; the stopping test is on sampled directions).

With --cap rising (offshore_markup_from_near_optimal_space.md, section 13), the region
is instead explored over a range of capture targets, for re-pricing it afterwards
(dac_offshore.near_optimal_repricing):

1. Reference costs, all var_npv of runs with the same typical days and the same
   penalised objective (_optimize_north_sea_dac), in the same model: C_ref (baseline
   design), and at Q_min, Q_mid, Q_max: C*(Q), C_on(Q) (offshore DAC fixed to 0),
   C_offonly(Q) (onshore DAC fixed to 0, if feasible), S_off,max(Q) and C_offmax(Q)
   (cheapest design with S_off = S_off,max(Q)). Or read from --references_json.
2. epsilon (relative to dC*(Q) = C*(Q) - C_ref) = 1.5 x the largest of
   (C_on - C*) / dC* and (C_offmax - C*) / dC*, unless --epsilon is given.
3. Region: R1 model constraints and positive emissions <= baseline emissions,
   R2 Q_min <= var_emissions_neg <= Q_max, R3 var_npv <= C_ref + (1 + epsilon) * L(Q)
   (dac_offshore.near_optimal_costs.RisingCostCap), start point: the optimum at Q_min.
4. The 6 core axes (EXPLORATION_VARIABLES_RISING): NPV, negative emissions, onshore
   and offshore DAC capacity, CO2 pipeline cost (contribution to var_npv), curtailment.
5. Rule 1 checks: per target, the feasible extremes (cost cap off) and the region
   extremes (cost cap on) of S_off, K_pipe and K_DAC, saved in exploration_info.json
   with the cap definition, the references and the DAC cost coefficients a_on, a_off.

With --cap target, the region is explored at one capture target q (--q_mt):
Q >= q and var_npv <= C_ref + (1 + epsilon) * dC*(q) (dac_offshore.near_optimal_costs.
FlatCostCap). Negative emissions are then not an axis (5 axes). epsilon from
--epsilon or --epsilon_rule: 'on' = 1.5 x (C_on - C*) / dC*, 'on_offmax' = 1.5 x the
larger of that and (C_offmax - C*) / dC*. --queue adds re-pricing questions (xi, pi,
kappa) as support directions before the exploration: the re-priced optimum over the
region in that direction is then an inner point.

Each exploration is a new run Run_<n> in the results folder, documented in runs.csv
there (dac_offshore.runs). The baseline is the run --baseline_run of
main_dac_offshore_run_baseline_emissions.py (default: the latest one with the same
typical days). Results are saved in Run_<n>/<climate year>/DAC, in
near_optimal_eps<epsilon>_<method>:
- points.csv: exploration variables of all solves (unscaled, first row: optimum)
- approximation.npz: inner (X) and outer (A z <= b) approximation (scaled), in the
  polytope format of the ZEN-garden MGA plugin (cost axis 'net_present_cost', optimum
  z_star / u_star, scale and offset)
- exploration_info.json: names, epsilon and range of the variables (for the scaling)
"""
import argparse
import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyomo.environ as pyo
from pyoNearOpt import oracle

from adopt_net0.wrappers import NearOptimalExplorer
from adopt_net0.wrappers import exploration_variables as ev
from dac_offshore.model_api import ModelApi
from dac_offshore import near_optimal_costs as nc
from dac_offshore import runs
from dac_offshore import typical_days as td
from dac_offshore.global_vars import *

log = logging.getLogger(__name__)

SCENARIO = "DAC"
EPSILON = 0.20  # allowed relative cost increase
METHOD = "oracle"  # "oracle" or "batch"
TOLERANCE = 0.05  # fraction of the near-optimal range of each variable
MAX_ITERATIONS = 50
BATCH_SIZE = 4  # batch: directions per iteration (= worker processes)


EXPLORATION_VARIABLES = {
    "DAC onshore capacity": ev.technology("var_size", technologies="DAC_Adsorption_onshore"),
    "DAC offshore capacity": ev.technology("var_size", technologies="DAC_Adsorption_offshore"),
    "Battery investment cost": ev.technology("var_capex", technologies="Storage_Battery*"),
    "Grid investment cost": ev.network("var_capex", networks="electricity*"),
    "Curtailment": ev.node_level("para_production_profile", index="electricity")
    - ev.node_level("var_generic_production", index="electricity")
    + ev.res_curtailment(),
    "NPV": ev.model_level("var_npv"),
    "Negative emissions": ev.model_level("var_emissions_neg"),
}
COST_VARIABLE = "NPV"  # saved as the cost axis 'net_present_cost' in approximation.npz
UNITS = {
    # var_size of DAC is the nominal capture capacity (module of 1 t/yr at 20 C, 43 % RH)
    "DAC onshore capacity": "t/yr",
    "DAC offshore capacity": "t/yr",
    "Battery investment cost": "EUR/yr",
    "Grid investment cost": "EUR/yr",
    "CO2 pipeline cost": "EUR/yr",
    "Curtailment": "MWh/yr",
    # one investment period of one year, var_npv is an annual cost
    "NPV": "EUR/yr",
    "Negative emissions": "t/yr",
}

# --cap rising: the 6 core axes of the re-pricing (spec section 13)
CURTAILMENT = (ev.node_level("para_production_profile", index="electricity")
               - ev.node_level("var_generic_production", index="electricity")
               + ev.res_curtailment())
EXPLORATION_VARIABLES_RISING = {
    "NPV": ev.model_level("var_npv"),
    "Negative emissions": nc.Q_NEG,
    "DAC onshore capacity": nc.S_ON,
    "DAC offshore capacity": nc.S_OFF,
    "CO2 pipeline cost": nc.K_PIPE,
    "Curtailment": CURTAILMENT,
}
# --cap target: one capture target, negative emissions are not an axis
EXPLORATION_VARIABLES_TARGET = {name: term for name, term in EXPLORATION_VARIABLES_RISING.items()
                                if name != "Negative emissions"}
EXPLORATION_TERMS = dict(EXPLORATION_VARIABLES_RISING)  # by name, for the worker processes
COST_AXES = {"cost": "NPV", "Q": "Negative emissions", "S_on": "DAC onshore capacity",
             "S_off": "DAC offshore capacity", "K_pipe": "CO2 pipeline cost", "Cu": "Curtailment"}
EPSILON_FACTOR = 1.5  # epsilon = factor x largest relative gap of C_on, C_offmax (spec section 13)
# --queue default: re-pricing questions solved as support directions before the exploration
QUEUE = [{"xi": 0.5}, {"xi": 0.8}, {"xi": 1.2}, {"xi": 1.5}, {"xi": 2.0},
         {"pi": 0.5}, {"pi": 1.5}, {"kappa": 0.5}, {"kappa": 0.8}]
# rule 1 checks: (name, expression, sense) per target, with and without the cost cap
RULE1_DIRECTIONS = [
    # cheapest design at the target: also an inner point of the slice
    ("C_min", ev.model_level("var_npv"), pyo.minimize),
    ("S_off_min", nc.S_OFF, pyo.minimize),
    ("S_off_max", nc.S_OFF, pyo.maximize),
    ("K_pipe_min", nc.K_PIPE, pyo.minimize),
    ("K_pipe_max", nc.K_PIPE, pyo.maximize),
    ("K_DAC_max", nc.K_DAC, pyo.maximize),
]


def pyo_near_opt_solver(threads):
    # solver of the max-min problem of ORACLE and the support functions of the approximations
    solver = pyo.SolverFactory("gurobi")
    if threads is not None:
        solver.options["Threads"] = threads
    solver.options["TimeLimit"] = 600
    solver.options["MIPGap"] = 0.05
    return solver


def build_model(m_api, typical_days, td_method, extreme_periods):
    """
    Reads the data of the DAC scenario (m_api) with the typical days of the No_DAC
    baseline, as main_dac_offshore_run_emission_target.main
    """
    if not typical_days:
        raise ValueError("Typical days are required (same as for the baseline run)")
    if not m_api.baseline_emissions_path.exists():
        raise FileNotFoundError(f"{m_api.baseline_emissions_path} not found, run the baseline first")

    input_data_path_baseline = ModelApi(test=m_api.test, climate_year=m_api.climate_year,
                                        scenario=BASELINE_SCENARIO[0]).input_data_path
    td.build_model_baseline_days(m_api, td.baseline_technologies(input_data_path_baseline),
                                 typical_days, td_method, extreme_periods)


def baseline_components(cy):
    """(node, technology) and networks of the No_DAC input data, named as in the model"""
    input_data_path = ModelApi(test=TEST, climate_year=cy,
                               scenario=BASELINE_SCENARIO[0]).input_data_path
    networks = set()
    for path in Path(input_data_path).glob("period*/Networks.json"):
        at_period = json.loads(path.read_text())
        networks.update(at_period["new"])
        networks.update(f"{network}_existing" for network in at_period["existing"])
    return td.baseline_technologies(input_data_path), networks


def fix_to_baseline(model, technologies, networks):
    """
    Fixes the sizes of all technologies and network arcs that are not in the baseline
    to 0

    :return: fixed variables
    """
    fixed = []
    for period in model.set_periods:
        b_period = model.periods[period]
        for node in model.set_nodes:
            b_node = b_period.node_blocks[node]
            for tec in b_node.tech_blocks_active:
                var = b_node.tech_blocks_active[tec].var_size
                if (node, tec) not in technologies and isinstance(var, pyo.Var):
                    fixed.append(var)
        for netw in b_period.network_block:
            if netw not in networks:
                b_netw = b_period.network_block[netw]
                fixed.extend(b_netw.arc_block[arc].var_size for arc in b_netw.set_arcs)
    for var in fixed:
        var.fix(0)
    log_msg = f"Baseline design: {len(fixed)} sizes of DAC-only components fixed to 0"
    print(log_msg)
    log.info(log_msg)
    return fixed


def check_baseline_cost(npv, baseline_root, cy):
    """Compares the optimum with the baseline run (latest baseline in Summary.xlsx)"""
    summary_path = baseline_root / str(cy) / BASELINE_SCENARIO[0] / "Summary.xlsx"
    if not summary_path.exists():
        log.warning(f"No baseline results in {summary_path}, baseline cost not checked")
        return
    summary = pd.read_excel(summary_path)
    baselines = summary[summary["case"].astype(str).str.contains("_baseline_")]
    if baselines.empty:
        log.warning(f"No baseline run in {summary_path}, baseline cost not checked")
        return
    baseline_npv = baselines["total_npv"].iloc[-1]
    log_msg = f"Baseline cost: {npv} in the DAC model, {baseline_npv} in the baseline run"
    print(log_msg)
    log.info(log_msg)
    if abs(npv - baseline_npv) > 1e-4 * abs(baseline_npv):
        log.warning("Baseline cost in the DAC model differs from the baseline run")


def explore(explorer, poly_approx, method, tolerance, max_iterations, threads, save_path):
    """
    ORACLE with the nearest-point solves of the explorer, or batch_oracle with the
    support solves of the explorer (one after another; for parallel solves see
    explore_batch)

    :return: final max. distance between inner and outer approximation (ORACLE: certified;
        batch: largest gap of the sampled directions)
    """
    if method == "oracle":
        explorer.approximation = poly_approx  # checks the nearest-point solves
        algo = oracle(
            poly_approx=poly_approx,
            find_nearest_point=explorer.find_nearest_point,
            max_iterations=max_iterations,
            tol=tolerance,
            distance_solver=pyo_near_opt_solver(threads),
            print_lv=1,
        )
        history = algo.refine_approximations()
        history.to_pickle(save_path / "oracle_history.pkl")
        explorer.info.update(stop_reason=algo.stop_reason, converged=bool(algo.converged))
        return float(history["max_min_distance"].dropna().iloc[-1])
    return explore_batch(explorer, poly_approx, explorer.batch_support_function, tolerance,
                         max_iterations, save_path)


def explore_batch(explorer, poly_approx, batch_support_function, tolerance, max_iterations, save_path,
                  batch_size=BATCH_SIZE, n_jobs=4):
    """
    batch_oracle: per iteration batch_size support directions (the largest sampled gap
    and a diverse fill), stopping when the largest gap of the sampled directions is below
    the tolerance (convergence_mode 'gap'). The bounds of the explorer are the
    bounding box, so it is not explored again.

    :return: largest gap of the sampled directions at the end (not a certificate)
    """
    from pyoNearOpt import batch_oracle

    algo = batch_oracle(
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
    _, iterations = algo.explore(max_iterations)
    gaps = [float(g) for g in algo.gap_history if np.isfinite(g)]
    history = {"gap_history": gaps, "max_gap_history": [float(g) for g in algo.max_gap_history],
               "mean_gap_history": [float(g) for g in algo.mean_gap_history], "iterations": len(iterations),
               "batch_sizes": [int(r.get("batch_size_applied", 0)) for r in iterations],
               "sources": [list(r.get("batch_sources", [])) for r in iterations]}
    (save_path / "batch_history.json").write_text(json.dumps(history, indent=2))
    explorer.info.update(stop_reason=algo.stop_reason, converged=bool(algo.converged),
                         iterations=len(iterations))
    return gaps[-1] if gaps else None


def run_exploration(m_api, args, baseline_root, exploration_variables=EXPLORATION_VARIABLES):
    """
    Optimum (baseline design) and near-optimal exploration of the DAC model (m_api, data
    read), results in <run folder of m_api>/<climate year>/DAC

    :param baseline_root: folder of the baseline run (Summary.xlsx for the cost check)
    """
    m_api.define_save_paths()
    m_api.threads = args.threads  # the explorer reads it from the config as well
    m_api.construct_model()
    hub = m_api.model
    model = hub.model[hub.info_solving_algorithms["aggregation_model"]]

    # positive emissions at most the baseline emissions (also for the optimum)
    baseline_emissions_pos = json.loads(m_api.baseline_emissions_path.read_text())[str(args.climate_year)]
    model.const_pos_emission_limit = pyo.Constraint(
        expr=sum(model.periods[p].var_emissions_pos for p in model.set_periods)
        <= baseline_emissions_pos
    )

    # optimum: baseline design (DAC-only components fixed to 0), same objective as the
    # baseline run
    fixed = fix_to_baseline(model, *baseline_components(args.climate_year))
    hub.data.model_config["reporting"]["case_name"]["value"] =         f"{SCENARIO}_baseline_design_cy{args.climate_year}_co2_tax{CO2_PRICE}"
    hub._optimize_cost_penalized()
    for var in fixed:
        var.unfix()
    hub.model.pop("scaled", None)  # not needed anymore, frees memory
    check_baseline_cost(model.var_npv.value, baseline_root, args.climate_year)

    if args.epsilon is None:
        args.epsilon = EPSILON
    save_path = Path(hub.data.model_config["reporting"]["save_path"]["value"]) / (
        f"near_optimal_eps{args.epsilon}_{args.method}"
    )
    log_msg = f"Near-optimal exploration, results in {save_path}"
    print(log_msg)
    log.info(log_msg)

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
    poly_approx = explorer.initial_approximation(solver=pyo_near_opt_solver(args.threads))
    max_min_distance = None
    try:
        max_min_distance = explore(explorer, poly_approx, args.method, args.tolerance,
                                   args.max_iterations, args.threads, save_path)
    finally:
        explorer.save(approximation=poly_approx, tolerance=args.tolerance,
                      max_min_distance=max_min_distance)


# ------------------------------------------------------------------ --cap rising
def dac_sizes(model, technology):
    """var_size of a technology at all nodes and periods"""
    return [
        model.periods[period].node_blocks[node].tech_blocks_active[technology].var_size
        for period in model.set_periods
        for node in model.set_nodes
        if technology in model.periods[period].node_blocks[node].tech_blocks_active
    ]


def set_emission_constraints(model, pos_limit, neg_target):
    """Positive emission limit and negative emission target, as _optimize_north_sea_dac"""
    for name in ("const_pos_emission_limit", "const_neg_emission_limit"):
        if model.find_component(name):
            model.del_component(name)
    model.const_pos_emission_limit = pyo.Constraint(
        expr=sum(model.periods[p].var_emissions_pos for p in model.set_periods) <= pos_limit)
    model.const_neg_emission_limit = pyo.Constraint(expr=model.var_emissions_neg >= neg_target)


def _solution(hub):
    """Main values of the current solution, None if it is not optimal"""
    if hub.solution.solver.termination_condition != pyo.TerminationCondition.optimal:
        return None
    model = nc.model_of(hub)
    objective = pyo.value(model.objective)
    return {
        "npv": model.var_npv.value,
        "objective": objective,
        "penalty": objective - model.var_npv.value,
        "Q": model.var_emissions_neg.value,
        "S_on": pyo.value(nc.S_ON(hub)),
        "S_off": pyo.value(nc.S_OFF(hub)),
        "K_pipe": pyo.value(nc.K_PIPE(hub)),
        "result_folder": str(hub.last_solve_info["result_folder_path"]),
    }


def solve_at_target(hub, pos_limit, q, case_name):
    """
    Minimum penalised cost at negative emissions >= q (as the emission-target runs)

    :return: _solution, None if infeasible
    """
    hub.data.model_config["reporting"]["case_name"]["value"] = case_name
    hub._optimize_north_sea_dac(pos_limit=pos_limit, neg_target=q)
    return _solution(hub)


def solve_objective(hub, expr, sense, case_name):
    """Optimizes any expression with the solver settings of the model hub (e.g. max S_off)"""
    model = nc.model_of(hub)
    hub.data.model_config["reporting"]["case_name"]["value"] = case_name
    hub._delete_objective()
    model.objective = pyo.Objective(expr=expr, sense=sense)
    hub._call_solver()
    if hub.solution.solver.termination_condition != pyo.TerminationCondition.optimal:
        return None
    return pyo.value(expr)


def reference_costs(hub, pos_limit, targets, cy):
    """
    Reference costs at the targets (spec section 13, step 1), all var_npv of the
    penalised objective in this model (same typical days):
    C*(Q), C_on(Q) (offshore DAC = 0), C_offonly(Q) (onshore DAC = 0, None if
    infeasible), S_off,max(Q) and C_offmax(Q) (cheapest design with S_off = S_off,max)

    :return: list of dicts, one per target
    """
    model = nc.model_of(hub)
    references = []
    for q in targets:
        mt = f"{q / 1e6:.3f}Mt_cy{cy}"
        ref = {"Q": q}
        star = solve_at_target(hub, pos_limit, q, f"ref_Cstar_{mt}")
        if star is None:
            raise RuntimeError(f"Target {q} t/yr is infeasible")
        ref.update(C_star=star["npv"], penalty_star=star["penalty"], S_on_star=star["S_on"],
                   S_off_star=star["S_off"], K_pipe_star=star["K_pipe"])

        for name, technology in [("C_on", nc.DAC_OFFSHORE), ("C_offonly", nc.DAC_ONSHORE)]:
            sizes = dac_sizes(model, technology)
            for var in sizes:
                var.fix(0)
            sol = solve_at_target(hub, pos_limit, q, f"ref_{name}_{mt}")
            for var in sizes:
                var.unfix()
            ref[name] = None if sol is None else sol["npv"]
            ref[f"{name}_S_off"] = None if sol is None else sol["S_off"]

        set_emission_constraints(model, pos_limit, q)
        s_off_max = solve_objective(hub, nc.S_OFF(hub), pyo.maximize, f"ref_S_off_max_{mt}")
        model.const_s_off_at_max = pyo.Constraint(expr=nc.S_OFF(hub) >= s_off_max * (1 - 1e-6))
        sol = solve_at_target(hub, pos_limit, q, f"ref_C_offmax_{mt}")
        model.del_component(model.const_s_off_at_max)
        ref.update(S_off_max=s_off_max, C_offmax=None if sol is None else sol["npv"])
        references.append(ref)
        log_msg = f"Reference costs at Q = {q}: {ref}"
        print(log_msg)
        log.info(log_msg)
    return references


def rule1_checks(explorer, hub, targets, directions=RULE1_DIRECTIONS, fix_target=True):
    """
    Feasible extremes (cost cap off) and region extremes (cost cap on) at each fixed
    target (spec section 6, rule 1). The region extremes are near-optimal points and are
    added to the records.

    The target is fixed as var_emissions_neg == q: with the rising cap, a design with
    Q(d) > q may be in the region only because the cap is higher at Q(d), and does not
    bound the cost of the winner at q (rule 1 needs C(d_ext) <= cap(q)).

    With a flat cap (one target, Q >= q in the model) the target is not fixed
    (fix_target=False): every design of the region is then a candidate at q.

    :return: list of dicts (Q, direction, sense, feasible, region, y_feasible, y_region)
    """
    model = explorer.model
    checks = []
    for q in targets:
        if fix_target:
            explorer.add_constraint("const_rule1_target", model.var_emissions_neg == q)
        for name, term, sense in directions:
            expr = term(hub)
            explorer.set_cost_cap(False)
            feasible, y_feasible = explorer.optimize(expr, sense, kind=f"feasible {name} at Q={q}",
                                                     record=False)
            explorer.set_cost_cap(True)
            region, y_region = explorer.optimize(expr, sense, kind=f"region {name} at Q={q}")
            check = {"Q": q, "slice": "Q == q" if fix_target else "Q >= q", "direction": name, "sense": "min" if sense == pyo.minimize else "max",
                     "feasible": feasible, "region": region,
                     "y_feasible": y_feasible.tolist(), "y_region": y_region.tolist()}
            if name != "C_min":
                # cheapest design at the extreme (e.g. d_on, d_offmax of the spec): the inner
                # point that makes re-pricing exact in this direction
                slack = 1e-7 * max(abs(region), 1.0)
                explorer.add_constraint("const_rule1_extreme", expr >= region - slack if sense == pyo.maximize
                                        else expr <= region + slack)
                cost, y_cheapest = explorer.optimize(model.var_npv, pyo.minimize,
                                                     kind=f"region cheapest at {name}, Q={q}")
                explorer.remove_constraint("const_rule1_extreme")
                check.update(region_cheapest_cost=cost, y_region_cheapest=y_cheapest.tolist())
            checks.append(check)
            log_msg = f"Rule 1 at Q = {q}: {name} feasible {feasible}, region {region}"
            print(log_msg)
            log.info(log_msg)
    explorer.remove_constraint("const_rule1_target")
    return checks


def run_exploration_rising(m_api, args, baseline_root, exploration_variables=EXPLORATION_VARIABLES_RISING):
    """
    Exploration over the capture targets Q_min..Q_max with the rising cost cap (--cap
    rising), results in <run folder of m_api>/<climate year>/DAC
    """
    m_api.define_save_paths()
    m_api.threads = args.threads
    m_api.construct_model()
    hub = m_api.model
    model = nc.model_of(hub)
    cy = args.climate_year
    pos_limit = json.loads(m_api.baseline_emissions_path.read_text())[str(cy)]
    q_min, q_max = args.q_min_mt * 1e6, args.q_max_mt * 1e6
    q_mid = (args.q_mid_mt * 1e6) if args.q_mid_mt is not None else (q_min + q_max) / 2
    targets = [q_min, q_mid, q_max]

    if args.references_json:
        references_info = json.loads(Path(args.references_json).read_text())
    else:
        # C_ref: baseline design (DAC-only components fixed to 0), same objective
        model.const_pos_emission_limit = pyo.Constraint(
            expr=sum(model.periods[p].var_emissions_pos for p in model.set_periods) <= pos_limit)
        fixed = fix_to_baseline(model, *baseline_components(cy))
        hub.data.model_config["reporting"]["case_name"]["value"] = f"ref_Cref_cy{cy}"
        hub._optimize_cost_penalized()
        for var in fixed:
            var.unfix()
        check_baseline_cost(model.var_npv.value, baseline_root, cy)
        references_info = {"C_ref": model.var_npv.value, "penalty_ref": pyo.value(model.objective) - model.var_npv.value,
                           "references": reference_costs(hub, pos_limit, targets, cy)}
    c_ref = references_info["C_ref"]
    references = references_info["references"]

    epsilon, ratios = nc.choose_epsilon(c_ref, references, EPSILON_FACTOR)
    if args.epsilon is not None:
        epsilon = args.epsilon
    by_q = {round(ref["Q"]): ref for ref in references}
    cap = nc.RisingCostCap(c_ref, by_q[round(q_min)]["C_star"], by_q[round(q_max)]["C_star"],
                           q_min, q_max, epsilon)
    log_msg = (f"epsilon = {epsilon} (proposed {EPSILON_FACTOR} x max of {ratios}), windows at the targets: "
               f"{[cap.window(ref['Q'], ref['C_star']) for ref in references]}")
    print(log_msg)
    log.info(log_msg)

    # start point: optimum at Q_min, then R2 instead of the fixed target
    solve_at_target(hub, pos_limit, q_min, f"{SCENARIO}_start_Qmin_cy{cy}")
    model.del_component(model.const_neg_emission_limit)
    model.const_q_min = pyo.Constraint(expr=model.var_emissions_neg >= q_min)
    model.const_q_max = pyo.Constraint(expr=model.var_emissions_neg <= q_max)
    hub.model.pop("scaled", None)

    save_path = Path(hub.data.model_config["reporting"]["save_path"]["value"]) / (
        f"near_optimal_rising_eps{round(epsilon, 4)}_{args.method}_tol{args.tolerance}"
    )
    a_on, a_off = nc.dac_cost_coefficients(hub)
    info = {
        "cap": cap.to_dict(),
        "references": references_info,
        "epsilon_ratios": ratios,
        "epsilon_proposed": EPSILON_FACTOR * max(v for r in ratios for k, v in r.items() if k != "Q"),
        "a_on": a_on,
        "a_off": a_off,
        "cost_axes": COST_AXES,
        "units": {name: UNITS.get(name, "") for name in exploration_variables},
        "targets": targets,
        "tolerance": args.tolerance,
        "method": args.method,
        "solver_options": getattr(args, "solver_options", None),
    }
    explorer = NearOptimalExplorer(
        hub,
        exploration_variables,
        epsilon=epsilon,
        save_path=save_path,
        tee=False,
        cost_variable=COST_VARIABLE,
        units=UNITS,
        cost_limit=cap,
        info=info,
        solver_options=json.loads(args.solver_options) if getattr(args, "solver_options", None) else None,
        validate_cuts=getattr(args, "validate_cuts", True),
    )
    explorer.compute_bounds()
    if args.rule1_checks:
        explorer.info["rule1"] = rule1_checks(explorer, hub, targets)
    poly_approx = explorer.initial_approximation(solver=pyo_near_opt_solver(args.threads))
    max_min_distance = None
    start = time.time()
    try:
        max_min_distance = explore(explorer, poly_approx, args.method, args.tolerance,
                                   args.max_iterations, args.threads, save_path)
    finally:
        explorer.info["exploration_time_s"] = time.time() - start
        explorer.info["n_solves"] = len(explorer.records)
        explorer.save(approximation=poly_approx, tolerance=args.tolerance,
                      max_min_distance=max_min_distance)
    return explorer, save_path


def epsilon_at_target(c_ref, ref, rule):
    """
    epsilon at one target: 'on' = EPSILON_FACTOR x (C_on - C*) / dC* (d_on in the region,
    xi > 1); 'on_offmax' also covers d_offmax ((C_offmax - C*) / dC*, xi < 1)
    """
    dc = ref["C_star"] - c_ref
    gaps = {"C_on": (ref["C_on"] - ref["C_star"]) / dc}
    if rule == "on_offmax" and ref.get("C_offmax") is not None:
        gaps["C_offmax"] = (ref["C_offmax"] - ref["C_star"]) / dc
    return EPSILON_FACTOR * max(gaps.values()), gaps


def question_direction(explorer, a_on, a_off, xi=1.0, pi=1.0, kappa=1.0):
    """
    Support direction (scaled space) whose maximiser is the re-priced optimum over the
    region: max d @ z with d = -(w * width), w the re-priced cost on the unscaled axes
    (dac_offshore.near_optimal_repricing.Exploration.weights)
    """
    index = {axis: explorer.names.index(name) for axis, name in COST_AXES.items() if name in explorer.names}
    w = np.zeros(explorer.n_explore)
    w[index["cost"]] = 1.0
    w[index["S_on"]] += (kappa - 1) * a_on
    w[index["S_off"]] += (xi * kappa - 1) * a_off
    w[index["K_pipe"]] += pi - 1
    d = -w * explorer.width
    return d / np.linalg.norm(d)


def seed_questions(poly_approx, batch_support_function, directions, batch_size):
    """Support solves in the question directions (in batches), added as points and cuts"""
    for start in range(0, len(directions), batch_size):
        points, values = batch_support_function(np.array(directions[start:start + batch_size]))
        for d, z, v in zip(directions[start:start + batch_size], points, values):
            poly_approx.add_point(np.asarray(z, dtype=float))
            poly_approx.add_cut(np.asarray(d, dtype=float), float(v))


def run_exploration_target(m_api, args, baseline_root, worker_builder=None, worker_kwargs=None,
                           exploration_variables=EXPLORATION_VARIABLES_TARGET):
    """
    Exploration at one capture target q (--cap target): Q >= q, flat cost cap
    C_ref + (1 + epsilon) dC*(q), 5 axes (without negative emissions). With --method batch
    and --workers > 1 the support solves run in worker processes, each with its own model
    built by worker_builder ("module:function" returning a constructed ModelApi).
    """
    from dac_offshore.near_optimal_workers import SupportPool

    m_api.define_save_paths()
    m_api.threads = args.threads
    m_api.construct_model()
    hub = m_api.model
    model = nc.model_of(hub)
    cy = args.climate_year
    pos_limit = json.loads(m_api.baseline_emissions_path.read_text())[str(cy)]
    q = args.q_mt * 1e6

    if args.references_json:
        references_info = json.loads(Path(args.references_json).read_text())
    else:
        model.const_pos_emission_limit = pyo.Constraint(
            expr=sum(model.periods[p].var_emissions_pos for p in model.set_periods) <= pos_limit)
        fixed = fix_to_baseline(model, *baseline_components(cy))
        hub.data.model_config["reporting"]["case_name"]["value"] = f"ref_Cref_cy{cy}"
        hub._optimize_cost_penalized()
        for var in fixed:
            var.unfix()
        check_baseline_cost(model.var_npv.value, baseline_root, cy)
        references_info = {"C_ref": model.var_npv.value, "penalty_ref": pyo.value(model.objective) - model.var_npv.value,
                           "references": reference_costs(hub, pos_limit, [q], cy)}
    c_ref = references_info["C_ref"]
    ref = min(references_info["references"], key=lambda r: abs(r["Q"] - q))
    if abs(ref["Q"] - q) > 1e-6 * q:
        raise ValueError(f"No reference costs at q = {q} in {args.references_json}")
    epsilon, gaps = epsilon_at_target(c_ref, ref, args.epsilon_rule)
    if args.epsilon is not None:
        epsilon = args.epsilon
    cap = nc.FlatCostCap(c_ref, ref["C_star"], q, epsilon)
    log_msg = f"epsilon = {epsilon} (rule {args.epsilon_rule}: gaps {gaps}), cap {cap.cap()}"
    print(log_msg)
    log.info(log_msg)

    solver_options = json.loads(args.solver_options) if getattr(args, "solver_options", None) else None
    workers = args.workers if args.method == "batch" else 1
    pool = None
    if workers > 1:
        # the workers build their models while the main process solves the start point,
        # the bounds and the rule 1 checks
        setup = {"pos_limit": pos_limit, "q": q, "cap": cap.to_dict(), "names": list(exploration_variables),
                 "cost_optimum": ref["C_star"], "solver_options": solver_options}
        pool = SupportPool(workers, worker_builder, worker_kwargs, setup)

    try:
        start_total = time.time()
        solve_at_target(hub, pos_limit, q, f"{SCENARIO}_start_q{q / 1e6:.3f}Mt_cy{cy}")  # Q >= q stays
        hub.model.pop("scaled", None)
        save_path = Path(hub.data.model_config["reporting"]["save_path"]["value"]) / (
            f"near_optimal_target{q / 1e6:.4f}Mt_eps{round(epsilon, 4)}_{args.method}_tol{args.tolerance}")
        a_on, a_off = nc.dac_cost_coefficients(hub)
        info = {
            "cap": cap.to_dict(), "references": references_info, "epsilon_rule": args.epsilon_rule,
            "epsilon_gaps": gaps, "a_on": a_on, "a_off": a_off,
            "cost_axes": {axis: name for axis, name in COST_AXES.items() if name in exploration_variables},
            "units": {name: UNITS.get(name, "") for name in exploration_variables},
            "targets": [q], "tolerance": args.tolerance, "method": args.method, "workers": workers,
            "batch_size": args.batch_size, "solver_options": getattr(args, "solver_options", None),
        }
        explorer = NearOptimalExplorer(
            hub, exploration_variables, epsilon=epsilon, save_path=save_path, tee=False,
            cost_variable=COST_VARIABLE, units=UNITS, cost_limit=cap, info=info,
            solver_options=solver_options, validate_cuts=args.method == "oracle" and args.validate_cuts,
        )
        start = time.time()
        explorer.compute_bounds()
        if args.rule1_checks:
            explorer.info["rule1"] = rule1_checks(explorer, hub, [q], fix_target=False)
        explorer.info["setup_time_s"] = time.time() - start
        poly_approx = explorer.initial_approximation(solver=pyo_near_opt_solver(args.threads))
        explorer.approximation = poly_approx  # floor of the support values (and ORACLE checks)

        batch_support_function = explorer.batch_support_function
        if pool is not None:
            pool.attach(explorer)
            batch_support_function = pool.batch_support_function
        max_min_distance = None
        start = time.time()
        try:
            queue = QUEUE if args.queue == "default" else (json.loads(args.queue) if args.queue else [])
            if queue:
                directions = [question_direction(explorer, a_on, a_off, **question) for question in queue]
                seed_questions(poly_approx, batch_support_function, directions, args.batch_size)
                explorer.info["queue"] = queue
                explorer.info["queue_time_s"] = time.time() - start
            if args.method == "oracle":
                max_min_distance = explore(explorer, poly_approx, "oracle", args.tolerance, args.max_iterations,
                                           args.threads, save_path)
            else:
                max_min_distance = explore_batch(explorer, poly_approx, batch_support_function, args.tolerance,
                                                 args.max_iterations, save_path, batch_size=args.batch_size)
        finally:
            explorer.info["exploration_time_s"] = time.time() - start
            explorer.info["total_time_s"] = time.time() - start_total
            explorer.info["n_solves"] = len(explorer.records)
            if pool is not None:
                explorer.info["batch_wall_times_s"] = pool.batch_times
                explorer.info["support_solve_times_s"] = pool.solve_times
            explorer.info["final_gap"] = max_min_distance
            explorer.save(approximation=poly_approx, tolerance=args.tolerance, max_min_distance=max_min_distance)
    finally:
        if pool is not None:
            pool.close()
    return explorer, save_path


def build_worker_model(run_root, climate_year, baseline_root, typical_days, td_method, extreme_periods, threads):
    """Model of a worker process for the full model (as main): a constructed ModelApi"""
    m_api = ModelApi(test=TEST, run_root=Path(run_root), climate_year=climate_year, scenario=SCENARIO,
                     baseline_root=Path(baseline_root))
    build_model(m_api, typical_days, td_method, extreme_periods)
    m_api.define_save_paths()
    m_api.threads = threads
    m_api.construct_model()
    return m_api


def run_settings(args, exploration_variables=EXPLORATION_VARIABLES, **settings):
    """Settings of the run in runs.csv"""
    return runs.run_settings(args, scenario=SCENARIO, exploration_variables=list(exploration_variables),
                             **settings)


def main(args):
    if args.cap == "rising" and (args.q_min_mt is None or args.q_max_mt is None):
        raise ValueError("--cap rising needs --q_min_mt and --q_max_mt")
    if args.cap == "target" and args.q_mt is None:
        raise ValueError("--cap target needs --q_mt")
    if args.cap == "fixed" and args.method == "batch":
        raise ValueError("--method batch needs --cap rising or target")
    if args.cap == "fixed" and args.epsilon is None:
        args.epsilon = EPSILON  # documented in runs.csv
    # baseline run with the same typical days (main_dac_offshore_run_baseline_emissions.py)
    baseline_root = runs.find_baseline_run(SAVE_PATHS[args.run_on], args.baseline_run, args.typical_days,
                                           args.td_method, args.extreme_periods)
    exploration_variables = {"rising": EXPLORATION_VARIABLES_RISING, "target": EXPLORATION_VARIABLES_TARGET}.get(
        args.cap, EXPLORATION_VARIABLES)
    run_root = runs.job_run(SAVE_PATHS[args.run_on], run_settings(
        args, exploration_variables, baseline_run=baseline_root.name), args.run)
    m_api = ModelApi(test=TEST, run_root=run_root, climate_year=args.climate_year, scenario=SCENARIO,
                     baseline_root=baseline_root)
    build_model(m_api, args.typical_days, args.td_method, args.extreme_periods)
    td.check_baseline_sequence(m_api, baseline_root)
    if args.cap == "rising":
        run_exploration_rising(m_api, args, baseline_root)
    elif args.cap == "target":
        worker_kwargs = dict(run_root=str(Path(run_root) / "workers"), climate_year=args.climate_year,
                             baseline_root=str(baseline_root), typical_days=args.typical_days,
                             td_method=args.td_method, extreme_periods=args.extreme_periods,
                             threads=args.worker_threads)
        run_exploration_target(m_api, args, baseline_root, worker_builder="main_dac_offshore_explore_near_optimal:build_worker_model",
                               worker_kwargs=worker_kwargs)
    else:
        run_exploration(m_api, args, baseline_root)


def add_arguments(parser, typical_days=1, extreme_periods=True):
    parser.add_argument("--run_on", type=str, default="local", choices=["local", "euler"])
    parser.add_argument("--climate_year", type=int, default=CLIMATE_YEARS[0])
    parser.add_argument("--cap", type=str, default="fixed", choices=["fixed", "rising", "target"],
                        help="fixed: npv <= (1 + epsilon) npv* around the No_DAC design (old runs); "
                             "rising: rising cost cap over Q_min..Q_max (re-pricing, spec section 13); "
                             "target: one capture target --q_mt, flat cap C_ref + (1 + epsilon) dC*(q)")
    parser.add_argument("--q_mt", type=float, default=None, help="target: capture target, Mt/yr")
    parser.add_argument("--epsilon_rule", type=str, default="on", choices=["on", "on_offmax"],
                        help="target: epsilon from the all-onshore design only, or also from d_offmax")
    parser.add_argument("--queue", type=str, default=None,
                        help="target: re-pricing questions as support directions before the exploration, "
                             'json list of {"xi", "pi", "kappa"}, or "default" for QUEUE')
    parser.add_argument("--workers", type=int, default=BATCH_SIZE,
                        help="target, batch: worker processes for the support solves (1: in this process)")
    parser.add_argument("--worker_threads", type=int, default=2, help="gurobi threads per worker")
    parser.add_argument("--batch_size", type=int, default=BATCH_SIZE, help="batch: directions per iteration")
    parser.add_argument("--epsilon", type=float, default=None,
                        help=f"fixed: relative to npv* (default {EPSILON}); rising: relative to the "
                             f"DAC-related cost increase dC*(Q) (default: {EPSILON_FACTOR} x the largest "
                             f"relative gap of C_on and C_offmax)")
    parser.add_argument("--q_min_mt", type=float, default=None, help="rising: lowest capture target, Mt/yr")
    parser.add_argument("--q_max_mt", type=float, default=None, help="rising: highest capture target, Mt/yr")
    parser.add_argument("--q_mid_mt", type=float, default=None,
                        help="rising: target in between for the references and checks (default: middle)")
    parser.add_argument("--references_json", type=str, default=None,
                        help="rising: reference costs (C_ref and per target C_star, C_on, C_offmax, ...) "
                             "instead of solving them, format of 'references' in exploration_info.json")
    parser.add_argument("--solver_options", type=str, default=None,
                        help='rising: gurobi options of the explorer as json, e.g. {"Crossover": -1} '
                             "(exact duals for the ORACLE cuts)")
    parser.add_argument("--validate_cuts", action=argparse.BooleanOptionalAction, default=True,
                        help="rising: check every ORACLE cut with a support-function solve (one more solve "
                             "per iteration)")
    parser.add_argument("--rule1_checks", action=argparse.BooleanOptionalAction, default=True,
                        help="rising: feasible and region extremes per target (2 x 5 solves per target)")
    parser.add_argument("--method", type=str, default=METHOD, choices=["oracle", "batch"])
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    parser.add_argument("--max_iterations", type=int, default=MAX_ITERATIONS)
    parser.add_argument("--threads", type=int, default=THREADS, help="default: THREADS in global_vars")
    td.add_arguments(parser, typical_days, extreme_periods)  # must be the same as for the baseline run


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    parser = argparse.ArgumentParser()
    add_arguments(parser)
    runs.add_run_arguments(parser, baseline=True)
    main(parser.parse_args())
