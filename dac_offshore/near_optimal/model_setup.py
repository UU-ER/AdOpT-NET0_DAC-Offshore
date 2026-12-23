"""
Model setup of the near-optimal explorations: the DAC model on the typical days of the
No_DAC baseline, its baseline design, emission constraints, solves with the settings of
the model hub and the reference costs of the cost caps (spec section 13, step 1).
"""

import json
import logging
import re
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

from dac_offshore import typical_days as td
from dac_offshore.global_vars import BASELINE_SCENARIO, TEST
from dac_offshore.model_api import ModelApi

from . import costs

log = logging.getLogger(__name__)

SCENARIO = "DAC"


def report(message):
    """
    Prints a message and writes it to the log
    """
    print(message)
    log.info(message)


# ----------------------------------------------------------------- the model
def build_model(m_api, typical_days, td_method, extreme_periods):
    """
    Reads the data of the DAC scenario (m_api) with the typical days of the No_DAC
    baseline, as main_dac_offshore_run_emission_target.main
    """
    if not typical_days:
        raise ValueError("Typical days are required (same as for the baseline run)")
    if not m_api.baseline_emissions_path.exists():
        raise FileNotFoundError(
            f"{m_api.baseline_emissions_path} not found, run the baseline first"
        )
    input_data_path_baseline = ModelApi(
        test=m_api.test, climate_year=m_api.climate_year, scenario=BASELINE_SCENARIO[0]
    ).input_data_path
    td.build_model_baseline_days(
        m_api,
        td.baseline_technologies(input_data_path_baseline),
        typical_days,
        td_method,
        extreme_periods,
    )


def build_worker_model(
    run_root,
    climate_year,
    baseline_root,
    typical_days,
    td_method,
    extreme_periods,
    threads,
):
    """
    Model of a worker process (dac_offshore.near_optimal.workers): the DAC model, read and
    constructed as for the main process

    :return: ModelApi with the constructed model
    """
    m_api = ModelApi(
        test=TEST,
        run_root=Path(run_root),
        climate_year=climate_year,
        scenario=SCENARIO,
        baseline_root=Path(baseline_root),
    )
    build_model(m_api, typical_days, td_method, extreme_periods)
    m_api.define_save_paths()
    m_api.threads = threads
    m_api.construct_model()
    return m_api


def pos_emission_limit(m_api, climate_year):
    """
    Positive emissions of the No_DAC baseline (the limit of all DAC runs)
    """
    return json.loads(m_api.baseline_emissions_path.read_text())[str(climate_year)]


def dac_sizes(model, technology):
    """
    var_size of a technology at all nodes and periods
    """
    return [
        model.periods[period].node_blocks[node].tech_blocks_active[technology].var_size
        for period in model.set_periods
        for node in model.set_nodes
        if technology in model.periods[period].node_blocks[node].tech_blocks_active
    ]


def set_emission_constraints(model, pos_limit, neg_target):
    """
    Positive emission limit and negative emission target, as _optimize_north_sea_dac
    """
    for name in ("const_pos_emission_limit", "const_neg_emission_limit"):
        if model.find_component(name):
            model.del_component(name)
    model.const_pos_emission_limit = pyo.Constraint(
        expr=sum(model.periods[p].var_emissions_pos for p in model.set_periods)
        <= pos_limit
    )
    model.const_neg_emission_limit = pyo.Constraint(
        expr=model.var_emissions_neg >= neg_target
    )


def set_pos_emission_limit(model, pos_limit):
    """
    Positive emission limit only (the optimum of the baseline design)
    """
    if model.find_component("const_pos_emission_limit"):
        model.del_component("const_pos_emission_limit")
    model.const_pos_emission_limit = pyo.Constraint(
        expr=sum(model.periods[p].var_emissions_pos for p in model.set_periods)
        <= pos_limit
    )


# ----------------------------------------------------------- baseline design
def baseline_components(climate_year):
    """
    (node, technology) and networks of the No_DAC input data, named as in the model
    """
    input_data_path = ModelApi(
        test=TEST, climate_year=climate_year, scenario=BASELINE_SCENARIO[0]
    ).input_data_path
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
    report(f"Baseline design: {len(fixed)} sizes of DAC-only components fixed to 0")
    return fixed


