"""
Model inputs that the h5 files don't contain.
"""
from functools import lru_cache
from pathlib import Path

import pandas as pd

CLEAN_DATA = Path(__file__).resolve().parents[2] / "clean_data"


@lru_cache
def generic_production_profile(climate_year, kind="total"):
    """
    Generic (existing) electricity production per node (MWh/h, 8760 x node), as written to the model
    (rounded to 0.1 MWh, see create_input_data._define_generic_production). kind: "total", "Biomass", "PV",
    "Run of River", "Wind offshore" or "Wind onshore".
    """
    profiles = pd.read_csv(CLEAN_DATA / "production_profiles_re" / f"production_profiles_re{climate_year}.csv",
                           index_col=0, header=[0, 1])
    return profiles.xs(kind, axis=1, level=1).round(1)
