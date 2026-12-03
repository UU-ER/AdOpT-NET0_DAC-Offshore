"""
Finds the runs of a results folder (<climate_year>/<case_type>/<time stamp>_<case>/optimization_results.h5)
and parses the case names. The h5 files are the source of truth, so the Summary.xlsx files (which can
still list older runs whose folders were removed) aren't needed.
"""
import re
from pathlib import Path

import pandas as pd

# Case prefix -> DAC configuration. "DAC" must be checked last, it is contained in the other prefixes.
CASE_TYPES = [
    ("No_DAC", "No DAC"),
    ("Offshore_DAC_only", "DAC offshore"),
    ("Onshore_DAC_only", "DAC onshore"),
    ("DAC", "DAC"),
]
H5_NAME = "optimization_results.h5"


def get_dac_configuration(case):
    for prefix, label in CASE_TYPES:
        if case.startswith(prefix):
            return label
    raise ValueError(f"Unknown case type: {case}")


def get_emission_target(case):
    if case.startswith("No_DAC"):
        return "none"
    if "max_neg_E" in case:
        return "max"
    match = re.search(r"neg_E_(\d+)pct", case)
    if match:
        return f"{match.group(1)}%"
    match = re.search(r"neg_E_(\d+)Mt", case)
    if match:
        return f"{match.group(1)} Mt"
    raise ValueError(f"Unknown emission target: {case}")


def get_climate_year(case):
    match = re.search(r"cy(\d{4})", case)
    if match:
        return int(match.group(1))
    raise ValueError(f"Unknown climate year: {case}")


def find_runs(root):
    """
    One row per case with the result folder. If a case was run more than once, the latest run is kept.
    """
    rows = []
    for path_h5 in sorted(Path(root).glob(f"*/*/*/{H5_NAME}")):
        folder = path_h5.parent.name
        run_id, case = folder.split("_", 1)
        # the folder name ends with the run number ("-1"), the case name doesn't
        case = re.sub(r"-\d+$", "", case)
        rows.append(dict(case=case, run_id=run_id, result_path=str(path_h5.parent),
                         dac_configuration=get_dac_configuration(case),
                         emission_target=get_emission_target(case),
                         climate_year=get_climate_year(case)))
    runs = pd.DataFrame(rows).sort_values("run_id").drop_duplicates("case", keep="last")
    target_Mt = runs["emission_target"].str.extract(r"(\d+) Mt", expand=False).astype(float)
    runs["target_Mt"] = target_Mt.fillna(0)
    return runs.sort_values(["climate_year", "dac_configuration", "target_Mt"]).reset_index(drop=True)
