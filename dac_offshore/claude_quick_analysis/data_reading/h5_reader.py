"""
Reads one optimization_results.h5 in a single pass, and only the datasets the analyses need.

The result files are ~420 MB with ~16,600 datasets and live on a network share (A:), where every dataset
access costs a round trip and the throughput is ~20 MB/s. So reading the whole file (driver="core") or
walking all datasets is slow (20-40 s). Opening the file once and reading only the listed variables takes
~8-10 s (cold; a second read is served from the OS cache). The network flows (one series per arc and direction) are the most expensive part and only read
when asked for. Only the CO2 pipeline arcs are read from the network design by default (the electricity
arcs are ~4,000 small datasets, ~4 s); the summary has the total network cost.
"""
import h5py
import numpy as np

from .tsa_hours import expander, weighting_factor

# Annual sums per node and technology
OPERATION_VARIABLES = ["electricity_output", "electricity_input", "curtailment_electricity", "heat_output",
                       "heat_input", "ohmic_heating", "CO2captured_output", "CO2captured_input", "gas_input",
                       "max_out", "spilling"]
# Annual sums per node of the electricity balance
BALANCE_VARIABLES = ["demand", "generic_production", "import", "export", "network_consumption"]

# Hourly group -> (technology prefixes, variable), summed per node
HOURLY_GROUPS = {
    "onwind_out": (("Onshore_Wind",), "electricity_output"),
    "onwind_cur": (("Onshore_Wind",), "curtailment_electricity"),
    "offwind_out": (("Offshore_Wind",), "electricity_output"),
    "offwind_cur": (("Offshore_Wind",), "curtailment_electricity"),
    "pv_out": (("PV",), "electricity_output"),
    "pv_cur": (("PV",), "curtailment_electricity"),
    "dac_el": (("DAC_Adsorption",), "electricity_input"),
    "dac_co2": (("DAC_Adsorption",), "CO2captured_output"),
    "dac_max_out": (("DAC_Adsorption",), "max_out"),
    "hp_el": (("HeatPump",), "electricity_input"),
    "battery_in": (("Storage_Battery",), "electricity_input"),
    "battery_out": (("Storage_Battery",), "electricity_output"),
    "hydro_in": (("Storage_PumpedHydro",), "electricity_input"),
    "hydro_out": (("Storage_PumpedHydro",), "electricity_output"),
    "gas_out": (("PowerPlant_Gas",), "electricity_output"),
    "thermal_out": (("PowerPlant",), "electricity_output"),
}
HOURLY_BALANCE = {"demand": "demand", "generic": "generic_production", "import": "import", "export": "export"}


def scalar(dataset):
    value = dataset[()]
    if isinstance(value, np.ndarray):
        value = value.sum() if value.dtype.kind in "fiu" else value.ravel()[0]
    return value.decode() if isinstance(value, bytes) else value


def read_summary(hdf_file):
    return {key: scalar(dataset) for key, dataset in hdf_file["summary"].items()}