def solve_baseline_design(hub, climate_year, case_name):
    """
    Optimum of the baseline design (DAC-only components fixed to 0) with the objective of
    the baseline run (_optimize_cost_penalized); the components are unfixed afterwards

    :return: var_npv, penalty of the objective
    """
    model = costs.model_of(hub)
    fixed = fix_to_baseline(model, *baseline_components(climate_year))
    hub.data.model_config["reporting"]["case_name"]["value"] = case_name
    hub._optimize_cost_penalized()
    for var in fixed:
        var.unfix()
    return model.var_npv.value, pyo.value(model.objective) - model.var_npv.value


def check_baseline_cost(npv, baseline_root, climate_year):
    """
    Compares the optimum of the baseline design with the baseline run (latest baseline
    in Summary.xlsx)
    """
    summary_path = (
        baseline_root / str(climate_year) / BASELINE_SCENARIO[0] / "Summary.xlsx"
    )
    if not summary_path.exists():
        log.warning(f"No baseline results in {summary_path}, baseline cost not checked")
        return
    summary = pd.read_excel(summary_path)
    baselines = summary[summary["case"].astype(str).str.contains("_baseline_")]
    if baselines.empty:
        log.warning(f"No baseline run in {summary_path}, baseline cost not checked")
        return
    baseline_npv = baselines["total_npv"].iloc[-1]
    report(f"Baseline cost: {npv} in the DAC model, {baseline_npv} in the baseline run")
    if abs(npv - baseline_npv) > 1e-4 * abs(baseline_npv):
        log.warning("Baseline cost in the DAC model differs from the baseline run")


# -------------------------------------------------------------------- solves
def solution_summary(hub):
    """
    Main values of the current solution, None if it is not optimal
    """
    if hub.solution.solver.termination_condition != pyo.TerminationCondition.optimal:
        return None
    model = costs.model_of(hub)
    objective = pyo.value(model.objective)
    return {
        "npv": model.var_npv.value,
        "objective": objective,
        "penalty": objective - model.var_npv.value,
        "Q": model.var_emissions_neg.value,
        "S_on": pyo.value(costs.S_ON(hub)),
        "S_off": pyo.value(costs.S_OFF(hub)),
        "K_pipe": pyo.value(costs.K_PIPE(hub)),
        "result_folder": str(hub.last_solve_info["result_folder_path"]),
    }


def solve_at_target(hub, pos_limit, q, case_name):
    """
    Minimum penalised cost at negative emissions >= q (as the emission-target runs)

    :return: solution_summary, None if infeasible
    """
    hub.data.model_config["reporting"]["case_name"]["value"] = case_name
    hub._optimize_north_sea_dac(pos_limit=pos_limit, neg_target=q)
    return solution_summary(hub)


def solve_objective(hub, expr, sense, case_name):
    """
    Optimizes any expression with the solver settings of the model hub (e.g. max S_off)

    :return: optimal value, None if not optimal
    """
    model = costs.model_of(hub)
    hub.data.model_config["reporting"]["case_name"]["value"] = case_name
    hub._delete_objective()
    model.objective = pyo.Objective(expr=expr, sense=sense)
    hub._call_solver()
    if hub.solution.solver.termination_condition != pyo.TerminationCondition.optimal:
        return None
    return pyo.value(expr)


