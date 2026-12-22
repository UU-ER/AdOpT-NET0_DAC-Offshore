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
   inner and outer approximation) or the probabilistic method (support function).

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
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo
from pyoNearOpt import oracle, prob_direction_explore

from adopt_net0.wrappers import NearOptimalExplorer
from adopt_net0.wrappers import exploration_variables as ev
from dac_offshore.model_api import ModelApi
from dac_offshore import runs
from dac_offshore import typical_days as td
from dac_offshore.global_vars import *

log = logging.getLogger(__name__)

SCENARIO = "DAC"
EPSILON = 0.20  # allowed relative cost increase
METHOD = "oracle"  # "oracle" or "probabilistic"
TOLERANCE = 0.05  # fraction of the near-optimal range of each variable
MAX_ITERATIONS = 50
TOLERANCE_PROB = 0.9  # probabilistic method: fraction of well-approximated directions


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
    "DAC onshore capacity": "MW",
    "DAC offshore capacity": "MW",
    "Battery investment cost": "EUR",
    "Grid investment cost": "EUR",
    "Curtailment": "MWh",
    "NPV": "EUR",
    "Negative emissions": "t",
}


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
    :return: final max. distance between inner and outer approximation (ORACLE),
        None for the probabilistic method
    """
    if method == "oracle":
        algo = oracle(
            poly_approx=poly_approx,
            find_nearest_point=explorer.find_nearest_point,
            max_iterations=max_iterations,
            tol=tolerance,
            pyomo_solver=pyo_near_opt_solver(threads),
            print_lv=1,
        )
        history = algo.refine_approximations()
        history.to_pickle(save_path / "oracle_history.pkl")
        return float(history["max_min_distance"].dropna().iloc[-1])
    else:
        algo = prob_direction_explore(
            support_function=explorer.support_function,
            poly_approx=poly_approx,
            tolerance_explore=tolerance,
            tolerance_prob=TOLERANCE_PROB,
            use_bounding_box=False,  # the bounds are computed exactly by the explorer
            seed_rng=0,
            print_lv=1,
        )
        algo.explore(n_iter=max_iterations)
        history = {
            name: [float(v) for v in getattr(algo, name)]
            for name in ["ci_lower_history", "ci_upper_history", "mean_gap_history", "max_gap_history"]
        }
        (save_path / "probabilistic_history.json").write_text(json.dumps(history, indent=2))
        return None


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


def run_settings(args, exploration_variables=EXPLORATION_VARIABLES, **settings):
    """Settings of the run in runs.csv"""
    return runs.run_settings(args, scenario=SCENARIO, exploration_variables=list(exploration_variables),
                             **settings)


def main(args):
    # baseline run with the same typical days (main_dac_offshore_run_baseline_emissions.py)
    baseline_root = runs.find_baseline_run(SAVE_PATHS[args.run_on], args.baseline_run, args.typical_days,
                                           args.td_method, args.extreme_periods)
    run_root = runs.job_run(SAVE_PATHS[args.run_on], run_settings(
        args, baseline_run=baseline_root.name), args.run)
    m_api = ModelApi(test=TEST, run_root=run_root, climate_year=args.climate_year, scenario=SCENARIO,
                     baseline_root=baseline_root)
    build_model(m_api, args.typical_days, args.td_method, args.extreme_periods)
    td.check_baseline_sequence(m_api, baseline_root)
    run_exploration(m_api, args, baseline_root)


def add_arguments(parser, typical_days=1, extreme_periods=True):
    parser.add_argument("--run_on", type=str, default="local", choices=["local", "euler"])
    parser.add_argument("--climate_year", type=int, default=CLIMATE_YEARS[0])
    parser.add_argument("--epsilon", type=float, default=EPSILON)
    parser.add_argument("--method", type=str, default=METHOD, choices=["oracle", "probabilistic"])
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
