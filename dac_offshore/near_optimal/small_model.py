"""
Small test model for verifying the re-pricing of the near-optimal space
(main_dac_offshore_repricing_experiments.py): 5 nodes, 1 typical day without extreme
days, first climate year, and the ground-truth runs it is compared with.

Nodes: 2 onshore (NL2: 74 km pipeline to the storage node NL_D; NL1: no direct pipeline
to storage, 101 km to NL2) and 3 offshore (NL_D: CO2 storage, no wind; NL_F: CO2 storage
and offshore wind; NL_A: no storage, no wind, 39 / 58 km pipeline to NL_F / NL_D).

The input data stays untouched: nodes, typical days and cost changes are applied when or
after the data is read.
"""

import json
import logging
import multiprocessing
import time
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

from adopt_net0.components.utilities import annualize
from dac_offshore.global_vars import BASELINE_SCENARIO, CLIMATE_YEARS
from dac_offshore.model_api import ModelApi
from dac_offshore import typical_days as td

from . import costs
from . import model_setup as setup
from .caps import cost_cap_from_dict
from .variables import CURTAILMENT

log = logging.getLogger(__name__)

SMALL_NODES = ["NL1", "NL2", "NL_D", "NL_F", "NL_A"]
ELECTRICITY_IMPORT = None  # feasible without imports
TYPICAL_DAYS = 1
TD_METHOD = 1
EXTREME_PERIODS = False
CLIMATE_YEAR = CLIMATE_YEARS[0]


# ----------------------------------------------------------------- the model
def m_api_small(run_root, scenario, baseline_root=None):
    """
    ModelApi of the small model (data not read yet)
    """
    return ModelApi(
        test=False,
        run_root=run_root,
        climate_year=CLIMATE_YEAR,
        scenario=scenario,
        baseline_root=baseline_root,
        nodes=SMALL_NODES,
        electricity_import=ELECTRICITY_IMPORT,
    )


def build_dac(run_root, threads=4, cost_factors=None, baseline_root=None):
    """
    DAC model of the small model on the baseline typical day, constructed (not solved)

    :param dict cost_factors: xi, pi, kappa applied to the data before construct_model
    :return: ModelApi, list of changed parameters
    """
    m_api = m_api_small(run_root, "DAC", baseline_root)
    setup.build_model(m_api, TYPICAL_DAYS, TD_METHOD, EXTREME_PERIODS)
    changed = costs.scale_cost_data(m_api.model.data, **(cost_factors or {}))
    m_api.define_save_paths()
    m_api.threads = threads
    m_api.construct_model()
    return m_api, changed


def build_worker_model(run_root, threads, baseline_root):
    """
    Model of a worker process (dac_offshore.near_optimal.workers): the DAC model at input
    prices, constructed
    """
    m_api, _ = build_dac(run_root, threads, baseline_root=baseline_root)
    return m_api


def pos_limit(run_root):
    """
    Baseline emissions of the run (the positive emission limit)
    """
    path = Path(run_root) / f"baseline_emissions_cy{CLIMATE_YEAR}.json"
    return json.loads(path.read_text())[str(CLIMATE_YEAR)]


def node_sizes(hub, technology):
    """
    var_size of a technology per node
    """
    model = costs.model_of(hub)
    return {
        node: model.periods[p]
        .node_blocks[node]
        .tech_blocks_active[technology]
        .var_size.value
        for p in model.set_periods
        for node in model.set_nodes
        if technology in model.periods[p].node_blocks[node].tech_blocks_active
    }


def append_json(path, rows):
    """
    Appends rows to a JSON list file (created if it does not exist)
    """
    path = Path(path)
    done = json.loads(path.read_text()) if path.exists() else []
    costs.save_json(path, done + list(rows))


