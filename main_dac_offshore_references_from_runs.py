"""
Reference costs of the near-optimal explorations from finished baseline and
emission-target runs (dac_offshore.near_optimal.model_setup.references_from_runs), so
that the explorations do not solve them again (--references_json).

Writes <out_dir>/references_cy<climate year>_<run folder name>.json, e.g.

    python main_dac_offshore_references_from_runs.py
        --run_folder "A:/ResearchData/DAC offshore/runs/20261127-results/results/2040_1_M1_Extreme_20"

The runs must have the same typical days as the exploration (and the same code and input
data).
"""

import argparse
import json
from pathlib import Path

from dac_offshore.global_vars import CLIMATE_YEARS
from dac_offshore.near_optimal.model_setup import references_from_runs

OUT_DIR = Path("dac_offshore/emission_data")


def main(args):
    run_folder = Path(args.run_folder)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for climate_year in args.climate_years:
        references = references_from_runs(run_folder, climate_year)
        path = out_dir / f"references_cy{climate_year}_{run_folder.name}.json"
        path.write_text(json.dumps(references, indent=2))
        targets = [reference["Q"] / 1e6 for reference in references["references"]]
        print(f"{path}: C_ref and targets {targets} Mt/yr")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run_folder", type=str, required=True)
    parser.add_argument("--climate_years", type=int, nargs="*", default=CLIMATE_YEARS)
    parser.add_argument("--out_dir", type=str, default=str(OUT_DIR))
    main(parser.parse_args())
