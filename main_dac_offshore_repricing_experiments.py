"""
Verification of the re-pricing of the near-optimal space
(offshore_markup_from_near_optimal_space.md, task CLAUDE_CODE_TASK_near_optimal_repricing.md)
on a small model: nodes SMALL_NODES, 1 typical day without extreme days, first climate year.

Steps (each a subcommand, all in one run folder <results>/near_optimal_repricing/Run_<n>):

- baseline: No_DAC baseline on the typical day (baseline emissions, C_ref check)
- survey:   Q_tech (max. negative emissions) and C*(Q), C_on(Q), C_offonly(Q), designs
            at a range of targets (to choose Q_min, Q_max)
- explore:  exploration with the rising cost cap (main_dac_offshore_explore_near_optimal,
            --cap rising), optionally with a given epsilon / tolerance
- truth:    ground truth: the small model re-optimised at fixed targets with changed cost
            data (offshore DAC x xi, CO2 pipelines x pi, all DAC x kappa), in memory
            (input data untouched), several cases in parallel processes

The input data stays untouched: nodes, typical days and cost changes are applied when or
after the data is read.
"""
import argparse
import copy
import json
import logging
import multiprocessing
import time
from pathlib import Path

import numpy as np
import pyomo.environ as pyo

from dac_offshore import near_optimal_costs as nc
from dac_offshore import runs
from dac_offshore import typical_days as td
from dac_offshore.model_api import ModelApi
from dac_offshore.global_vars import BASELINE_SCENARIO, CLIMATE_YEARS, SAVE_PATHS
import main_dac_offshore_explore_near_optimal as explore_script

log = logging.getLogger(__name__)

# 2 onshore nodes (NL2: 74 km pipeline to the storage node NL_D; NL1: no direct pipeline
# to storage, 101 km to NL2), 3 offshore nodes (NL_D: CO2 storage, no wind; NL_F: CO2
# storage and offshore wind; NL_A: no storage, no wind, 39 / 58 km pipeline to NL_F / NL_D)
SMALL_NODES = ["NL1", "NL2", "NL_D", "NL_F", "NL_A"]
ELECTRICITY_IMPORT = None  # feasible without imports
TYPICAL_DAYS = 1
TD_METHOD = 1
EXTREME_PERIODS = False
CLIMATE_YEAR = CLIMATE_YEARS[0]
RESULTS = "near_optimal_repricing"


def m_api_small(run_root, scenario, baseline_root=None, nodes=SMALL_NODES):
    return ModelApi(test=False, run_root=run_root, climate_year=CLIMATE_YEAR, scenario=scenario,
                    baseline_root=baseline_root, nodes=nodes, electricity_import=ELECTRICITY_IMPORT)


def build_dac(run_root, threads=4, cost_factors=None, baseline_root=None):
    """
    DAC model of the small model on the baseline typical day, constructed (not solved)

    :param dict cost_factors: xi, pi, kappa applied to the data before construct_model
    :return: ModelApi, list of changed parameters
    """
    m_api = m_api_small(run_root, "DAC", baseline_root)
    explore_script.build_model(m_api, TYPICAL_DAYS, TD_METHOD, EXTREME_PERIODS)
    changed = nc.scale_cost_data(m_api.model.data, **(cost_factors or {}))
    m_api.define_save_paths()
    m_api.threads = threads
    m_api.construct_model()
    return m_api, changed


def pos_limit(run_root):
    return json.loads((Path(run_root) / f"baseline_emissions_cy{CLIMATE_YEAR}.json").read_text())[str(CLIMATE_YEAR)]


# ---------------------------------------------------------------------- baseline
def step_baseline(run_root, threads):
    m_baseline = m_api_small(run_root, BASELINE_SCENARIO[0])
    td.build_model_reduced_ts(m_baseline, TYPICAL_DAYS, TD_METHOD, td.TECHNOLOGIES_WITH_FULL_RES,
                              EXTREME_PERIODS)
    m_baseline.define_save_paths()
    m_baseline.threads = threads
    m_baseline.construct_model()
    m_baseline.solve_model(optimization_type="cost")
    model = nc.model_of(m_baseline.model)
    result = {"C_ref_baseline_run": model.var_npv.value,
              "penalty": pyo.value(model.objective) - model.var_npv.value,
              "E_pos": model.var_emissions_pos.value}
    nc.save_json(Path(run_root) / "baseline.json", result)
    print(result)


# ------------------------------------------------------------------------ survey
def node_sizes(hub, technology):
    model = nc.model_of(hub)
    return {node: model.periods[p].node_blocks[node].tech_blocks_active[technology].var_size.value
            for p in model.set_periods for node in model.set_nodes
            if technology in model.periods[p].node_blocks[node].tech_blocks_active}