# ------------------------------------------------------------------ baseline
def solve_baseline(run_root, threads):
    """
    No_DAC baseline on the typical day (writes the baseline emissions to run_root)

    :return: dict with var_npv, the penalty of the objective and the positive emissions
    """
    m_baseline = m_api_small(run_root, BASELINE_SCENARIO[0])
    td.build_model_reduced_ts(
        m_baseline,
        TYPICAL_DAYS,
        TD_METHOD,
        td.TECHNOLOGIES_WITH_FULL_RES,
        EXTREME_PERIODS,
    )
    m_baseline.define_save_paths()
    m_baseline.threads = threads
    m_baseline.construct_model()
    m_baseline.solve_model(optimization_type="cost")
    model = costs.model_of(m_baseline.model)
    return {
        "C_ref_baseline_run": model.var_npv.value,
        "penalty": pyo.value(model.objective) - model.var_npv.value,
        "E_pos": model.var_emissions_pos.value,
    }


# -------------------------------------------------------------------- survey
def survey(run_root, threads, fractions):
    """
    Q_tech (max. negative emissions), and at fractions of it C*(Q), C_on(Q), C_offonly(Q)
    and the DAC capacities per node (to choose Q_min, Q_max)

    :return: dict with Q_tech, S_off,max and one row per target
    """
    m_api, _ = build_dac(run_root, threads)
    hub = m_api.model
    model = costs.model_of(hub)
    limit = pos_limit(run_root)
    setup.set_emission_constraints(model, limit, 0)

    start = time.time()
    q_tech = setup.solve_objective(hub, model.var_emissions_neg, pyo.maximize, "Q_tech")
    s_off_max = setup.solve_objective(
        hub, costs.S_OFF(hub), pyo.maximize, "S_off_max_noQ"
    )
    result = {
        "Q_tech": q_tech,
        "S_off_max_any_Q": s_off_max,
        "time_Q_tech_s": time.time() - start,
        "targets": [],
    }

    for fraction in fractions:
        q = fraction * q_tech
        row = {"fraction": fraction, "Q": q}
        start = time.time()
        solution = setup.solve_at_target(hub, limit, q, f"survey_{fraction}")
        row.update(
            time_s=time.time() - start,
            C_star=solution["npv"],
            penalty=solution["penalty"],
            S_on=solution["S_on"],
            S_off=solution["S_off"],
            K_pipe=solution["K_pipe"],
            on_nodes=node_sizes(hub, costs.DAC_ONSHORE),
            off_nodes=node_sizes(hub, costs.DAC_OFFSHORE),
            check=costs.check_cost_groups(hub),
        )
        for name, technology in [
            ("C_on", costs.DAC_OFFSHORE),
            ("C_offonly", costs.DAC_ONSHORE),
        ]:
            sizes = setup.dac_sizes(model, technology)
            for var in sizes:
                var.fix(0)
            solution = setup.solve_at_target(hub, limit, q, f"survey_{name}_{fraction}")
            for var in sizes:
                var.unfix()
            row[name] = None if solution is None else solution["npv"]
        result["targets"].append(row)
        print({k: v for k, v in row.items() if k != "check"})
    return result


