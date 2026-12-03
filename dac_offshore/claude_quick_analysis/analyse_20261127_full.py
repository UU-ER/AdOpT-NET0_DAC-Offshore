"""
Figures and tables for analysis_2040_20261127_full_resolution.md: full-resolution emission target runs of
2026-11-27 (results/2040_1). Extract the data first:

    python -m data_reading.extract "A:\\ResearchData\\DAC offshore\\runs\\20261127-results\\results\\2040_1"
        results_20261127_full --hourly --network-flows

-> results_20261127_full/figures/*.png, results_20261127_full/data/analysis_*.csv
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from data_reading.extract import load_hourly

here = Path(__file__).parent
OUT = here / "results_20261127_full"
DATA = OUT / "data"
FIGURES = OUT / "figures"
FIGURES.mkdir(exist_ok=True)
TSA_CAPTURE_COSTS = here / "results_20261127" / "data" / "capture_costs.csv"

CONFIGURATIONS = {"DAC": "Combined", "DAC onshore": "Onshore only", "DAC offshore": "Offshore only"}
CONFIGURATION_COLORS = {"Combined": "#2a78d6", "Onshore only": "#eb6834", "Offshore only": "#1baf7a"}
CLIMATE_YEARS = [1995, 2008, 2009]
TARGETS = [2, 4, 6, 8]
# Cost group -> technology prefixes; electricity networks come from the summary (cost_netws - CO2 pipelines)
COST_GROUPS = {
    "DAC": ("DAC_Adsorption",),
    "Heat pumps for DAC": ("HeatPump",),
    "CO2 transport": ("CO2_Pipeline",),
    "CO2 storage": ("PermanentStorage",),
    "Electricity generation": ("PV", "Onshore_Wind", "Offshore_Wind"),
}
OTHER = "Other system costs"
GROUP_COLORS = {"DAC": "#2a78d6", "Heat pumps for DAC": "#eb6834", "CO2 transport": "#1baf7a",
                "CO2 storage": "#eda100", "Electricity generation": "#e87ba4", OTHER: "#008300"}
GREY = "#52514e"
INK = "#0b0b0b"

plt.rcParams.update({
    "font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "axes.grid.axis": "y", "grid.color": "#e5e5e5", "axes.axisbelow": True, "axes.edgecolor": GREY,
    "xtick.color": GREY, "ytick.color": GREY, "axes.labelcolor": INK, "legend.frameon": False,
})
pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 300)


def save(fig, name):
    fig.savefig(FIGURES / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved {FIGURES / name}")


def show(title, frame, digits=1):
    print(f"\n=== {title}")
    print(frame.round(digits).to_string())


# ---------------------------------------------------------------- data
runs = pd.read_csv(DATA / "runs.csv")
runs["configuration"] = runs["dac_configuration"].map(CONFIGURATIONS)
baseline = runs[runs["dac_configuration"] == "No DAC"].set_index("climate_year")
runs["baseline"] = runs["climate_year"].map(baseline["case"])
runs = runs.set_index("case")
dac_runs = runs[runs["dac_configuration"] != "No DAC"].sort_values(["target_Mt", "climate_year", "configuration"])
design = pd.read_csv(DATA / "design_costs.csv")
operation = pd.read_csv(DATA / "node_operation.csv")
balance = pd.read_csv(DATA / "balance.csv")
metrics = pd.read_csv(DATA / "run_metrics.csv").set_index("case")


def per_tonne(values):
    """
    (value of the run - value of the No DAC run of the same climate year) / negative emissions
    """
    values = values.reindex(runs.index).fillna(0)
    if isinstance(values, pd.DataFrame):
        delta = values.loc[dac_runs.index].values - values.loc[dac_runs["baseline"]].values
        return pd.DataFrame(delta, index=dac_runs.index, columns=values.columns).div(
            dac_runs["emissions_neg"], axis=0)
    return (values.loc[dac_runs.index].values - values.loc[dac_runs["baseline"]].values) / dac_runs["emissions_neg"]


def operation_sum(prefixes, variable, by="case"):
    selected = operation[operation["technology"].str.startswith(prefixes) & (operation["variable"] == variable)]
    return selected.groupby(by)["value"].sum()


def balance_sum(variable, by="case"):
    return balance[balance["variable"] == variable].groupby(by)["value"].sum()


# ---------------------------------------------------------------- two-level bar axis
def positions():
    """
    x of every (target, climate year, configuration) bar: targets are the upper level, climate years the
    lower level, configurations side by side
    """
    x, gap_cy, gap_target = {}, 0.6, 1.4
    position = 0
    for target in TARGETS:
        for cy in CLIMATE_YEARS:
            for configuration in CONFIGURATION_COLORS:
                x[(target, cy, configuration)] = position
                position += 1
            position += gap_cy
        position += gap_target - gap_cy
    return x


def two_level_axis(ax, x, y_text, configurations=tuple(CONFIGURATION_COLORS)):
    """
    Lower level (climate year) as tick labels, upper level (target) as text below, separators between
    the targets
    """
    ticks = [np.mean([x[(t, cy, c)] for c in configurations]) for t in TARGETS for cy in CLIMATE_YEARS]
    ax.set_xticks(ticks, [str(cy) for _ in TARGETS for cy in CLIMATE_YEARS], fontsize=7.5)
    ax.tick_params(axis="x", length=0)
    for i, target in enumerate(TARGETS):
        bars = [x[(target, cy, c)] for cy in CLIMATE_YEARS for c in configurations]
        ax.text(np.mean(bars), y_text, f"{target} Mt/yr", ha="center", va="top", fontsize=9, color=INK,
                transform=ax.get_xaxis_transform())
        if i:
            ax.axvline(min(bars) - 0.95, color="#d5d4d0", linewidth=0.8, zorder=0)


# ---------------------------------------------------------------- 1. capture costs
dac_runs["capture_cost"] = dac_runs["d_total_npv"] / dac_runs["emissions_neg"]
capture = dac_runs.pivot_table(index=["climate_year", "configuration"], columns="target_Mt", values="capture_cost")
show("Capture cost (EUR/t)", capture, 0)
absolute = dac_runs.sort_values(["climate_year", "configuration", "target_Mt"])
marginal = absolute.groupby(["climate_year", "configuration"])["d_total_npv"].diff().fillna(
    absolute["d_total_npv"]) / 2e6
dac_runs["marginal_cost"] = marginal
show("Marginal cost per 2 Mt step (EUR/t)",
     dac_runs.pivot_table(index=["climate_year", "configuration"], columns="target_Mt", values="marginal_cost"), 0)
best_single = capture.unstack("configuration")
combined_benefit = (best_single.xs("Onshore only", axis=1, level=1).combine(
    best_single.xs("Offshore only", axis=1, level=1), np.minimum) - best_single.xs("Combined", axis=1, level=1))
show("Combined benefit vs. best single configuration (EUR/t)", combined_benefit, 0)
offshore_minus_onshore = (best_single.xs("Offshore only", axis=1, level=1)
                          - best_single.xs("Onshore only", axis=1, level=1))
show("Offshore only - onshore only (EUR/t)", offshore_minus_onshore, 0)

captured_offshore = operation_sum(("DAC_Adsorption_offshore",), "CO2captured_output")
captured = operation_sum(("DAC_Adsorption",), "CO2captured_output")
dac_runs["offshore_share"] = (captured_offshore.reindex(dac_runs.index).fillna(0) / captured.reindex(dac_runs.index))
show("Offshore share of captured CO2", dac_runs.pivot_table(index=["climate_year", "configuration"],
                                                            columns="target_Mt", values="offshore_share"), 2)

x = positions()
fig, ax = plt.subplots(figsize=(10, 3.8))
Y_MIN = 900
for (target, cy, configuration), position in x.items():
    run = dac_runs[(dac_runs["target_Mt"] == target) & (dac_runs["climate_year"] == cy)
                   & (dac_runs["configuration"] == configuration)].iloc[0]
    ax.bar(position, run["capture_cost"] - Y_MIN, 0.88, bottom=Y_MIN, color=CONFIGURATION_COLORS[configuration],
           edgecolor="white", linewidth=1)
ax.set_ylim(Y_MIN, 1170)
ax.set_ylabel("Average capture cost (EUR/t CO2)")
two_level_axis(ax, x, -0.09)
# axis break marks: the bars start at 900, not at 0
for dy in (0.0, 0.025):
    ax.plot([-0.012, 0.012], [dy - 0.01, dy + 0.01], transform=ax.transAxes, color=GREY, clip_on=False, lw=1)
ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c, label=k) for k, c in CONFIGURATION_COLORS.items()],
          loc="upper left", ncol=3, fontsize=8.5)
fig.tight_layout()
save(fig, "fig1_capture_cost.png")

# ---------------------------------------------------------------- 2. cost by group
design["cost"] = design[["capex", "opex_fixed", "opex_variable"]].sum(axis=1)
design["group"] = OTHER
for group, prefixes in COST_GROUPS.items():
    design.loc[design["technology"].str.startswith(prefixes), "group"] = group
# only CO2 pipelines are read from the network design; electricity networks = summary network cost - CO2 pipelines
design = design[(design["kind"] == "technology") | (design["technology"] == "CO2_Pipeline")]
costs = design.groupby(["case", "group"])["cost"].sum().unstack(fill_value=0)
pipelines = costs["CO2 transport"]
details = pd.DataFrame({
    "Electricity networks": runs["cost_netws"] - pipelines.reindex(runs.index).fillna(0),
    "Batteries": design[design["technology"].str.startswith("Storage_Battery")].groupby("case")["cost"].sum(),
    "Other technologies": design[(design["group"] == OTHER)
                                 & ~design["technology"].str.startswith("Storage_Battery")].groupby("case")["cost"].sum(),
    "Imports + carbon cost": runs["cost_imports"] - runs["cost_exports"] + runs["carbon_cost"] - runs["carbon_revenue"],
    "PV": design[design["technology"] == "PV"].groupby("case")["cost"].sum(),
    "Onshore wind": design[design["technology"] == "Onshore_Wind"].groupby("case")["cost"].sum(),
    "Offshore wind": design[design["technology"] == "Offshore_Wind"].groupby("case")["cost"].sum(),
}).fillna(0)
costs[OTHER] = details[["Electricity networks", "Batteries", "Other technologies", "Imports + carbon cost"]].sum(axis=1)
closure = (costs[list(GROUP_COLORS)].sum(axis=1) - runs["total_npv"]).abs().max()
print(f"\nCost groups vs. total_npv: largest deviation {closure:.3f} EUR")
by_group = per_tonne(costs[list(GROUP_COLORS)])
by_detail = per_tonne(details)
breakdown = pd.concat([dac_runs[["climate_year", "configuration", "target_Mt", "capture_cost"]], by_group,
                       by_detail], axis=1)
breakdown.to_csv(DATA / "analysis_cost_by_group.csv")
show("Capture cost by group (EUR/t)", breakdown.sort_values(["climate_year", "configuration", "target_Mt"])
     .set_index(["climate_year", "configuration", "target_Mt"]), 0)
ranges = breakdown.groupby("configuration")[list(GROUP_COLORS) + list(details)].agg(["min", "max"])
show("Ranges by configuration (EUR/t)", ranges.T.unstack(), 0)

fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
x_group = {}
position = 0
for target in TARGETS:
    for cy in CLIMATE_YEARS:
        x_group[(target, cy)] = position
        position += 1
    position += 0.8
for ax, configuration in zip(axes, CONFIGURATION_COLORS):
    for (target, cy), position in x_group.items():
        run = breakdown[(breakdown["target_Mt"] == target) & (breakdown["climate_year"] == cy)
                        & (breakdown["configuration"] == configuration)].iloc[0]
        bottom_pos = bottom_neg = 0
        for group, color in GROUP_COLORS.items():
            value = run[group]
            bottom = bottom_pos if value >= 0 else bottom_neg
            ax.bar(position, value, 0.8, bottom=bottom, color=color, edgecolor="white", linewidth=0.8,
                   label=group if position == 0 else None)
            if value >= 0:
                bottom_pos += value
            else:
                bottom_neg += value
        ax.scatter(position, run["capture_cost"], color=INK, marker="D", s=12, zorder=3,
                   label="Total" if position == 0 else None)
    ax.axhline(0, color=GREY, linewidth=0.8)
    ax.set_xticks(list(x_group.values()), [str(cy)[2:] for (_, cy) in x_group], fontsize=7.5)
    ax.tick_params(axis="x", length=0)
    for target in TARGETS:
        ax.text(np.mean([x_group[(target, cy)] for cy in CLIMATE_YEARS]), -0.08, f"{target} Mt", ha="center",
                va="top", transform=ax.get_xaxis_transform(), fontsize=8.5)
    ax.set_title(configuration, fontsize=10)
axes[0].set_ylabel("Capture cost (EUR/t CO2)")
fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=7, bbox_to_anchor=(0.5, 1.06),
           fontsize=8.5)
fig.text(0.5, -0.04, "Lower label: climate year ('95, '08, '09); upper label: negative emission target",
         ha="center", fontsize=8, color=GREY)
fig.tight_layout()
save(fig, "fig2_cost_by_group.png")

# ---------------------------------------------------------------- 3. DAC energy
energy = pd.DataFrame({
    "dac_el": operation_sum(("DAC_Adsorption",), "electricity_input"),
    "ohmic": operation_sum(("DAC_Adsorption",), "ohmic_heating"),
    "heat": operation_sum(("DAC_Adsorption",), "heat_input"),
    "hp_el": operation_sum(("HeatPump",), "electricity_input"),
    "hp_heat": operation_sum(("HeatPump",), "heat_output"),
    "captured": captured,
    "max_out": operation_sum(("DAC_Adsorption",), "max_out"),
}).reindex(dac_runs.index).fillna(0)
for side in ["onshore", "offshore"]:
    energy[f"captured_{side}"] = operation_sum((f"DAC_Adsorption_{side}",), "CO2captured_output")
    energy[f"el_{side}"] = (operation_sum((f"DAC_Adsorption_{side}",), "electricity_input")
                            + operation_sum(("HeatPump_SeaWaterSourced" if side == "offshore"
                                             else "HeatPump_AirSourced",), "electricity_input"))
energy = energy.fillna(0)
energy["el_per_t"] = (energy["dac_el"] + energy["hp_el"]) / energy["captured"]
energy["dac_el_wo_ohmic_per_t"] = (energy["dac_el"] - energy["ohmic"]) / energy["captured"]
energy["ohmic_per_t"] = energy["ohmic"] / energy["captured"]
energy["hp_el_per_t"] = energy["hp_el"] / energy["captured"]
# heat_input is the heat from the heat pumps; ohmic heating (efficiency 0.97) comes on top
energy["heat_per_t"] = (energy["heat"] + 0.97 * energy["ohmic"]) / energy["captured"]
energy["ohmic_heat_share"] = 0.97 * energy["ohmic"] / (energy["heat"] + 0.97 * energy["ohmic"])
energy["hp_cop"] = energy["hp_heat"] / energy["hp_el"].where(energy["hp_el"] > 1)
energy["el_per_t_onshore"] = energy["el_onshore"] / energy["captured_onshore"]
energy["el_per_t_offshore"] = energy["el_offshore"] / energy["captured_offshore"]
energy["load_factor"] = energy["captured"] / energy["max_out"]
hours_below = operation[operation["variable"] == "hours_below_half_load"].groupby("case")["value"].max()
energy["max_hours_below_half_load"] = hours_below.reindex(energy.index)
# net cost of the additional electricity supply per MWh used by DAC and its heat pumps
energy["supply_cost_per_MWh"] = ((breakdown["Electricity generation"] + breakdown[OTHER])
                                 * dac_runs["emissions_neg"] / (energy["dac_el"] + energy["hp_el"]))
energy["generation_cost_per_MWh"] = (breakdown["Electricity generation"] * dac_runs["emissions_neg"]
                                     / (energy["dac_el"] + energy["hp_el"]))
energy = dac_runs[["climate_year", "configuration", "target_Mt"]].join(energy)
energy.to_csv(DATA / "analysis_dac_energy.csv")
show("DAC energy", energy.drop(columns=["dac_el", "ohmic", "heat", "hp_el", "hp_heat", "captured", "max_out",
                                        "captured_onshore", "captured_offshore", "el_onshore", "el_offshore"])
     .sort_values(["climate_year", "configuration", "target_Mt"]).set_index(["climate_year", "configuration",
                                                                             "target_Mt"]), 2)

fig, axes = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True)
for (target, cy, configuration), position in x.items():
    run = energy[(energy["target_Mt"] == target) & (energy["climate_year"] == cy)
                 & (energy["configuration"] == configuration)].iloc[0]
    color = CONFIGURATION_COLORS[configuration]
    # electricity per tonne split: DAC without ohmic, ohmic heating, heat pumps (hatched shades)
    parts = [(run["dac_el_wo_ohmic_per_t"], 1.0, None), (run["ohmic_per_t"], 0.55, "////"),
             (run["hp_el_per_t"], 0.3, None)]
    bottom = 0
    for value, alpha, hatch in parts:
        axes[0].bar(position, value, 0.88, bottom=bottom, color=color, alpha=alpha, hatch=hatch,
                    edgecolor="white", linewidth=0.6)
        bottom += value
    axes[1].bar(position, run["supply_cost_per_MWh"], 0.88, color=color, edgecolor="white", linewidth=1)
axes[0].set_ylabel("Electricity (MWh/t CO2)")
for target in TARGETS[1:]:
    axes[0].axvline(min(x[(target, cy, c)] for cy in CLIMATE_YEARS for c in CONFIGURATION_COLORS) - 0.95,
                    color="#d5d4d0", linewidth=0.8, zorder=0)
axes[1].set_ylabel("Net electricity supply cost\n(EUR/MWh of DAC use)")
two_level_axis(axes[1], x, -0.12)
handles = [plt.Rectangle((0, 0), 1, 1, color=c, label=k) for k, c in CONFIGURATION_COLORS.items()]
handles += [plt.Rectangle((0, 0), 1, 1, facecolor=GREY, alpha=a, hatch=h, edgecolor="white", label=l)
            for a, h, l in [(1.0, None, "DAC (w/o ohmic)"), (0.55, "////", "Ohmic heating"), (0.3, None, "Heat pump")]]
axes[0].legend(handles=handles, ncol=6, loc="upper left", fontsize=7.5, bbox_to_anchor=(0, 1.15))
fig.tight_layout()
save(fig, "fig3_dac_energy.png")

# ---------------------------------------------------------------- 4. curtailment and baseload
curtailment = pd.DataFrame({
    "generic": balance_sum("generic_curtailment"),
    "generic_profile": balance_sum("generic_profile"),
    "onshore_wind": operation_sum(("Onshore_Wind",), "curtailment_electricity"),
    "offshore_wind": operation_sum(("Offshore_Wind",), "curtailment_electricity"),
    "pv": operation_sum(("PV",), "curtailment_electricity"),
    "gen_onshore_wind": operation_sum(("Onshore_Wind",), "electricity_output"),
    "gen_offshore_wind": operation_sum(("Offshore_Wind",), "electricity_output"),
    "gen_pv": operation_sum(("PV",), "electricity_output"),
    "gas": operation_sum(("PowerPlant_Gas",), "electricity_output"),
    "battery_out": operation_sum(("Storage_Battery",), "electricity_output"),
    "demand": balance_sum("demand"),
    "import": balance_sum("import"),
    "export": balance_sum("export"),
}).fillna(0) / 1e6  # TWh
curtailment["new_vre"] = curtailment[["onshore_wind", "offshore_wind", "pv"]].sum(axis=1)
curtailment["total"] = curtailment["new_vre"] + curtailment["generic"]
curtailment["new_vre_available"] = curtailment["new_vre"] + curtailment[["gen_onshore_wind", "gen_offshore_wind",
                                                                        "gen_pv"]].sum(axis=1)
curtailment["new_vre_share"] = curtailment["new_vre"] / curtailment["new_vre_available"]
curtailment["generic_share"] = curtailment["generic"] / curtailment["generic_profile"]
curtailment["total_share"] = curtailment["total"] / (curtailment["new_vre_available"]
                                                     + curtailment["generic_profile"])
show("Baseline curtailment (TWh/yr)", curtailment.loc[baseline["case"]].set_index(baseline.index), 2)
node_curtailment = pd.concat([
    balance[balance["variable"] == "generic_curtailment"].assign(technology="Generic"),
    operation[operation["variable"] == "curtailment_electricity"],
]).groupby(["case", "node", "technology"])["value"].sum() / 1e6
for cy, case in baseline["case"].items():
    show(f"Largest curtailment in the {cy} baseline (TWh/yr)",
         node_curtailment.loc[case].sort_values(ascending=False).head(8), 1)
delta_curtailment = pd.DataFrame(curtailment.loc[dac_runs.index].values
                                 - curtailment.loc[dac_runs["baseline"]].values,
                                 index=dac_runs.index, columns=curtailment.columns)
delta_curtailment["new_vre_share_of_added"] = delta_curtailment["new_vre"] / delta_curtailment["new_vre_available"]
delta_curtailment = dac_runs[["climate_year", "configuration", "target_Mt"]].join(delta_curtailment)
delta_curtailment.to_csv(DATA / "analysis_delta_curtailment.csv")
show("Change vs. baseline (TWh/yr)", delta_curtailment.sort_values(["climate_year", "configuration", "target_Mt"])
     .set_index(["climate_year", "configuration", "target_Mt"])[
         ["generic", "new_vre", "total", "gen_onshore_wind", "gen_offshore_wind", "gen_pv", "gas", "battery_out",
          "new_vre_share_of_added"]], 2)

# Hourly: coverage of DAC demand by the baseline curtailment, DAC operation in curtailment hours
rows = []
for case, run in dac_runs.iterrows():
    nodes, hourly = load_hourly(DATA, case)
    base_nodes, base = load_hourly(DATA, run["baseline"])
    assert nodes == base_nodes
    dac_demand = hourly["dac_el"] + hourly["hp_el"]
    dac_nodes = dac_demand.sum(axis=1) > 0
    base_cur = {"vre": base["onwind_cur"] + base["offwind_cur"] + base["pv_cur"], "generic": base["generic_cur"]}
    base_cur["all"] = base_cur["vre"] + base_cur["generic"]
    run_cur = hourly["onwind_cur"] + hourly["offwind_cur"] + hourly["pv_cur"] + hourly["generic_cur"]
    system_dac = dac_demand.sum(axis=0)
    system_cur = base_cur["all"].sum(axis=0)
    load = hourly["dac_co2"].sum(axis=0) / hourly["dac_max_out"].sum(axis=0)
    high = system_cur >= np.quantile(system_cur, 0.8)
    low = system_cur <= np.quantile(system_cur, 0.2)
    rows.append(dict(
        case=case, dac_GW=system_dac.mean() / 1e3,
        node_coverage=np.minimum(base_cur["all"][dac_nodes], dac_demand[dac_nodes]).sum() / dac_demand.sum(),
        node_coverage_generic=np.minimum(base_cur["generic"][dac_nodes], dac_demand[dac_nodes]).sum()
        / dac_demand.sum(),
        system_coverage=np.minimum(system_cur, system_dac).sum() / system_dac.sum(),
        hours_cur_ge_demand=(system_cur >= system_dac).mean(),
        system_load_min=load.min(), system_load_p5=np.quantile(load, 0.05), hours_fleet_off=(load < 0.05).sum(),
        peak_rank_off_hours=pd.Series(base["battery_out"].sum(axis=0) + base["gas_out"].sum(axis=0)).rank(
            ascending=False)[load < 0.05].median(),
        dac_in_high_cur_vs_low=system_dac[high].mean() / system_dac[low].mean() - 1,
        corr_dac_cur=np.corrcoef(system_dac, run_cur.sum(axis=0))[0, 1],
        d_cur_dac_nodes=(run_cur - base_cur["all"])[dac_nodes].sum() / 1e6,
        d_cur_other_nodes=(run_cur - base_cur["all"])[~dac_nodes].sum() / 1e6,
    ))
hourly_stats = dac_runs[["climate_year", "configuration", "target_Mt"]].join(pd.DataFrame(rows).set_index("case"))
hourly_stats.to_csv(DATA / "analysis_hourly_stats.csv")
show("Hourly: coverage and operation", hourly_stats.sort_values(["climate_year", "configuration", "target_Mt"])
     .set_index(["climate_year", "configuration", "target_Mt"]), 2)

# Figure 4: baseline curtailment by source and change in the runs
fig, axes = plt.subplots(1, 2, figsize=(12, 3.8), gridspec_kw=dict(width_ratios=[1, 3.2]))
sources = {"generic": ("Generic production (existing)", "#4a3aa7"), "onshore_wind": ("New onshore wind", "#eda100"),
           "offshore_wind": ("New offshore wind", "#1baf7a"), "pv": ("New PV", "#e87ba4")}
for i, cy in enumerate(CLIMATE_YEARS):
    bottom = 0
    for source, (label, color) in sources.items():
        value = curtailment.loc[baseline.loc[cy, "case"], source]
        axes[0].bar(i, value, 0.7, bottom=bottom, color=color, edgecolor="white", label=label if i == 0 else None)
        bottom += value
    axes[0].text(i, bottom + 3, f"{bottom:.0f}", ha="center", fontsize=8, color=INK)
axes[0].set_xticks(range(3), CLIMATE_YEARS)
axes[0].set_ylabel("Curtailment in No DAC (TWh/yr)")
axes[0].set_title("Baseline", fontsize=10)
for (target, cy, configuration), position in x.items():
    run = delta_curtailment[(delta_curtailment["target_Mt"] == target) & (delta_curtailment["climate_year"] == cy)
                            & (delta_curtailment["configuration"] == configuration)].iloc[0]
    bottom_pos = bottom_neg = 0
    for source, (label, color) in sources.items():
        value = run[source]
        bottom = bottom_pos if value >= 0 else bottom_neg
        axes[1].bar(position, value, 0.88, bottom=bottom, color=color, edgecolor="white", linewidth=0.5)
        bottom_pos, bottom_neg = (bottom_pos + value, bottom_neg) if value >= 0 else (bottom_pos, bottom_neg + value)
    axes[1].scatter(position, run["total"], marker="D", s=9, color=INK, zorder=3)
axes[1].axhline(0, color=GREY, linewidth=0.8)
axes[1].set_ylabel("Change vs. No DAC (TWh/yr)")
axes[1].set_title("Change in the DAC runs (three bars per climate year: combined, onshore only, offshore only)",
                  fontsize=9)
two_level_axis(axes[1], x, -0.12)
fig.tight_layout()
fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", bbox_to_anchor=(0.5, 1.07), ncol=4,
           fontsize=8.5)
save(fig, "fig4_curtailment.png")

# Figure 5: two weeks of system DAC demand vs. curtailment (combined, 8 Mt)
fig, axes = plt.subplots(3, 1, figsize=(11, 6.5), sharex=True)
start = 24 * 60  # 1 March
window = slice(start, start + 24 * 14)
for ax, cy in zip(axes, CLIMATE_YEARS):
    case = dac_runs[(dac_runs["climate_year"] == cy) & (dac_runs["configuration"] == "Combined")
                    & (dac_runs["target_Mt"] == 8)].index[0]
    nodes, hourly = load_hourly(DATA, case)
    _, base = load_hourly(DATA, baseline.loc[cy, "case"])
    hours = np.arange(window.stop - window.start) / 24
    generic = base["generic_cur"].sum(axis=0)[window] / 1e3
    vre = (base["onwind_cur"] + base["offwind_cur"] + base["pv_cur"]).sum(axis=0)[window] / 1e3
    ax.fill_between(hours, 0, generic, color="#4a3aa7", alpha=0.35, linewidth=0, label="Baseline curtailment: generic")
    ax.fill_between(hours, generic, generic + vre, color="#eda100", alpha=0.45, linewidth=0,
                    label="Baseline curtailment: new wind/PV")
    run_cur = (hourly["onwind_cur"] + hourly["offwind_cur"] + hourly["pv_cur"] + hourly["generic_cur"]).sum(axis=0)
    ax.plot(hours, run_cur[window] / 1e3, color=GREY, linewidth=1, linestyle="--", label="Curtailment with DAC")
    ax.plot(hours, (hourly["dac_el"] + hourly["hp_el"]).sum(axis=0)[window] / 1e3, color="#2a78d6", linewidth=2,
            label="DAC + heat pump electricity")
    ax.set_ylabel("GW")
    ax.set_title(f"cy {cy}, combined, 8 Mt/yr", fontsize=9, loc="left")
axes[-1].set_xlabel("Days from 1 March")
axes[0].legend(ncol=4, fontsize=7.5, loc="upper left", bbox_to_anchor=(0, 1.35))
fig.tight_layout()
save(fig, "fig5_two_weeks.png")

# ---------------------------------------------------------------- 5. where DAC is built
dac_operation = operation[operation["technology"].str.startswith("DAC_Adsorption")
                          & (operation["variable"] == "CO2captured_output") & (operation["value"] > 1e3)]
sites = []
for case, group in dac_operation.groupby("case"):
    offshore = group["technology"].str.endswith("offshore")
    group = group.sort_values("value", ascending=False)
    sites.append(dict(case=case, n_onshore=(~offshore).sum(), n_offshore=offshore.sum(),
                      sites=", ".join(f"{n} {v / 1e6:.1f}" for n, v in zip(group["node"], group["value"]))))
sites = dac_runs[["climate_year", "configuration", "target_Mt"]].join(pd.DataFrame(sites).set_index("case"))
sites.to_csv(DATA / "analysis_dac_sites.csv")
print("\n=== DAC sites (Mt/yr)")
print(sites.sort_values(["climate_year", "configuration", "target_Mt"]).to_string())
dac_size = design[design["technology"].str.startswith("DAC_Adsorption")]
print("\nLargest DAC size per technology (t/h):", dac_size.groupby("technology")["size"].max().round(1).to_dict())
dac_unit = (costs["DAC"].reindex(dac_runs.index) / energy["captured"])
show("DAC unit cost per captured t (EUR/t)", dac_runs.assign(unit=dac_unit).pivot_table(
    index=["climate_year", "configuration"], columns="target_Mt", values="unit"), 0)

# capacity changes (GW)
capacity = design[design["technology"].isin(["Onshore_Wind", "Offshore_Wind", "PV"])
                  | design["technology"].str.startswith("Storage_Battery")]
capacity = capacity.assign(technology=capacity["technology"].where(
    ~capacity["technology"].str.startswith("Storage_Battery"), "Battery (GWh)"))
capacity = capacity.groupby(["case", "technology"])["size"].sum().unstack() / 1e3
show("Baseline capacities (GW, GWh)", capacity.loc[baseline["case"]].set_index(baseline.index), 1)
delta_capacity = pd.DataFrame(capacity.loc[dac_runs.index].values - capacity.loc[dac_runs["baseline"]].values,
                              index=dac_runs.index, columns=capacity.columns)
show("Capacity change vs. baseline (GW, GWh)", dac_runs[["climate_year", "configuration", "target_Mt"]]
     .join(delta_capacity).sort_values(["climate_year", "configuration", "target_Mt"])
     .set_index(["climate_year", "configuration", "target_Mt"]), 1)

# ---------------------------------------------------------------- 6. typical days vs. full resolution
tsa = pd.read_csv(TSA_CAPTURE_COSTS)
tsa["configuration"] = tsa["configuration"].map({"DAC": "Combined", "onshore only": "Onshore only",
                                                 "offshore only": "Offshore only"})
full = dac_runs[["climate_year", "configuration", "target_Mt", "capture_cost", "offshore_share"]].assign(
    variant="full_new")
comparison = pd.concat([full, tsa[full.columns]]).pivot_table(
    index=["climate_year", "configuration", "target_Mt"], columns="variant", values="capture_cost")
for variant in ["TD10", "TD20", "TD40", "old_full"]:
    comparison[f"{variant}-full"] = comparison[variant] - comparison["full_new"]
comparison.to_csv(DATA / "analysis_tsa_comparison.csv")
show("Capture cost: typical days and pre-fix full vs. new full (EUR/t)", comparison, 0)
error = comparison[[c for c in comparison if c.endswith("-full")]]
show("Error summary by climate year (EUR/t): mean / min / max", error.groupby("climate_year").agg(
    ["mean", "min", "max"]).T.unstack(), 0)
gap = comparison.reset_index().pivot_table(index=["climate_year", "target_Mt"], columns="configuration",
                                           values=["full_new", "TD20", "TD40"])
gap_rows = {}
for variant in ["full_new", "TD20", "TD40"]:
    gap_rows[variant] = gap[(variant, "Offshore only")] - gap[(variant, "Onshore only")]
show("Offshore - onshore by variant (EUR/t)", pd.DataFrame(gap_rows), 0)
share = pd.concat([full, tsa[full.columns]]).query("configuration == 'Combined'").pivot_table(
    index=["climate_year", "target_Mt"], columns="variant", values="offshore_share")
show("Offshore share of combined", share, 2)

# ---------------------------------------------------------------- 7. checks
checks = dac_runs[["climate_year", "configuration", "target_Mt", "solver_status", "time_total"]].copy()
checks["d_emissions_pos_Mt"] = (dac_runs["emissions_pos"].values
                                - baseline.set_index("case").loc[dac_runs["baseline"], "emissions_pos"].values) / 1e6
checks["penalty_MEUR"] = (dac_runs["ub"] - dac_runs["total_npv"]) / 1e6
checks["imports_carbon_EUR_t"] = by_detail["Imports + carbon cost"]
checks = checks.join(metrics[["circulation_electricity", "circulation_co2", "flow_co2"]])
checks["co2_pipeline_flow_per_t"] = checks["flow_co2"] / dac_runs["emissions_neg"]
show("Checks", checks.sort_values(["climate_year", "configuration", "target_Mt"]), 3)
print("Baseline penalties (M EUR):", ((baseline["ub"] - baseline["total_npv"]) / 1e6).round(2).to_dict())
print("Baseline solve time (s):", baseline["time_total"].round(0).to_dict())
