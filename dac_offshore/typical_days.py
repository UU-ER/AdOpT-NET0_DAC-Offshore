"""
Typical days (time series aggregation) for the run scripts, applied on top of
ConfigModel.json (the input data stays untouched). --typical_days 0: full resolution.

Runs with DAC (emission targets, near-optimal exploration) use the typical days of their
No_DAC baseline run:

- The DAC input data is the No_DAC input data plus DAC, heat pumps, CO2 storage and
  the CO2 pipeline, with the same time series. The clustering is therefore done on the
  series of the baseline only, exactly as in the baseline run.
- The series of the added technologies (e.g. DAC and heat pump performance) are
  represented by the same days: the medoid of each typical day, or the extreme day.
  They are not rescaled, so that the coefficients of one technology stay consistent
  with each other (they all come from the same real hour).
- If the baseline results are found, the day sequence is checked against them.
"""
import argparse
import json
import logging
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

import adopt_net0 as adopt
import adopt_net0.data_management.handle_input_data as handle_input_data
from adopt_net0.data_management.handle_input_data import DataHandle
from dac_offshore.global_vars import BASELINE_SCENARIO

log = logging.getLogger(__name__)

TimeSeriesAggregation = handle_input_data.tsam.TimeSeriesAggregation

# Time aggregation settings (the number of typical days is an argument of the scripts)
TD_METHOD = 1  # 1: everything clustered, 2: balances + technologies_with_full_res at full resolution
TECHNOLOGIES_WITH_FULL_RES = None  # None: keep list from ConfigModel.json
EXTREME_PERIODS = True  # add extreme days (highest residual demand, lowest wind and PV) as extra typical days
# best setting of the screening (dac_offshore/claude_quick_analysis/experiment_design_tsa.md, E1)
TSA_SETTINGS = {
    "cluster_method": "hierarchical",
    "representation_method": "medoidRepresentation",
    "extreme_period_method": "append",
    "weighting": "grouped",
}


def apply_typical_days(config, n_days, method, full_res_technologies=None, extreme_periods=False):
    td_config = config["optimization"]["typicaldays"]
    td_config["N"]["value"] = n_days
    td_config["method"]["value"] = method
    td_config["extreme_periods"] = {"value": extreme_periods}
    for name, value in TSA_SETTINGS.items():
        td_config[name] = {"value": value}
    if full_res_technologies is not None:
        td_config["technologies_with_full_res"]["value"] = full_res_technologies


def build_model_reduced_ts(m_api, n_days, method, full_res_technologies=None, extreme_periods=False):
    # Same as ModelApi.build_model, but the typical-day settings are patched in right after
    # ConfigModel.json is read, since clustering happens inside DataHandle.read_data()
    m_api.model = adopt.ModelHub()
    data = m_api.model.data
    read_model_config = data._read_model_config

    def read_model_config_patched():
        read_model_config()
        apply_typical_days(data.model_config, n_days, method, full_res_technologies, extreme_periods)

    data._read_model_config = read_model_config_patched
    m_api.read_data()


def baseline_technologies(input_data_path):
    """(node, technology) of the baseline input data, named as in DataHandle"""
    technologies = set()
    for path in Path(input_data_path).glob("period*/node_data/*/Technologies.json"):
        node = path.parent.name
        at_node = json.loads(path.read_text())
        technologies.update((node, technology) for technology in at_node["new"])
        technologies.update((node, f"{technology}_existing") for technology in at_node["existing"])
    return technologies