# -------------------------------------------------------------- ground truth
def ground_truth(
    run_root, q, xi=1.0, pi=1.0, kappa=1.0, threads=2, penalized=False, fix=None
):
    """
    Small model re-optimised at negative emissions >= q with changed cost data (in
    memory): offshore DAC CAPEX and O&M x xi, CO2 pipeline costs x pi, all DAC x kappa.
    Minimises var_npv at the changed prices (penalised objective if penalized).

    :param dict fix: optional constraints, e.g. {"S_off": value} (S_off == value)
    :return: dict with var_npv (changed prices), the axes, the cost groups at changed and
        at input prices and the check that the cost change took effect
    """
    start = time.time()
    m_api, changed = build_dac(
        Path(run_root) / "truth",
        threads,
        dict(xi=xi, pi=pi, kappa=kappa),
        baseline_root=run_root,
    )
    hub = m_api.model
    model = costs.model_of(hub)
    setup.set_emission_constraints(model, pos_limit(run_root), q)
    if fix and "S_off" in fix:
        model.const_fix_s_off = pyo.Constraint(expr=costs.S_OFF(hub) == fix["S_off"])

    hub._delete_objective()
    if penalized:
        hub._set_penalized_cost_objective()
    else:
        model.objective = pyo.Objective(expr=model.var_npv)
    solver = pyo.SolverFactory("gurobi")
    solver.options["Threads"] = threads
    solver.options["Method"] = 2
    solver.options["Crossover"] = -1 if penalized else 0
    results = solver.solve(model)
    termination = str(results.solver.termination_condition)
    if results.solver.termination_condition != pyo.TerminationCondition.optimal:
        return {"q": q, "xi": xi, "pi": pi, "kappa": kappa, "termination": termination}

    a_on, a_off = costs.dac_cost_coefficients(hub)  # at the changed prices
    values = {
        name: pyo.value(term(hub))
        for name, term in [
            ("S_on", costs.S_ON),
            ("S_off", costs.S_OFF),
            ("K_on", costs.K_ON),
            ("K_mark", costs.K_MARK),
            ("K_pipe", costs.K_PIPE),
            ("Cu", CURTAILMENT),
        ]
    }
    result = {
        "q": q,
        "xi": xi,
        "pi": pi,
        "kappa": kappa,
        "penalized": penalized,
        "fix": fix,
        "termination": termination,
        "npv": model.var_npv.value,
        "objective": pyo.value(model.objective),
        "Q": model.var_emissions_neg.value,
        **values,
        "a_on_changed": a_on,
        "a_off_changed": a_off,
        "changed": len(changed),
        "on_nodes": node_sizes(hub, costs.DAC_ONSHORE),
        "off_nodes": node_sizes(hub, costs.DAC_OFFSHORE),
        "time_s": time.time() - start,
        "pipe_factor": pipeline_cost_factor(hub),
    }

    # Cost groups at input prices (the cost change took effect if K = phi * K_input)
    result["K_on_input"] = values["K_on"] / kappa
    result["K_mark_input"] = values["K_mark"] / (xi * kappa)
    result["K_pipe_input"] = values["K_pipe"] / pi
    result["npv_input_prices"] = (
        result["npv"]
        - (kappa - 1) * result["K_on_input"]
        - (xi * kappa - 1) * result["K_mark_input"]
        - (pi - 1) * result["K_pipe_input"]
    )
    return result


def pipeline_cost_factor(hub):
    """
    Annualised gamma2 of every CO2 pipeline arc in the model divided by the value from the
    input data (gamma2.csv): (min, max) over the arcs, = (pi, pi) if the change took effect
    """
    model = costs.model_of(hub)
    input_data_path = Path(m_api_small(None, "DAC").input_data_path)
    ratios = []
    for period in model.set_periods:
        for netw in model.periods[period].network_block:
            if not netw.startswith("CO2_Pipeline"):
                continue
            netw_data = hub.data.network_data[period][netw]
            gamma2 = pd.read_csv(
                input_data_path
                / period
                / "network_topology"
                / "new"
                / netw
                / "gamma2.csv",
                index_col=0,
                sep=None,
                engine="python",
            )
            factor = annualize(
                netw_data.economics["discount_rate"],
                netw_data.economics["lifetime"],
                hub.data.topology["fraction_of_year_modelled"],
            )
            b_netw = model.periods[period].network_block[netw]
            for arc in b_netw.set_arcs:
                original = gamma2.at[arc[0], arc[1]] * factor
                if original > 0:
                    ratios.append(
                        pyo.value(b_netw.arc_block[arc].para_capex_gamma2) / original
                    )
    return (min(ratios), max(ratios)) if ratios else None


