"""
Runs on typical days store one value per typical hour. k_means_specs/period1/sequence (1-based) gives
the typical hour of every hour of the year, so indexing with it expands a series to 8760 h. Sums over the
expanded series are weighted with k_means_specs/period1/factors, and hourly analyses work unchanged.
"""
import numpy as np


def expander(hdf_file):
    """
    Returns a function that expands an array of typical hours to 8760 h (identity at full resolution)
    """
    if "k_means_specs/period1/sequence" not in hdf_file:
        return lambda values: values
    sequence = hdf_file["k_means_specs/period1/sequence"][:].astype(int) - 1
    n_typical = len(hdf_file["k_means_specs/period1/factors"])
    return lambda values: values[sequence] if len(values) == n_typical else values


def hours(hdf_file):
    """
    Returns a function that reads a time series dataset of hdf_file as 8760 h
    """
    expand = expander(hdf_file)
    return lambda dataset: expand(dataset[:])


def weighting_factor(hdf_file, flows):
    """
    adopt writes the unweighted sum over the typical hours as opex_variable to the h5 file, the
    objective weights it. Returns weighted / unweighted flow to rescale it (1 at full resolution).
    flows are the unexpanded arrays.
    """
    if "k_means_specs/period1/factors" not in hdf_file or not flows:
        return 1
    weights = hdf_file["k_means_specs/period1/factors"][:]
    flow = sum(np.asarray(f) for f in flows)
    if len(flow) != len(weights) or not np.any(flow):
        return 1
    return (flow * weights).sum() / flow.sum()
