"""
Cost groups of the DAC model for re-pricing the near-optimal space
(offshore_markup_from_near_optimal_space.md, sections 2, 6, 11 and 13).

A cost group K is the contribution of some technologies and networks to var_npv, in the
same units (annualised EUR/yr, one investment period of one year):

    K = sum over the blocks of  var_capex + var_opex_fixed + sum_t w_t * var_opex_variable[t]

with w_t the occurrence of each (typical) hour. var_capex is the annualised CAPEX and
var_opex_fixed = opex_fixed * var_capex_aux, so K scales with all cost parameters of the
group (unit CAPEX and O&M) when they are multiplied by the same factor.

- K_on, K_mark: onshore / offshore DAC (DAC_Adsorption_onshore / _offshore)
- K_DAC = K_on + K_mark
- K_pipe: all CO2 pipeline networks (CO2_Pipeline*)

DAC CAPEX is linear (capex_model 1, no fixed cost), so K_on = a_on * S_on and
K_mark = a_off * S_off with a = annualised unit CAPEX * (1 + opex_fixed) (checked by
dac_cost_coefficients). The CO2 pipeline cost is linear in the arc sizes (only gamma2
per arc), but not proportional to an exploration axis, so it is an axis of its own.
"""
import copy
import json
import logging

import numpy as np
import pyomo.environ as pyo

from adopt_net0.wrappers import exploration_variables as ev

log = logging.getLogger(__name__)

DAC_ONSHORE = "DAC_Adsorption_onshore"
DAC_OFFSHORE = "DAC_Adsorption_offshore"
CO2_NETWORKS = "CO2_Pipeline*"


def _cost_parts(level, **selection):
    return (level("var_capex", **selection) + level("var_opex_fixed", **selection)
            + level("var_opex_variable", **selection))


def technology_cost(technologies):
    """Contribution of technologies to var_npv (CAPEX, fixed and variable O&M)"""
    return _cost_parts(ev.technology, technologies=technologies)


def network_cost(networks):
    """Contribution of networks to var_npv (CAPEX, fixed and variable O&M)"""
    return _cost_parts(ev.network, networks=networks)


K_ON = technology_cost(DAC_ONSHORE)
K_MARK = technology_cost(DAC_OFFSHORE)
K_DAC = technology_cost([DAC_ONSHORE, DAC_OFFSHORE])
K_PIPE = network_cost(CO2_NETWORKS)
S_ON = ev.technology("var_size", technologies=DAC_ONSHORE)
S_OFF = ev.technology("var_size", technologies=DAC_OFFSHORE)
Q_NEG = ev.model_level("var_emissions_neg")


def model_of(hub):
    return hub.model[hub.info_solving_algorithms["aggregation_model"]]


# ------------------------------------------------------------------ coefficients
def dac_cost_coefficients(hub):
    """
    a_on, a_off: contribution of 1 t/yr of DAC capacity to var_npv (EUR/yr per t/yr),
    annualised unit CAPEX * (1 + fixed O&M share), read from the constructed model.
    Raises if the CAPEX of a DAC block is not purely proportional to its size (other
    capex model, fixed CAPEX, variable O&M) or if the coefficient differs between nodes.
    """
    model = model_of(hub)
    coefficients = {}
    for tec in (DAC_ONSHORE, DAC_OFFSHORE):
        values = set()
        for period in model.set_periods:
            for node in model.set_nodes:
                b_node = model.periods[period].node_blocks[node]
                if tec not in b_node.tech_blocks_active:
                    continue
                b_tec = b_node.tech_blocks_active[tec]
                tec_data = hub.data.technology_data[period][node][tec]
                economics = tec_data.economics
                if (economics.capex_model if hasattr(economics, "capex_model")
                        else economics["capex_model"]) != 1:
                    raise ValueError(f"{tec} at {node}: CAPEX is not linear (capex_model != 1)")
                if not hasattr(b_tec, "para_unit_capex_annual") or hasattr(b_tec, "para_fix_capex_annual"):
                    raise ValueError(f"{tec} at {node}: CAPEX has a fixed part")
                if pyo.value(b_tec.para_opex_variable) != 0:
                    raise ValueError(f"{tec} at {node}: variable O&M is not 0, K is not a * S")
                a = pyo.value(b_tec.para_unit_capex_annual) * (1 + pyo.value(b_tec.para_opex_fixed))
                values.add(round(a, 6))
        if len(values) > 1:
            raise ValueError(f"{tec}: cost per unit of capacity differs between nodes: {values}")
        coefficients[tec] = values.pop() if values else 0.0
    return coefficients[DAC_ONSHORE], coefficients[DAC_OFFSHORE]


