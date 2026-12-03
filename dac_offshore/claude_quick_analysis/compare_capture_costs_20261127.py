"""
Capture costs of the 20261127 runs (CF fix): typical days with 20 / 40 (+ extreme) days, full-resolution
No DAC baselines. Capture cost = (total_npv - total_npv of No DAC of the same variant and climate year) / neg_E.
Reference: pre-fix runs from typical_days_capture_cost/data/capture_costs.csv (variant "full", "TD20_HMed").
-> results_20261127/data/*.csv, results_20261127/figures/*.png
"""
import re
from pathlib import Path

import h5py
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

here = Path(__file__).parent
OUT = here / "results_20261127"
RESULTS = Path(r"A:\ResearchData\DAC offshore\runs\20261127-results\results")
VARIANTS = {"full": RESULTS / "2040_1", "TD10": RESULTS / "2040_1_M1_Extreme_10",
            "TD20": RESULTS / "2040_1_M1_Extreme_20", "TD40": RESULTS / "2040_1_M1_Extreme_40"}
SCENARIOS = {"No_DAC": "No DAC", "DAC": "DAC", "Onshore_DAC_only": "onshore only",
             "Offshore_DAC_only": "offshore only"}
CLIMATE_YEARS = [1995, 2008, 2009]
GROUPS = {"DAC_Adsorption": "DAC", "HeatPump": "Heat pumps", "PermanentStorage": "CO2 storage",
          "Onshore_Wind": "Onshore wind", "Offshore_Wind": "Offshore wind", "PV": "PV",
          "Storage_Battery": "Batteries", "PowerPlant_Gas": "Gas power"}


def technology_group(technology):
    return next((g for prefix, g in GROUPS.items() if technology.startswith(prefix)), "Other technologies")


def read_h5(path_h5):
    with h5py.File(path_h5, "r") as f:
        weights = f["k_means_specs/period1/factors"][:] if "k_means_specs/period1/factors" in f else None

        def annual(x):
            return float(x.sum() if weights is None or len(x) != len(weights) else (x * weights).sum())

        row = {"n_days": 365 if weights is None else len(weights) // 24}
        design, operation = f["design/nodes/period1"], f["operation/technology_operation/period1"]
        for node in design:
            for technology in design[node]:
                d, o = design[node][technology], operation[node][technology]
                group = technology_group(technology)
                if technology.startswith("DAC_Adsorption"):
                    side = "offshore" if technology.endswith("offshore") else "onshore"
                    row[f"captured_{side}"] = row.get(f"captured_{side}", 0) + annual(o["CO2captured_output"][:])
                    row[f"dac_size_{side}"] = row.get(f"dac_size_{side}", 0) + d["size"][()].item()
                if group in ["Onshore wind", "Offshore wind", "PV", "Batteries", "Gas power"]:
                    row[f"size_{group}"] = row.get(f"size_{group}", 0) + d["size"][()].item()
                    if "electricity_output" in o:
                        row[f"gen_{group}"] = row.get(f"gen_{group}", 0) + annual(o["electricity_output"][:])
        for network, arcs in f["design/networks/period1"].items():
            if network == "CO2_Pipeline":
                continue
            row["size_Electricity networks"] = row.get("size_Electricity networks", 0) + 0.5 * sum(
                arc["size"][()].item() for arc in arcs.values())
    log = (path_h5.parent / "solver_log.txt").read_text()
    row["work_units"] = float(log.split("work units")[0].rsplit("(", 1)[1])
    return row


rows = []
for variant, root in VARIANTS.items():
    for cy in CLIMATE_YEARS:
        for scenario, label in SCENARIOS.items():
            path = root / str(cy) / scenario / "Summary.xlsx"
            if not path.exists():
                continue
            summary = pd.read_excel(path, sheet_name="Summary")
            summary["folder"] = summary["time_stamp"].apply(lambda t: Path(t).name)
            summary = summary.sort_values("folder").drop_duplicates("case", keep="last")
            for _, run in summary.iterrows():
                try:
                    h5 = read_h5(root / str(cy) / scenario / run["folder"] / "optimization_results.h5")
                except (OSError, FileNotFoundError) as e:  # still being downloaded
                    print("skipped", variant, run["case"], type(e).__name__)
                    continue
                target = re.search(r"neg_E_(\d+)Mt", run["case"])
                rows.append(dict(variant=variant, climate_year=cy, configuration=label,
                                 target_Mt=int(target.group(1)) if target else 0,
                                 status=run["solver_status"], total_npv=run["total_npv"],
                                 emissions_neg=run["emissions_neg"], emissions_pos=run["emissions_pos"],
                                 time_total=run["time_total"],
                                 **h5))

runs = pd.DataFrame(rows).fillna(0)
OUT.joinpath("data").mkdir(parents=True, exist_ok=True)
OUT.joinpath("figures").mkdir(parents=True, exist_ok=True)
runs.to_csv(OUT / "data" / "runs.csv", index=False)

pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 300)
print(runs.status.value_counts())
print(runs[runs.status != "optimal"][["variant", "climate_year", "configuration", "target_Mt", "status"]])

