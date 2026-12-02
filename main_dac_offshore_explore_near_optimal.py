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

Results are saved in the run folder of the DAC scenario, in
near_optimal_eps<epsilon>_<method>:
- points.csv: exploration variables of all solves (unscaled, first row: optimum)
- approximation.npz: inner (X) and outer (A z <= b) approximation (scaled)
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


def pyo_near_opt_solver(threads):
    # solver of the max-min problem of ORACLE and the support functions of the approximations
    solver = pyo.SolverFactory("gurobi")
    if threads is not None:
        solver.options["Threads"] = threads
    solver.options["TimeLimit"] = 600
    solver.options["MIPGap"] = 0.05
    return solver


def build_model(cy, run_on, typical_days, td_method, extreme_periods, baseline_results):
    """
    :return: ModelApi of the DAC scenario and folder 2040_<run id> of the baseline run
    """
    if not typical_days:
        raise ValueError("Typical days are required (same as for the baseline run)")

    # as main_dac_offshore_run_emission_target_reducedTS.main
    from main_dac_offshore_run_emission_target_reducedTS import (
        baseline_technologies,
        build_model_baseline_days,
        check_baseline_sequence,
        td_tag,
    )

    tag = td_tag(typical_days, td_method, extreme_periods)
    run_id = f"{RUN_ID}_{tag}"
    m_api = ModelApi(test=TEST, run_id=run_id, climate_year=cy, scenario=SCENARIO)
    m_api.baseline_emissions_path = m_api.baseline_emissions_path.with_name(
        f"{m_api.baseline_emissions_path.stem}_{tag}.json"
    )
    if not m_api.baseline_emissions_path.exists():
        raise FileNotFoundError(f"{m_api.baseline_emissions_path} not found, run "
                                "main_dac_offshore_run_baseline_emissions_reducedTS.py first")
    m_baseline = ModelApi(test=TEST, run_id=run_id, climate_year=cy, scenario=BASELINE_SCENARIO[0])
    build_model_baseline_days(m_api, baseline_technologies(m_baseline.input_data_path),
                              typical_days, td_method, extreme_periods)
    baseline_root = Path(baseline_results) if baseline_results else SAVE_PATHS[run_on] / (
        f"2040_test_{run_id}" if TEST else f"2040_{run_id}")
    check_baseline_sequence(m_api, baseline_root)
    return m_api, baseline_root


def baseline_components(cy):
    """(node, technology) and networks of the No_DAC input data, named as in the model"""
    from main_dac_offshore_run_emission_target_reducedTS import baseline_technologies

    input_data_path = ModelApi(test=TEST, run_id=RUN_ID, climate_year=cy,
                               scenario=BASELINE_SCENARIO[0]).input_data_path
    networks = set()
    for path in Path(input_data_path).glob("period*/Networks.json"):
        at_period = json.loads(path.read_text())
        networks.update(at_period["new"])
        networks.update(f"{network}_existing" for network in at_period["existing"])
    return baseline_technologies(input_data_path), networks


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


def main(args):
    m_api, baseline_root = build_model(args.climate_year, args.run_on, args.typical_days, 1,
                                       args.extreme_periods, args.baseline_results)
    m_api.define_save_paths(SAVE_PATHS[args.run_on])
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
        EXPLORATION_VARIABLES,
        epsilon=args.epsilon,
        save_path=save_path,
    )
    explorer.compute_bounds()
    poly_approx = explorer.initial_approximation(solver=pyo_near_opt_solver(args.threads))
    try:
        explore(explorer, poly_approx, args.method, args.tolerance, args.max_iterations,
                args.threads, save_path)
    finally:
        explorer.save(approximation=poly_approx)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--run_on", type=str, default="local", choices=["local", "euler"])
    parser.add_argument("--climate_year", type=int, default=CLIMATE_YEARS[0])
    parser.add_argument("--epsilon", type=float, default=EPSILON)
    parser.add_argument("--method", type=str, default=METHOD, choices=["oracle", "probabilistic"])
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    parser.add_argument("--max_iterations", type=int, default=MAX_ITERATIONS)
    parser.add_argument("--threads", type=int, default=THREADS, help="default: THREADS in global_vars")
    # typical days, must be the same as for the baseline run
    parser.add_argument("--typical_days", type=int, default=1)
    parser.add_argument("--extreme_periods", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--baseline_results", type=str, default=None,
                        help="folder 2040_<run id> of the baseline run, default: in the save path")
    main(parser.parse_args())