# ------------------------------------------------------------- cost breakdown
def cost_breakdown(hub):
    """
    Bottom-up contribution of every technology and network type and of the other cost
    terms to var_npv at the current solution (to check the cost groups)

    :return: dict name -> value (EUR/yr); technologies as 'tec:<name>', networks as
        'netw:<name>', other terms by their variable name
    """
    model = model_of(hub)
    parts = {}
    for period in model.set_periods:
        b_period = model.periods[period]
        tec_names = {tec for node in model.set_nodes
                     for tec in b_period.node_blocks[node].tech_blocks_active}
        for tec in sorted(tec_names):
            parts[f"tec:{tec}"] = parts.get(f"tec:{tec}", 0.0) + pyo.value(technology_cost(tec)(hub))
        if hasattr(b_period, "network_block"):
            for netw in b_period.network_block:
                parts[f"netw:{netw}"] = parts.get(f"netw:{netw}", 0.0) + pyo.value(network_cost(netw)(hub))
        for name in ("var_cost_imports", "var_cost_exports", "var_cost_violation",
                     "var_carbon_cost"):
            parts[name] = parts.get(name, 0.0) + pyo.value(b_period.component(name))
        parts["-var_carbon_revenue"] = parts.get("-var_carbon_revenue", 0.0) - pyo.value(
            b_period.var_carbon_revenue)
    return parts


def check_cost_groups(hub, rel_tol=1e-6):
    """
    Checks at the current solution that the bottom-up breakdown adds up to var_npv
    and that K_on = a_on * S_on, K_mark = a_off * S_off

    :return: dict with the values and the differences
    """
    a_on, a_off = dac_cost_coefficients(hub)
    parts = cost_breakdown(hub)
    npv = pyo.value(model_of(hub).var_npv)
    values = {name: pyo.value(term(hub)) for name, term in
              [("K_on", K_ON), ("K_mark", K_MARK), ("K_pipe", K_PIPE), ("S_on", S_ON), ("S_off", S_OFF)]}
    k_groups = values["K_on"] + values["K_mark"] + values["K_pipe"]
    rest = sum(v for name, v in parts.items() if name not in (
        f"tec:{DAC_ONSHORE}", f"tec:{DAC_OFFSHORE}") and not name.startswith("netw:CO2_Pipeline"))
    result = {
        "npv": npv,
        **values,
        "a_on": a_on,
        "a_off": a_off,
        "rest_bottom_up": rest,
        "npv_minus_K_minus_rest": npv - k_groups - rest,
        "K_on_minus_aS": values["K_on"] - a_on * values["S_on"],
        "K_mark_minus_aS": values["K_mark"] - a_off * values["S_off"],
        "breakdown": parts,
    }
    scale = max(abs(npv), 1.0)
    result["ok"] = all(abs(result[k]) <= rel_tol * scale for k in (
        "npv_minus_K_minus_rest", "K_on_minus_aS", "K_mark_minus_aS"))
    return result