# --- Baselines: new full vs TD vs old full / old TD20_HMed ---
old = pd.read_csv(here / "typical_days_capture_cost" / "data" / "capture_costs.csv")
old_baseline = pd.read_csv(here / "typical_days" / "data" / "runs.csv") if (
        here / "typical_days" / "data" / "runs.csv").exists() else None
base = runs[runs.configuration == "No DAC"].set_index(["variant", "climate_year"])
cols = ["n_days", "total_npv", "emissions_pos"] + sorted(c for c in base if c.startswith(("size_", "gen_"))) + [
    "work_units", "time_total"]
print(base[cols].T.round(1))
base[cols].to_csv(OUT / "data" / "baselines.csv")

# --- Capture costs ---
key = pd.MultiIndex.from_frame(runs[["variant", "climate_year"]])
runs["d_total_npv"] = runs["total_npv"].values - base["total_npv"].reindex(key).values
dac = runs[runs.configuration != "No DAC"].copy()
dac["capture_cost"] = dac["d_total_npv"] / dac["emissions_neg"]
dac["offshore_share"] = dac["captured_offshore"] / (dac["captured_offshore"] + dac["captured_onshore"])
dac = dac.sort_values(["variant", "climate_year", "configuration", "target_Mt"])
dac["marginal_cost"] = dac.groupby(["variant", "climate_year", "configuration"])["d_total_npv"].diff().fillna(
    dac["d_total_npv"]) / 2e6
old = old.assign(variant=old.variant.map({"full": "old_full", "TD20_HMed": "old_TD20_HMed"}))
both = pd.concat([dac, old[dac.columns.intersection(old.columns)]], ignore_index=True)
both.to_csv(OUT / "data" / "capture_costs.csv", index=False)
for value in ["capture_cost", "marginal_cost", "offshore_share"]:
    table = both.pivot_table(index=["climate_year", "configuration", "target_Mt"], columns="variant", values=value)
    print(value)
    print(table.round(3 if value == "offshore_share" else 0))
    table.to_csv(OUT / "data" / f"{value}.csv")
wide = both.pivot_table(index=["variant", "climate_year", "target_Mt"], columns="configuration", values="capture_cost")
wide["offshore_minus_onshore"] = wide["offshore only"] - wide["onshore only"]
wide["combined_benefit"] = wide[["offshore only", "onshore only"]].min(axis=1) - wide["DAC"]
wide.to_csv(OUT / "data" / "configuration_differences.csv")
print(wide.round(0))
print(dac.pivot_table(index=["climate_year", "configuration"], columns="variant",
                      values=["work_units", "time_total"]).round(0))

# --- Figure: capture cost per climate year, variants as line styles ---
COLORS = {"DAC": "#2a78d6", "onshore only": "#eb6834", "offshore only": "#1baf7a"}
STYLES = {"TD20": "-", "TD40": "--", "TD10": ":", "old_full": (0, (1, 1))}
fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
for ax, cy in zip(axes, CLIMATE_YEARS):
    d_cy = both[(both.climate_year == cy) & both.variant.isin(STYLES)]
    for (variant, configuration), d in d_cy.groupby(["variant", "configuration"]):
        ax.plot(d.target_Mt, d.capture_cost, color=COLORS[configuration], marker="o", ms=3,
                ls=STYLES[variant], alpha=0.5 if variant == "old_full" else 1,
                label=f"{configuration}, {variant}")
    ax.set_title(f"cy {cy}", fontsize=10)
    ax.set_xlabel("Negative emission target (Mt/yr)")
    ax.set_xticks([2, 4, 6, 8])
    ax.grid(color="#e5e5e5")
    for side in ["top", "right"]:
        ax.spines[side].set_visible(False)
axes[0].set_ylabel("Average capture cost (EUR/t)")
axes[0].legend(frameon=False, fontsize=6, ncol=1)
fig.tight_layout()
fig.savefig(OUT / "figures" / "fig1_capture_cost.png", dpi=200, bbox_inches="tight")