def read_run(path_h5, hourly=False, network_flows=False, networks=("CO2_Pipeline",)):
    """
    Returns a dict with
    - summary: the summary group as a dict
    - design: rows (kind, node, technology, size, capex, opex_fixed, opex_variable); networks have kind
      "network", node = arc, technology = network
    - operation: rows (node, technology, variable, value) with annual sums, plus for DAC units the
      number of hours below half load
    - balance: rows (node, variable, value) with annual sums of the electricity balance
    - hourly (if hourly): nodes and one float32 array (node x 8760 h) per group in HOURLY_GROUPS and
      HOURLY_BALANCE
    - network_metrics (if network_flows): total flow and circulation per network type
    networks: networks whose arcs are read into design (None: all)
    Typical-day runs are expanded to 8760 h, so all sums are annual values.
    """
    design, operation, balance = [], [], []
    with h5py.File(path_h5, "r") as hdf_file:
        expand = expander(hdf_file)
        typical_days = "k_means_specs/period1/sequence" in hdf_file
        summary = read_summary(hdf_file)
        design_nodes = hdf_file["design/nodes/period1"]
        operation_nodes = hdf_file["operation/technology_operation/period1"]
        balance_nodes = hdf_file["operation/energy_balance/period1"]
        nodes = list(design_nodes)
        arrays = {}

        def add_hourly(group, i, values):
            if group not in arrays:
                arrays[group] = np.zeros((len(nodes), len(values)), dtype=np.float32)
            arrays[group][i] += values

        for i, node in enumerate(nodes):
            for technology, tec_design in design_nodes[node].items():
                tec_operation = operation_nodes[node][technology]
                available = set(tec_operation)
                raw = {v: tec_operation[v][:] for v in OPERATION_VARIABLES if v in available}
                series = {v: expand(values) for v, values in raw.items()}
                for variable, values in series.items():
                    if variable != "max_out":
                        operation.append((node, technology, variable, float(values.sum())))
                if technology.startswith("DAC_Adsorption") and series["max_out"].max() > 1:
                    max_out = series["max_out"]
                    load = series["CO2captured_output"] / np.maximum(max_out, 1e-9)
                    operation.append((node, technology, "max_out", float(max_out.sum())))
                    operation.append((node, technology, "hours_below_half_load", float((load < 0.5).sum())))
                if hourly:
                    for group, (prefixes, variable) in HOURLY_GROUPS.items():
                        if technology.startswith(prefixes) and variable in series:
                            add_hourly(group, i, series[variable])

                # variable OPEX of typical-day runs: rescale with the flows (outputs, inputs if there are none)
                factor = 1
                if "k_means_specs/period1/factors" in hdf_file:
                    outputs = [v for k, v in raw.items() if k.endswith("_output")]
                    inputs = [v for k, v in raw.items() if k.endswith("_input")]
                    factor = weighting_factor(hdf_file, outputs if any(o.any() for o in outputs) else inputs)
                design.append(dict(kind="technology", node=node, technology=technology,
                                   size=scalar(tec_design["size"]), capex=scalar(tec_design["capex_tot"]),
                                   opex_fixed=scalar(tec_design["opex_fixed"]),
                                   opex_variable=scalar(tec_design["opex_variable"]) * factor))

            electricity = balance_nodes[node]["electricity"] if "electricity" in balance_nodes[node] else {}
            for variable in BALANCE_VARIABLES:
                if variable in electricity:
                    values = expand(electricity[variable][:])
                    balance.append((node, variable, float(values.sum())))
                    group = next((g for g, v in HOURLY_BALANCE.items() if v == variable), None)
                    if hourly and group:
                        add_hourly(group, i, values)

        network_design = hdf_file["design/networks/period1"]
        network_operation = hdf_file["operation/networks/period1"]
        flows = {}
        for network in network_design:
            if networks is not None and network not in networks and not network_flows:
                continue
            for arc, arc_design in network_design[network].items():
                from_node, to_node = scalar(arc_design["fromNode"]), scalar(arc_design["toNode"])
                factor = 1
                if network_flows or "k_means_specs/period1/factors" in hdf_file:
                    flow = network_operation[network][arc]["flow"][:]
                    factor = weighting_factor(hdf_file, [flow])
                    if network_flows:
                        flows[(network, from_node, to_node)] = expand(flow)
                design.append(dict(kind="network", node=f"{from_node}-{to_node}", technology=network,
                                   size=scalar(arc_design["size"]), capex=scalar(arc_design["capex"]),
                                   opex_fixed=scalar(arc_design["opex_fixed"]),
                                   opex_variable=scalar(arc_design["opex_variable"]) * factor))

    result = dict(summary=summary, design=design, operation=operation, balance=balance,
                  typical_days=typical_days)
    if hourly:
        result["hourly"] = dict(nodes=nodes, **arrays)
    if network_flows:
        result["network_metrics"] = get_network_metrics(flows)
    return result


def get_network_metrics(flows):
    """
    Total flow and circulation per network type. Each direction of a connection is a separate arc, so
    circulation is the sum over hours of min(flow i->j, flow j->i). CO2 pipelines are stored once, so
    their circulation is 0 by construction.
    """
    metrics = {}
    for (network, i, j), flow in flows.items():
        group = "co2" if network == "CO2_Pipeline" else "electricity"
        metrics[f"flow_{group}"] = metrics.get(f"flow_{group}", 0) + float(np.abs(flow).sum())
        reverse = flows.get((network, j, i))
        if reverse is not None and str(i) < str(j):
            circulation = float(np.minimum(flow, reverse).sum())
            metrics[f"circulation_{group}"] = metrics.get(f"circulation_{group}", 0) + circulation
    return metrics