# ----------------------------------------------------------- reference costs
def reference_costs(hub, pos_limit, targets, climate_year):
    """
    Reference costs at the targets, all var_npv of the penalised objective in this model
    (same typical days): C*(Q), C_on(Q) (offshore DAC = 0), C_offonly(Q) (onshore DAC =
    0, None if infeasible), S_off,max(Q) and C_offmax(Q) (cheapest design with
    S_off = S_off,max)

    :return: list of dicts, one per target
    """
    model = costs.model_of(hub)
    references = []
    for q in targets:
        mt = f"{q / 1e6:.3f}Mt_cy{climate_year}"
        reference = {"Q": q}
        star = solve_at_target(hub, pos_limit, q, f"ref_Cstar_{mt}")
        if star is None:
            raise RuntimeError(f"Target {q} t/yr is infeasible")
        reference.update(
            C_star=star["npv"],
            penalty_star=star["penalty"],
            S_on_star=star["S_on"],
            S_off_star=star["S_off"],
            K_pipe_star=star["K_pipe"],
        )

        # Designs with only onshore or only offshore DAC
        for name, technology in [
            ("C_on", costs.DAC_OFFSHORE),
            ("C_offonly", costs.DAC_ONSHORE),
        ]:
            sizes = dac_sizes(model, technology)
            for var in sizes:
                var.fix(0)
            solution = solve_at_target(hub, pos_limit, q, f"ref_{name}_{mt}")
            for var in sizes:
                var.unfix()
            reference[name] = None if solution is None else solution["npv"]
            reference[f"{name}_S_off"] = None if solution is None else solution["S_off"]

        # Cheapest design with the most offshore DAC
        set_emission_constraints(model, pos_limit, q)
        s_off_max = solve_objective(
            hub, costs.S_OFF(hub), pyo.maximize, f"ref_S_off_max_{mt}"
        )
        model.const_s_off_at_max = pyo.Constraint(
            expr=costs.S_OFF(hub) >= s_off_max * (1 - 1e-6)
        )
        solution = solve_at_target(hub, pos_limit, q, f"ref_C_offmax_{mt}")
        model.del_component(model.const_s_off_at_max)
        reference.update(
            S_off_max=s_off_max,
            C_offmax=None if solution is None else solution["npv"],
        )
        references.append(reference)
        report(f"Reference costs at Q = {q}: {reference}")
    return references


def reference_info(hub, pos_limit, targets, climate_year, baseline_root, path=None):
    """
    C_ref (cost of the baseline design) and the reference costs at the targets, read from
    path (format of 'references' in exploration_info.json) or solved

    :return: dict with C_ref, penalty_ref and references (list of dicts)
    """
    if path:
        return json.loads(Path(path).read_text())
    model = costs.model_of(hub)
    set_pos_emission_limit(model, pos_limit)
    c_ref, penalty = solve_baseline_design(
        hub, climate_year, f"ref_Cref_cy{climate_year}"
    )
    check_baseline_cost(c_ref, baseline_root, climate_year)
    return {
        "C_ref": c_ref,
        "penalty_ref": penalty,
        "references": reference_costs(hub, pos_limit, targets, climate_year),
    }


def references_from_runs(run_folder, climate_year):
    """
    Reference costs from finished baseline and emission-target runs (one run folder with
    <climate year>/<scenario>/Summary.xlsx, e.g. the runs of 2026-11), in the format of
    reference_info: C_ref from the No_DAC baseline, and per target C* (DAC), C_on
    (Onshore_DAC_only) and C_offonly (Offshore_DAC_only). S_off,max and C_offmax are not
    known (None); they are only needed for --epsilon_rule on_offmax.

    :param run_folder: folder of the runs
    :param climate_year: climate year
    :return: dict with C_ref, penalty_ref and references (one dict per target)
    """
    folder = Path(run_folder) / str(climate_year)

    def summary(scenario):
        return pd.read_excel(folder / scenario / "Summary.xlsx")

    def penalty(row):
        # Summary.xlsx has the name of the objective, not its value: penalty not known
        value = row.get("objective")
        if isinstance(value, (int, float)):
            return float(value - row["total_npv"])
        return None

    baseline = summary(BASELINE_SCENARIO[0])
    baseline = baseline[baseline["case"].astype(str).str.contains("_baseline_")].iloc[
        -1
    ]
    by_target = {}
    for scenario, key in (
        ("DAC", "C_star"),
        ("Onshore_DAC_only", "C_on"),
        ("Offshore_DAC_only", "C_offonly"),
    ):
        for _, row in summary(scenario).iterrows():
            match = re.search(r"neg_E_(\d+(?:\.\d+)?)Mt", str(row["case"]))
            if match is None:
                continue
            q = float(match.group(1)) * 1e6
            reference = by_target.setdefault(q, {"Q": q})
            reference[key] = float(row["total_npv"])
            reference[f"penalty_{key}"] = penalty(row)
            reference[f"solver_status_{key}"] = str(row["solver_status"])
    references = []
    for q in sorted(by_target):
        reference = by_target[q]
        if not {"C_star", "C_on"} <= set(reference):
            raise ValueError(f"No C* or C_on at {q} t/yr in {folder}")
        reference.setdefault("C_offonly", None)
        reference.update(S_off_max=None, C_offmax=None)
        references.append(reference)
    return {
        "C_ref": float(baseline["total_npv"]),
        "penalty_ref": penalty(baseline),
        "source": str(folder),
        "references": references,
    }