def run_truth_cases(run_root, cases, workers, threads, out_path):
    """
    Ground truth of several cases in parallel processes, appended to out_path after each
    case

    :param cases: list of dicts with q and optionally xi, pi, kappa, fix, tag
    """
    tasks = [(str(run_root), case, threads) for case in cases]
    with multiprocessing.get_context("spawn").Pool(workers) as pool:
        for result in pool.imap_unordered(_truth_worker, tasks):
            keys = (
                "q",
                "xi",
                "pi",
                "kappa",
                "fix",
                "termination",
                "npv",
                "S_on",
                "S_off",
            )
            print({key: result.get(key) for key in keys + ("time_s",)})
            append_json(out_path, [result])


def _truth_worker(task):
    run_root, case, threads = task
    logging.basicConfig(level=logging.WARNING)
    try:
        arguments = {key: value for key, value in case.items() if key != "tag"}
        result = ground_truth(run_root, threads=threads, **arguments)
        result["tag"] = case.get("tag")
        return result
    except Exception as error:  # keep the other cases
        return {**case, "termination": f"error: {error!r}"}


# ------------------------------------------------------- rule 2, bisection
def region_check(run_root, exploration_path, q, weights, threads):
    """
    Rule 2 (spec section 6) for a direction of change w (weights per cost group, e.g.
    {"K_mark": 0.3, "K_pipe": 0.5}): min sum_k w_k K_k at Q >= q over the feasible set and
    over the region (the target range and cap of the exploration, in a fresh model)

    :return: dict with the minimum over the feasible set and over the region
    """
    info = json.loads((Path(exploration_path) / "exploration_info.json").read_text())
    cap = cost_cap_from_dict(info["cap"])
    m_api, _ = build_dac(Path(run_root) / "truth", threads, baseline_root=run_root)
    hub = m_api.model
    model = costs.model_of(hub)
    setup.set_emission_constraints(model, pos_limit(run_root), q)
    model.const_q_min = pyo.Constraint(expr=model.var_emissions_neg >= cap.q_min)
    model.const_q_max = pyo.Constraint(expr=model.var_emissions_neg <= cap.q_max)

    terms = {
        "K_on": costs.K_ON,
        "K_mark": costs.K_MARK,
        "K_pipe": costs.K_PIPE,
        "K_DAC": costs.K_DAC,
    }
    expr = sum(w * terms[name](hub) for name, w in weights.items())
    hub._delete_objective()
    model.objective = pyo.Objective(expr=expr)
    solver = pyo.SolverFactory("gurobi")
    solver.options["Threads"] = threads

    result = {"q": q, "weights": weights, "exploration": str(exploration_path)}
    for label, with_cap in (("feasible", False), ("region", True)):
        if with_cap:
            model.const_cap = pyo.Constraint(expr=model.var_npv <= cap(model))
        solution = solver.solve(model)
        optimal = (
            solution.solver.termination_condition == pyo.TerminationCondition.optimal
        )
        result[label] = pyo.value(expr) if optimal else None
        result[f"{label}_npv"] = model.var_npv.value
    return result


def bisect_xi(
    run_root, q, lo, hi, iterations, threads, s_threshold=1.0, saturation=None
):
    """
    Ground-truth bisection on xi: xi_first (smallest xi with S_off <= s_threshold) or, with
    saturation = S_off,max, xi_sat (largest xi with S_off >= saturation - s_threshold)

    :return: dict with the final interval and the history of the runs
    """
    history = []
    for _ in range(iterations):
        xi = (lo + hi) / 2
        result = ground_truth(run_root, q, xi=xi, threads=threads)
        history.append(
            {k: result.get(k) for k in ("xi", "npv", "S_on", "S_off", "termination")}
        )
        print(history[-1])
        if saturation is None:
            offshore = result["S_off"] > s_threshold
        else:
            offshore = result["S_off"] >= saturation - s_threshold
        lo, hi = (xi, hi) if offshore else (lo, xi)
    return {
        "q": q,
        "kind": "xi_sat" if saturation else "xi_first",
        "interval": [lo, hi],
        "history": history,
    }