class BaselineDaysAggregation:
    """
    Stands in for tsam.TimeSeriesAggregation in DataHandle._cluster_data. Clusters the
    series of the baseline technologies as in the baseline run, and takes the series of
    the added technologies on the same days.
    """

    def __init__(self, time_series, base_technologies, weightDict=None, **kwargs):
        columns = time_series.columns.to_frame(index=False)
        is_added = (columns["type_series"] == "tec_series") & ~pd.Series(
            list(zip(columns["Node"], columns["Key1"]))
        ).isin(base_technologies)
        self.columns = time_series.columns
        self.added = self._subset(time_series, is_added.values)
        self.hours_per_period = kwargs["hoursPerPeriod"]
        base = self._subset(time_series, ~is_added.values)

        # the baseline weights only depend on the baseline series (grouped weighting
        # counts the series per group), the extreme-period helper columns are the same
        weights = {c: w for c, w in (weightDict or {}).items() if c[0] == "extreme_periods"}
        if weightDict and len(weights) < len(weightDict):
            is_helper = base.columns.get_level_values("type_series") == "extreme_periods"
            weights.update(DataHandle._grouped_clustering_weights(base.loc[:, ~is_helper]))
        self.base = TimeSeriesAggregation(base, weightDict=weights if weights else None, **kwargs)
        log.info(f"Typical days from {base.shape[1]} baseline series, "
                 f"{self.added.shape[1]} series of added technologies on the same days")

    @staticmethod
    def _subset(time_series, columns):
        # new column index, so that its levels are built as for the baseline matrix
        # (tsam fails if the level order and the sorted column order differ)
        subset = time_series.loc[:, columns]
        subset.columns = pd.MultiIndex.from_tuples(subset.columns, names=time_series.columns.names)
        return subset

    def __getattr__(self, name):
        # _clusterOrder, _clusterPeriodNoOccur, extremePeriods, ...
        return getattr(self.base, name)

    def createTypicalPeriods(self):
        typical_periods = self.base.createTypicalPeriods()
        if self.added.empty:
            return typical_periods

        # real day of each typical day: medoids, then the appended extreme days
        cluster_order = np.asarray(self.base._clusterOrder)
        center_indices = list(self.base.clusterCenterIndices) + [
            period["stepNo"] for period in getattr(self.base, "extremePeriods", {}).values()
        ]
        if len(center_indices) != len(self.base._clusterPeriodNoOccur) or any(
            cluster_order[day] != cluster for cluster, day in enumerate(center_indices)
        ):
            raise ValueError("Typical days are not real days of their own cluster, use "
                             "medoidRepresentation and extreme_period_method append")

        added = TimeSeriesAggregation(
            self.added,
            noTypicalPeriods=len(center_indices),
            hoursPerPeriod=self.hours_per_period,
            predefClusterOrder=cluster_order,
            predefClusterCenterIndices=center_indices,
            rescaleClusterPeriods=False,
        )
        typical_added = added.createTypicalPeriods()
        typical_added.index = typical_periods.index
        return pd.concat([typical_periods, typical_added], axis=1).reindex(columns=self.columns)


def build_model_baseline_days(m_api, base_technologies, n_days, method, extreme_periods):
    def aggregation(time_series, **kwargs):
        return BaselineDaysAggregation(time_series, base_technologies, **kwargs)

    handle_input_data.tsam.TimeSeriesAggregation = aggregation
    try:
        build_model_reduced_ts(m_api, n_days, method, TECHNOLOGIES_WITH_FULL_RES, extreme_periods)
    finally:
        handle_input_data.tsam.TimeSeriesAggregation = TimeSeriesAggregation


def check_baseline_sequence(m_api, baseline_root):
    """Compares the day sequence with the baseline run (latest run in baseline_root)"""
    runs = sorted((baseline_root / str(m_api.climate_year) / BASELINE_SCENARIO[0]).glob(
        "*_baseline_*/optimization_results.h5"))
    if not runs:
        log.warning(f"No baseline results in {baseline_root}, typical days not checked")
        print(f"WARNING: no baseline results in {baseline_root}, typical days not checked")
        return
    with h5py.File(runs[-1], "r") as f:
        sequence = f["k_means_specs/period1/sequence"][:]
    if not np.array_equal(sequence, m_api.model.data.k_means_specs["period1"]["sequence"]):
        raise ValueError(f"Typical days differ from the baseline run {runs[-1].parent}")
    log.info(f"Typical days are the same as in {runs[-1].parent}")


def add_arguments(parser, typical_days=0, extreme_periods=EXTREME_PERIODS):
    """Typical-day arguments, must be the same for a baseline and the runs that use it"""
    parser.add_argument("--typical_days", type=int, default=typical_days, help="0: full resolution")
    parser.add_argument("--td_method", type=int, default=TD_METHOD, choices=[1, 2])
    parser.add_argument("--extreme_periods", action=argparse.BooleanOptionalAction, default=extreme_periods)