def step_survey(run_root, threads, fractions):
    m_api, _ = build_dac(run_root, threads)
    hub = m_api.model
    model = nc.model_of(hub)
    limit = pos_limit(run_root)
    explore_script.set_emission_constraints(model, limit, 0)
    start = time.time()
    q_tech = explore_script.solve_objective(hub, model.var_emissions_neg, pyo.maximize, "Q_tech")
    s_off_max = explore_script.solve_objective(hub, nc.S_OFF(hub), pyo.maximize, "S_off_max_noQ")
    survey = {"Q_tech": q_tech, "S_off_max_any_Q": s_off_max, "time_Q_tech_s": time.time() - start,
              "targets": []}
    for fraction in fractions:
        q = fraction * q_tech
        row = {"fraction": fraction, "Q": q}
        start = time.time()
        sol = explore_script.solve_at_target(hub, limit, q, f"survey_{fraction}")
        row.update(time_s=time.time() - start, C_star=sol["npv"], penalty=sol["penalty"],
                   S_on=sol["S_on"], S_off=sol["S_off"], K_pipe=sol["K_pipe"],
                   on_nodes=node_sizes(hub, nc.DAC_ONSHORE), off_nodes=node_sizes(hub, nc.DAC_OFFSHORE),
                   check=nc.check_cost_groups(hub))
        for name, technology in [("C_on", nc.DAC_OFFSHORE), ("C_offonly", nc.DAC_ONSHORE)]:
            sizes = explore_script.dac_sizes(model, technology)
            for var in sizes:
                var.fix(0)
            sol = explore_script.solve_at_target(hub, limit, q, f"survey_{name}_{fraction}")
            for var in sizes:
                var.unfix()
            row[name] = None if sol is None else sol["npv"]
        survey["targets"].append(row)
        print({k: v for k, v in row.items() if k != "check"})
    nc.save_json(Path(run_root) / "survey.json", survey)


# ----------------------------------------------------------------------- explore
def step_explore(run_root, args):
    """Exploration with the rising cap, as main_dac_offshore_explore_near_optimal --cap rising"""
    m_api = m_api_small(run_root, "DAC")
    explore_script.build_model(m_api, TYPICAL_DAYS, TD_METHOD, EXTREME_PERIODS)
    td.check_baseline_sequence(m_api, Path(run_root))
    explore_args = argparse.Namespace(
        climate_year=CLIMATE_YEAR, threads=args.threads, q_min_mt=args.q_min_mt, q_max_mt=args.q_max_mt,
        q_mid_mt=args.q_mid_mt, epsilon=args.epsilon, references_json=args.references_json,
        rule1_checks=True, method="oracle", tolerance=args.tolerance, max_iterations=args.max_iterations,
    )
    if args.subfolder:
        # several explorations in the same run: own folder for the results of the solves
        m_api.run_root = Path(run_root) / args.subfolder
    start = time.time()
    explorer, save_path = explore_script.run_exploration_rising(m_api, explore_args, Path(run_root))
    print(f"Exploration in {time.time() - start:.0f} s, results in {save_path}")
    (Path(run_root) / f"exploration_{args.label}.txt").write_text(str(save_path))