# ------------------------------------------------------------------ cost cap
class RisingCostCap:
    """
    Cost cap that rises linearly with the negative emissions (spec section 11, R3):

        var_npv <= C_ref + (1 + epsilon) * L(Q),
        L(Q) = dC_min + (dC_max - dC_min) * (Q - Q_min) / (Q_max - Q_min)

    with dC = C*(Q) - C_ref at Q_min and Q_max (all var_npv, EUR/yr; Q in t/yr)
    """

    def __init__(self, c_ref, c_star_min, c_star_max, q_min, q_max, epsilon):
        self.c_ref = float(c_ref)
        self.c_star_min = float(c_star_min)
        self.c_star_max = float(c_star_max)
        self.q_min = float(q_min)
        self.q_max = float(q_max)
        self.epsilon = float(epsilon)

    @property
    def dc_min(self):
        return self.c_star_min - self.c_ref

    @property
    def dc_max(self):
        return self.c_star_max - self.c_ref

    @property
    def slope(self):
        return (self.dc_max - self.dc_min) / (self.q_max - self.q_min)

    def line(self, q):
        """L(Q), works on numbers, arrays and pyomo expressions"""
        return self.dc_min + self.slope * (q - self.q_min)

    def cap(self, q):
        """Cost cap at Q"""
        return self.c_ref + (1 + self.epsilon) * self.line(q)

    def window(self, q, c_star):
        """(cap - C*(Q)) / dC*(Q): relative window at a target (>= epsilon if C* convex)"""
        return (self.cap(q) - c_star) / (c_star - self.c_ref)

    def __call__(self, model):
        """Linear pyomo expression of the cap, for NearOptimalExplorer(cost_limit=...)"""
        return self.cap(model.var_emissions_neg)

    def to_dict(self):
        return {
            "type": "rising",
            "formula": "var_npv <= C_ref + (1 + epsilon) * (dC_min + (dC_max - dC_min) * (Q - Q_min) / (Q_max - Q_min))",
            "C_ref": self.c_ref,
            "C_star_min": self.c_star_min,
            "C_star_max": self.c_star_max,
            "dC_min": self.dc_min,
            "dC_max": self.dc_max,
            "Q_min": self.q_min,
            "Q_max": self.q_max,
            "epsilon": self.epsilon,
            "slope": self.slope,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(d["C_ref"], d["C_star_min"], d["C_star_max"], d["Q_min"], d["Q_max"], d["epsilon"])


class FlatCostCap:
    """
    Cost cap of an exploration at one capture target q (Q(d) >= q):

        var_npv <= C_ref + (1 + epsilon) * dC*(q),   dC*(q) = C*(q) - C_ref

    Same interface as RisingCostCap (cap(q) does not depend on q), so that the re-pricing
    works on both. The cost range of the region is epsilon * dC*(q), which sets the
    resolution of the cost axis.
    """

    def __init__(self, c_ref, c_star, q, epsilon):
        self.c_ref = float(c_ref)
        self.c_star = float(c_star)
        self.q = float(q)
        self.epsilon = float(epsilon)

    @property
    def dc(self):
        return self.c_star - self.c_ref

    # names of RisingCostCap, used by the re-pricing (delta, plots)
    c_star_min = c_star_max = property(lambda self: self.c_star)
    q_min = q_max = property(lambda self: self.q)

    def cap(self, q=None):
        """Cost cap (the same at every Q)"""
        return self.c_ref + (1 + self.epsilon) * self.dc

    def window(self, q, c_star):
        return (self.cap(q) - c_star) / (c_star - self.c_ref)

    def __call__(self, model):
        return self.cap()

    def to_dict(self):
        return {
            "type": "flat",
            "formula": "var_npv <= C_ref + (1 + epsilon) * (C*(q) - C_ref), Q >= q",
            "C_ref": self.c_ref,
            "C_star": self.c_star,
            "C_star_min": self.c_star,
            "C_star_max": self.c_star,
            "Q": self.q,
            "epsilon": self.epsilon,
            "cap": self.cap(),
        }

    @classmethod
    def from_dict(cls, d):
        return cls(d["C_ref"], d["C_star"], d["Q"], d["epsilon"])


def cost_cap_from_dict(d):
    """RisingCostCap or FlatCostCap from its to_dict"""
    return FlatCostCap.from_dict(d) if d.get("type") == "flat" else RisingCostCap.from_dict(d)


def choose_epsilon(c_ref, references, factor=1.5):
    """
    epsilon = factor * max over the targets of (C_on - C*) / dC* and (C_offmax - C*) / dC*
    (spec section 13, step 2)

    :param c_ref: cost without DAC
    :param references: list of dicts with C_star, C_on, C_offmax (var_npv) per target
        (C_on or C_offmax may be None if not needed)
    :return: epsilon, list of the ratios per target
    """
    ratios = []
    for ref in references:
        dc = ref["C_star"] - c_ref
        r = {"Q": ref.get("Q")}
        for name in ("C_on", "C_offmax"):
            if ref.get(name) is not None:
                r[name] = (ref[name] - ref["C_star"]) / dc
        ratios.append(r)
    worst = max(v for r in ratios for k, v in r.items() if k != "Q")
    return factor * worst, ratios


# ------------------------------------------------- cost changes in the input data
def scale_cost_data(data, xi=1.0, pi=1.0, kappa=1.0):
    """
    Multiplies cost parameters in the input data (DataHandle after read_data, before
    construct_model), in memory:

    - xi: offshore DAC CAPEX (and with it the fixed O&M share) and variable O&M
    - kappa: onshore and offshore DAC, as xi
    - pi: all gamma (CAPEX per arc) and the variable O&M of the CO2 pipelines

    :return: list of changed parameters (for the log)
    """
    changed = []
    for period, at_period in data.technology_data.items():
        for node, at_node in at_period.items():
            for tec, tec_data in at_node.items():
                factor = 1.0
                if tec == DAC_OFFSHORE:
                    factor = xi * kappa
                elif tec == DAC_ONSHORE:
                    factor = kappa
                if factor == 1.0:
                    continue
                economics = tec_data.economics
                for key in ("unit_capex", "fix_capex", "opex_variable"):
                    if key in economics and isinstance(economics[key], (int, float)):
                        economics[key] = economics[key] * factor
                changed.append(f"{period}/{node}/{tec} x {factor}")
    if pi != 1.0:
        for period, at_period in data.network_data.items():
            for netw, netw_data in at_period.items():
                if not netw.startswith("CO2_Pipeline"):
                    continue
                cost = netw_data.processed_coeff.time_independent["cost_per_arc"]
                for gamma in ("gamma1", "gamma2", "gamma3", "gamma4"):
                    cost[gamma] = cost[gamma] * pi
                netw_data.economics["opex_variable"] = netw_data.economics["opex_variable"] * pi
                changed.append(f"{period}/{netw} x {pi}")
    return changed


def save_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=lambda o: o.tolist() if isinstance(o, np.ndarray) else str(o)))
