"""
Tables for sections 3-5 of the emission target reports that were made interactively before
(analysis_2040_emission_reduction_target.md). Run `python -m data_reading.extract <results> <QA_OUTPUT_DIR> --hourly --network-flows` and
plot_emission_reduction_target.py first (with the same QA_OUTPUT_DIR).
-> data/dac_sites.csv, data/electricity_deltas.csv, data/curtailment_coverage.csv,
   data/battery_peak_hours.csv, data/node_baseline.csv, data/marginal_steps.csv, data/checks.csv
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd

here = Path(__file__).parent
# QA_OUTPUT_DIR: folder with data/ and figures/ (default: this folder)
out = Path(os.environ.get("QA_OUTPUT_DIR", here))
data_dir = out / "data"
CONFIGURATIONS = {"DAC": "DAC", "DAC onshore": "onshore only", "DAC offshore": "offshore only"}
N_PEAK_HOURS = 200

pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 300)

summary = pd.read_csv(data_dir / "Summary_2040_processed.csv").set_index("case")
operation = pd.read_csv(data_dir / "node_operation.csv")
design = pd.read_csv(data_dir / "design_costs.csv")
metrics = pd.read_csv(data_dir / "run_metrics.csv").set_index("case")
baseline_case = summary[summary["dac_configuration"] == "No DAC"].reset_index().set_index("climate_year")["case"]
runs = summary[summary["dac_configuration"] != "No DAC"].copy()
runs["target_Mt"] = runs["emissions_neg"] / 1e6
runs["baseline"] = runs["climate_year"].map(baseline_case)
runs = runs.sort_values(["climate_year", "dac_configuration", "target_Mt"])


def label(case):
    run = runs.loc[case]
    return f"{run['climate_year']} {CONFIGURATIONS[run['dac_configuration']]} {run['target_Mt']:.0f} Mt"


def operation_sum(prefixes, variable):
    """
    Annual sum per case of a variable over all technologies with one of the prefixes (MWh or t)
    """
    selected = operation[operation["technology"].str.startswith(prefixes) & (operation["variable"] == variable)]
    return selected.groupby("case")["value"].sum()


# --- DAC sites, load and specific energy use ---
dac = operation[operation["technology"].str.startswith("DAC_Adsorption")]
dac_values = dac.pivot_table(index=["case", "node", "technology"], columns="variable", values="value",
                             aggfunc="sum").reset_index()
dac_values = dac_values[dac_values["CO2captured_output"] > 1]
rows = []
for case, sites in dac_values.groupby("case"):
    if case not in runs.index:
        continue
    offshore = sites["technology"].str.endswith("offshore")
    captured = sites["CO2captured_output"].sum()
    sites = sites.sort_values("CO2captured_output", ascending=False)
    rows.append(dict(case=case, run=label(case), n_on=(~offshore).sum(), n_off=offshore.sum(),
                     Mt_off=sites.loc[offshore, "CO2captured_output"].sum() / 1e6,
                     load=captured / sites["max_out"].sum(),
                     max_hours_below_half_load=sites["hours_below_half_load"].max(),
                     el_t=sites["electricity_input"].sum() / captured,
                     ohmic_t=sites["ohmic_heating"].sum() / captured,
                     heat_t=sites["heat_input"].sum() / captured,
                     sites=", ".join(f"{n}:{c / 1e6:.1f}" for n, c in
                                     zip(sites["node"], sites["CO2captured_output"]))))
dac_sites = pd.DataFrame(rows).set_index("case")
dac_sites.to_csv(data_dir / "dac_sites.csv")
print(dac_sites.drop(columns="sites").round(2))
print(dac_sites.loc[[c for c in dac_sites.index if "_2Mt" in c or "_8Mt" in c], ["run", "sites"]].to_string())

# --- Electricity balance: change vs. baseline (TWh/yr) ---
balance = pd.DataFrame({
    "gen_offshore_wind": operation_sum(("Offshore_Wind",), "electricity_output"),
    "gen_onshore_wind": operation_sum(("Onshore_Wind",), "electricity_output"),
    "gen_pv": operation_sum(("PV",), "electricity_output"),
    "cur_offshore_wind": operation_sum(("Offshore_Wind",), "curtailment_electricity"),
    "cur_onshore_wind": operation_sum(("Onshore_Wind",), "curtailment_electricity"),
    "cur_pv": operation_sum(("PV",), "curtailment_electricity"),
    "gas_power": operation_sum(("PowerPlant_Gas",), "electricity_output"),
    "other_power": operation_sum(("PowerPlant",), "electricity_output")
    - operation_sum(("PowerPlant_Gas",), "electricity_output"),
    "battery_discharge": operation_sum(("Storage_Battery",), "electricity_output"),
    "dac_el": operation_sum(("DAC_Adsorption",), "electricity_input"),
    "hp_el": operation_sum(("HeatPump",), "electricity_input"),
}).fillna(0) / 1e6
balance["curtailment"] = balance[["cur_offshore_wind", "cur_onshore_wind", "cur_pv"]].sum(axis=1)
balance["available_vre"] = balance["curtailment"] + balance[["gen_offshore_wind", "gen_onshore_wind",
                                                             "gen_pv"]].sum(axis=1)
deltas = balance.loc[runs.index].values - balance.loc[runs["baseline"]].values
deltas = pd.DataFrame(deltas, index=runs.index, columns=balance.columns)
deltas.insert(0, "run", [label(c) for c in runs.index])
deltas["new_vre_curtailed_share"] = deltas["curtailment"] / deltas["available_vre"]
deltas["el_per_t"] = (deltas["dac_el"] + deltas["hp_el"]) / runs["target_Mt"]
deltas.to_csv(data_dir / "electricity_deltas.csv")
print("Baselines (TWh/yr):")
print(balance.loc[baseline_case.values].round(1))
print("Change vs. baseline (TWh/yr):")
print(deltas.round(2).to_string())

# --- Baseline per node: curtailment and VRE (TWh/yr) ---
vre = operation[operation["technology"].isin(["Offshore_Wind", "Onshore_Wind", "PV"])
                & operation["case"].isin(baseline_case.values)]
node_baseline = vre.pivot_table(index=["case", "node", "technology"], columns="variable", values="value",
                                aggfunc="sum").fillna(0) / 1e6
node_baseline["curtailed_share"] = node_baseline["curtailment_electricity"] / (
        node_baseline["curtailment_electricity"] + node_baseline["electricity_output"])
hydro = operation[operation["technology"].str.startswith("Storage_PumpedHydro_Open")
                  & (operation["variable"] == "electricity_output")
                  & operation["case"].isin(baseline_case.values)]
node_baseline = node_baseline.reset_index()
node_baseline.to_csv(data_dir / "node_baseline.csv", index=False)
print("Largest curtailing units in the baselines (TWh/yr):")
print(node_baseline.sort_values("curtailment_electricity", ascending=False).groupby("case").head(4).round(2))
print("Open hydro output (TWh/yr):")
print((hydro.groupby(["case", "node"])["value"].sum() / 1e6).round(1))

# --- Battery capacity: baseline and change ---
batteries = design[design["technology"].str.startswith("Storage_Battery")].groupby("case")["size"].sum() / 1e3
print("Battery capacity (GWh): baselines", batteries.reindex(baseline_case.values).round(0).to_dict())
battery_change = (batteries.reindex(runs.index).values - batteries.reindex(runs["baseline"]).values)

# --- Hourly: curtailment coverage and battery peak hours ---
hourly_dir = data_dir / "hourly"


def load(case):
    npz = np.load(hourly_dir / f"{case}.npz")
    return list(npz["nodes"]), {k: npz[k] for k in npz.files if k != "nodes"}


coverage_rows = []
peak_rows = []
for case in runs.index:
    if not (hourly_dir / f"{case}.npz").exists():
        continue
    nodes, run = load(case)
    _, base = load(runs.loc[case, "baseline"])
    dac_demand = run["dac_el"] + run["hp_el"]  # node x hour
    dac_nodes = dac_demand.sum(axis=1) > 0
    base_cur = base["wind_cur"] + base["pv_cur"]
    run_cur = run["wind_cur"] + run["pv_cur"]
    system_dac, system_cur = dac_demand.sum(axis=0), base_cur.sum(axis=0)
    coverage_rows.append(dict(
        case=case, run=label(case), dac_GW=system_dac.mean() / 1e3,
        node_coverage=np.minimum(base_cur[dac_nodes], dac_demand[dac_nodes]).sum() / dac_demand.sum(),
        system_coverage=np.minimum(system_cur, system_dac).sum() / system_dac.sum(),
        hours_system_curtailment_ge_demand=(system_cur >= system_dac).mean(),
        d_curtailment_dac_nodes=(run_cur - base_cur)[dac_nodes].sum() / 1e6,
        d_curtailment_other=(run_cur - base_cur)[~dac_nodes].sum() / 1e6,
        baseline_curtailment=base_cur.sum() / 1e6))

    # Battery peak hours: hours with the highest baseline battery discharge
    base_discharge = base["battery_out"].sum(axis=0)
    peak = np.argsort(base_discharge)[-N_PEAK_HOURS:]
    new_wind = (run["wind_out"] + run["pv_out"] - base["wind_out"] - base["pv_out"]).sum(axis=0)
    package = new_wind - system_dac  # DAC + the VRE built for it, positive = net export
    hour_of_day = np.arange(len(base_discharge)) % 24
    peak_rows.append(dict(
        case=case, run=label(case),
        base_discharge_18h_GW=base_discharge[hour_of_day == 18].mean() / 1e3,
        base_discharge_12h_GW=base_discharge[hour_of_day == 12].mean() / 1e3,
        new_vre_in_peak_vs_mean=new_wind[peak].mean() / new_wind.mean() - 1,
        dac_in_peak_vs_mean=system_dac[peak].mean() / system_dac.mean() - 1,
        package_in_peak_GW=package[peak].mean() / 1e3,
        d_discharge_in_peak_GW=(run["battery_out"].sum(axis=0) - base_discharge)[peak].mean() / 1e3,
        d_battery_GWh=battery_change[list(runs.index).index(case)]))

coverage = pd.DataFrame(coverage_rows).set_index("case")
coverage.to_csv(data_dir / "curtailment_coverage.csv")
print(coverage.round(2).to_string())
peak_hours = pd.DataFrame(peak_rows).set_index("case")
peak_hours.to_csv(data_dir / "battery_peak_hours.csv")
print(peak_hours.round(2).to_string())

# --- Marginal cost by component for each 2 Mt step (EUR/t) ---
by_group = pd.read_csv(data_dir / "capture_cost_by_group.csv").set_index("case")
components = ["DAC", "Heat pumps", "CO2 transport & storage", "Onshore wind", "Offshore wind", "PV", "Batteries",
              "Electricity networks", "Imports + carbon cost", "total_npv"]
absolute = by_group[components].multiply(by_group["target_Mt"], axis=0)  # M EUR per Mt -> per run
absolute[["climate_year", "dac_configuration", "target_Mt"]] = by_group[["climate_year", "dac_configuration",
                                                                         "target_Mt"]]
absolute = absolute.sort_values(["climate_year", "dac_configuration", "target_Mt"])
steps = absolute.groupby(["climate_year", "dac_configuration"])[components].diff().fillna(absolute[components]) / 2
steps[["climate_year", "dac_configuration", "target_Mt"]] = absolute[["climate_year", "dac_configuration",
                                                                      "target_Mt"]]
steps.to_csv(data_dir / "marginal_steps.csv")
print("Marginal cost by component per 2 Mt step (EUR/t):")
print(steps.round(0).to_string())

# --- Checks: emission cap, penalties, circulation, storage use, all-time battery change ---
checks = pd.DataFrame({
    "run": [label(c) for c in runs.index],
    "status": runs["solver_status"],
    "d_emissions_pos_Mt": (runs["emissions_pos"].values
                           - summary.loc[runs["baseline"], "emissions_pos"].values) / 1e6,
    "penalty_MEUR": (summary.loc[runs.index, "ub"] - summary.loc[runs.index, "total_npv"]) / 1e6,
    "circulation_el_GWh": metrics["circulation_electricity"].reindex(runs.index) / 1e3,
    "circulation_co2_t": metrics["circulation_co2"].reindex(runs.index),
    "util_co2_injection_rate": metrics["util_co2_injection_rate"].reindex(runs.index),
}, index=runs.index)
print("Baseline penalties (M EUR):",
      ((summary.loc[baseline_case.values, "ub"] - summary.loc[baseline_case.values, "total_npv"]) / 1e6)
      .round(1).to_dict())
checks.to_csv(data_dir / "checks.csv")
print(checks.round(3).to_string())