# ------------------------------------------------------------------ ground truth
def ground_truth(run_root, q, xi=1.0, pi=1.0, kappa=1.0, threads=2, penalized=False, fix=None):
    """
    Small model re-optimised at negative emissions >= q with changed cost data (in
    memory): offshore DAC CAPEX and O&M x xi, CO2 pipeline costs x pi, all DAC x kappa.
    Minimises var_npv at the changed prices (penalised objective if penalized).

    :param dict fix: optional constraints, e.g. {"S_off": value} (S_off == value)
    :return: dict with var_npv (changed prices), the axes, the cost groups at changed and
        at input prices and the check that the cost change took effect
    """
    start = time.time()
    m_api, changed = build_dac(Path(run_root) / "truth", threads, dict(xi=xi, pi=pi, kappa=kappa),
                                baseline_root=run_root)
    hub = m_api.model
    model = nc.model_of(hub)
    explore_script.set_emission_constraints(model, pos_limit(run_root), q)
    if fix and "S_off" in fix:
        model.const_fix_s_off = pyo.Constraint(expr=nc.S_OFF(hub) == fix["S_off"])
    hub._delete_objective()
    if penalized:
        hub._set_penalized_cost_objective()
    else:
        model.objective = pyo.Objective(expr=model.var_npv)
    solver = pyo.SolverFactory("gurobi")
    solver.options["Threads"] = threads
    solver.options["Method"] = 2
    solver.options["Crossover"] = 0 if not penalized else -1
    results = solver.solve(model)
    termination = str(results.solver.termination_condition)
    if results.solver.termination_condition != pyo.TerminationCondition.optimal:
        return {"q": q, "xi": xi, "pi": pi, "kappa": kappa, "termination": termination}
    a_on, a_off = nc.dac_cost_coefficients(hub)  # at the changed prices
    values = {name: pyo.value(term(hub)) for name, term in [
        ("S_on", nc.S_ON), ("S_off", nc.S_OFF), ("K_on", nc.K_ON), ("K_mark", nc.K_MARK),
        ("K_pipe", nc.K_PIPE), ("Cu", explore_script.CURTAILMENT)]}
    out = {
        "q": q, "xi": xi, "pi": pi, "kappa": kappa, "penalized": penalized, "fix": fix,
        "termination": termination,
        "npv": model.var_npv.value,
        "objective": pyo.value(model.objective),
        "Q": model.var_emissions_neg.value,
        **values,
        "a_on_changed": a_on,
        "a_off_changed": a_off,
        "changed": len(changed),
        "on_nodes": node_sizes(hub, nc.DAC_ONSHORE),
        "off_nodes": node_sizes(hub, nc.DAC_OFFSHORE),
        "time_s": time.time() - start,
    }
    # cost groups at input prices (the cost change took effect if K = phi * K_input)
    out["K_on_input"] = values["K_on"] / kappa
    out["K_mark_input"] = values["K_mark"] / (xi * kappa)
    out["K_pipe_input"] = values["K_pipe"] / pi
    out["npv_input_prices"] = (out["npv"] - (kappa - 1) * out["K_on_input"]
                               - (xi * kappa - 1) * out["K_mark_input"] - (pi - 1) * out["K_pipe_input"])
    return out


def _truth_worker(task):
    run_root, case, threads = task
    logging.basicConfig(level=logging.WARNING)
    try:
        return ground_truth(run_root, threads=threads, **case)
    except Exception as error:  # keep the other cases
        return {**case, "termination": f"error: {error!r}"}


def step_truth(run_root, cases, workers, threads, out_name):
    """Ground truth of several cases in parallel processes, appended to <out_name>.json"""
    out_path = Path(run_root) / f"{out_name}.json"
    done = json.loads(out_path.read_text()) if out_path.exists() else []
    tasks = [(str(run_root), case, threads) for case in cases]
    with multiprocessing.get_context("spawn").Pool(workers) as pool:
        for result in pool.imap_unordered(_truth_worker, tasks):
            print({k: result.get(k) for k in ("q", "xi", "pi", "kappa", "fix", "termination", "npv", "S_on", "S_off", "time_s")})
            done.append(result)
            nc.save_json(out_path, done)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["baseline", "survey", "explore", "truth"])
    parser.add_argument("--run", type=str, default=None, help="existing run (e.g. Run_1), default: new run")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--fractions", type=float, nargs="*",
                        default=[0.03, 0.05, 0.08, 0.1, 0.13, 0.16, 0.2, 0.3, 0.45, 0.6])
    parser.add_argument("--q_min_mt", type=float)
    parser.add_argument("--q_max_mt", type=float)
    parser.add_argument("--q_mid_mt", type=float, default=None)
    parser.add_argument("--epsilon", type=float, default=None)
    parser.add_argument("--references_json", type=str, default=None)
    parser.add_argument("--tolerance", type=float, default=0.05)
    parser.add_argument("--max_iterations", type=int, default=400)
    parser.add_argument("--label", type=str, default="main")
    parser.add_argument("--subfolder", type=str, default=None)
    parser.add_argument("--cases", type=str, help="truth: json file with a list of cases (q, xi, pi, kappa, fix)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=str, default="truth")
    args = parser.parse_args()

    save_path = SAVE_PATHS["local"] / RESULTS
    if args.run is None:
        run_root = runs.new_run(save_path, {"step": args.step, "nodes": SMALL_NODES,
                                            "typical_days": TYPICAL_DAYS, "extreme_periods": EXTREME_PERIODS})
    else:
        run_root = save_path / args.run
    if args.step == "baseline":
        step_baseline(run_root, args.threads)
    elif args.step == "survey":
        step_survey(run_root, args.threads, args.fractions)
    elif args.step == "explore":
        step_explore(run_root, args)
    elif args.step == "truth":
        cases = json.loads(Path(args.cases).read_text())
        step_truth(run_root, cases, args.workers, args.threads, args.out)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    main()
