"""
Extracts all runs of a results folder into tables, reading every h5 file once (h5_reader.read_run).
Files are read in parallel (the network share is latency-bound, so several processes are much faster than
one), and each run is cached locally, so a rerun only reads new or changed files.

    python -m data_reading.extract <results folder> <output folder> [--hourly] [--network-flows] [--workers 8]

Output in <output folder>/data:
- runs.csv: one row per run with the h5 summary, the parsed case and the capture cost vs. No DAC of the
  same climate year (also saved as Summary_2040_processed.csv for the older plot scripts)
- design_costs.csv: size and annualised costs per technology and CO2 pipeline arc
- node_operation.csv: annual sums per node, technology and variable (long format)
- balance.csv: annual electricity balance per node, incl. curtailment of the generic production
  (profile - generic_production; full resolution only)
- run_metrics.csv (--network-flows): network flow and circulation
- hourly/<case>.npz (--hourly): one array (node x 8760 h) per group, see h5_reader.HOURLY_GROUPS, plus
  "generic_cur"
"""
import argparse
import pickle
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from .h5_reader import read_run
from .inputs import generic_production_profile
from .runs import H5_NAME, find_runs

CACHE_VERSION = 1


def read_cached(path_h5, cache_dir, hourly, network_flows):
    """
    read_run with a local cache, keyed by the file's size and modification time and the options
    """
    stat = Path(path_h5).stat()
    key = (CACHE_VERSION, stat.st_size, stat.st_mtime_ns)
    cache_file = Path(cache_dir) / f"{Path(path_h5).parent.name}.pkl"
    if cache_file.exists():
        with open(cache_file, "rb") as file:
            cached = pickle.load(file)
        if (cached["key"] == key and (cached["result"].get("hourly") is not None or not hourly)
                and ("network_metrics" in cached["result"] or not network_flows)):
            return cached["result"]
    result = read_run(path_h5, hourly=hourly, network_flows=network_flows)
    with open(cache_file, "wb") as file:
        pickle.dump(dict(key=key, result=result), file, protocol=pickle.HIGHEST_PROTOCOL)
    return result


def add_generic_curtailment(result, climate_year):
    """
    Curtailment of the generic production = profile - generic_production (both MWh)
    """
    if result["typical_days"]:
        return
    profile = generic_production_profile(climate_year)
    actual = {node: value for node, variable, value in result["balance"] if variable == "generic_production"}
    for node in actual:
        if node in profile:
            result["balance"].append((node, "generic_profile", float(profile[node].sum())))
            result["balance"].append((node, "generic_curtailment", float(profile[node].sum() - actual[node])))
    hourly = result.get("hourly")
    if hourly is not None and "generic" in hourly:
        nodes = hourly["nodes"]
        profiles = np.array([profile[node].to_numpy() if node in profile else np.zeros(8760) for node in nodes],
                            dtype=np.float32)
        hourly["generic_cur"] = np.clip(profiles - hourly["generic"], 0, None)


def table(results, part, columns):
    frames = [pd.DataFrame(result[part], columns=columns).assign(case=case) for case, result in results.items()]
    return pd.concat(frames, ignore_index=True)


def extract(root, out, hourly=False, network_flows=False, workers=8):
    data_dir = Path(out) / "data"
    cache_dir = data_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    # cache (~40 MB per run) and hourly arrays are local only
    (data_dir / ".gitignore").write_text("cache/
hourly/
")
    runs = find_runs(root)

    results = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(read_cached, str(Path(run.result_path) / H5_NAME), cache_dir, hourly,
                               network_flows): run.case for run in runs.itertuples()}
        for future in as_completed(futures):
            results[futures[future]] = future.result()
            print(f"Read {futures[future]} ({len(results)}/{len(runs)})")

    climate_year = runs.set_index("case")["climate_year"]
    for case, result in results.items():
        add_generic_curtailment(result, climate_year[case])

    # Runs: parsed case + summary + capture cost vs. No DAC of the same climate year
    summary = pd.DataFrame({case: result["summary"] for case, result in results.items()}).T
    summary = summary.drop(columns="case", errors="ignore")
    for column in summary:
        try:
            summary[column] = pd.to_numeric(summary[column])
        except (ValueError, TypeError):
            pass
    runs = runs.merge(summary, left_on="case", right_index=True)
    no_dac = runs[runs["dac_configuration"] == "No DAC"].set_index("climate_year")
    runs["d_total_npv"] = runs["total_npv"] - runs["climate_year"].map(no_dac["total_npv"])
    runs["specific_capture_cost"] = runs["d_total_npv"] / runs["emissions_neg"].where(runs["emissions_neg"] > 0)
    runs.to_csv(data_dir / "runs.csv", index=False)
    runs.to_csv(data_dir / "Summary_2040_processed.csv", index=False)

    table(results, "design", ["kind", "node", "technology", "size", "capex", "opex_fixed", "opex_variable"]
          ).to_csv(data_dir / "design_costs.csv", index=False)
    table(results, "operation", ["node", "technology", "variable", "value"]).to_csv(
        data_dir / "node_operation.csv", index=False)
    table(results, "balance", ["node", "variable", "value"]).to_csv(data_dir / "balance.csv", index=False)
    if network_flows:
        metrics = pd.DataFrame({case: result["network_metrics"] for case, result in results.items()}).T
        metrics.rename_axis("case").to_csv(data_dir / "run_metrics.csv")
    if hourly:
        hourly_dir = data_dir / "hourly"
        hourly_dir.mkdir(exist_ok=True)
        for case, result in results.items():
            arrays = dict(result["hourly"])
            nodes = np.array(arrays.pop("nodes"))
            # combined groups of extract_hourly_operation.py, used by older scripts
            arrays["wind_out"] = arrays.get("onwind_out", 0) + arrays.get("offwind_out", 0)
            arrays["wind_cur"] = arrays.get("onwind_cur", 0) + arrays.get("offwind_cur", 0)
            np.savez_compressed(hourly_dir / f"{case}.npz", nodes=nodes, **arrays)
    print(f"Saved {data_dir}")
    return runs


def load_hourly(data_dir, case):
    """
    Hourly arrays of a run saved by extract(..., hourly=True): (nodes, {group: node x hour})
    """
    npz = np.load(Path(data_dir) / "hourly" / f"{case}.npz")
    return list(npz["nodes"]), {key: npz[key] for key in npz.files if key != "nodes"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", help="results folder with <climate_year>/<case_type>/<run>/" + H5_NAME)
    parser.add_argument("out", help="output folder (data/ is created in it)")
    parser.add_argument("--hourly", action="store_true", help="also save hourly arrays per node and group")
    parser.add_argument("--network-flows", action="store_true", help="also read all network flows (slow)")
    parser.add_argument("--workers", type=int, default=8)
    arguments = parser.parse_args()
    extract(arguments.root, arguments.out, arguments.hourly, arguments.network_flows, arguments.workers)
