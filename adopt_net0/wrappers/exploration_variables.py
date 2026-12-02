"""
Generic definition of exploration variables (or any other linear aggregate) of an
AdOpT model.

An exploration variable is a :class:`Term`: a function of the ModelHub that returns a
linear pyomo expression. Terms select a pyomo component (variable, parameter or
expression) by name on one level of the model and sum it over all selected blocks:

========================  =================================================
level                     blocks
========================  =================================================
:func:`model_level`       the model (e.g. var_npv, var_emissions_net)
:func:`period_level`      model.periods[period] (e.g. var_emissions_pos)
:func:`node_level`        ...node_blocks[node] (e.g. var_export_flow)
:func:`technology`        ...tech_blocks_active[tec] (e.g. var_size, var_capex)
:func:`network`           ...network_block[netw] (e.g. var_capex)
:func:`arc`               ...network_block[netw].arc_block[arc] (e.g. var_size)
:func:`res_curtailment`   curtailment of RES technologies (needs their data)
:func:`custom`            any function (model_hub, model) -> pyomo expression
========================  =================================================

Blocks are selected by name with ``periods``, ``nodes``, ``technologies``,
``networks`` and ``arcs``. Each accepts None (all), a name, a pattern with wildcards
(e.g. "Storage_Battery*"), a list of names/patterns or a callable name -> bool.
Existing technologies and networks are named <name>_existing.

Indexed components are summed over all indices:

- time-indexed components (first index is a time set of AdOpT) are summed over time
  and weighted with the number of occurrences of each hour with typical days, i.e.
  the sum is an annual total. Time steps can be selected with ``time_steps``.
- other indices (e.g. the carrier of var_export_flow[t, car]) can be selected with
  ``index``: a value, a list of values or a callable on the index without time.

Terms can be added, subtracted and multiplied with numbers, e.g. to aggregate
capacities of technologies with different units or to define a net export::

    from adopt_net0.wrappers import exploration_variables as ev

    {
        "DAC capacity": ev.technology("var_size", technologies="DAC_Adsorption_*"),
        "Battery cost": ev.technology("var_capex", technologies="Storage_Battery*"),
        "Net emissions": ev.model_level("var_emissions_net"),
        "Net electricity export": ev.node_level("var_export_flow", index="electricity")
        - ev.node_level("var_import_flow", index="electricity"),
        "Firm capacity": ev.technology("var_size", technologies="PowerPlant_*")
        + 0.5 * ev.technology("var_size", technologies="Storage_Battery*"),
    }
"""

import fnmatch
import logging
from numbers import Number

import pyomo.environ as pyo

from ..components.technologies.genericTechnologies.res import Res

log = logging.getLogger(__name__)

TIME_SETS = ("set_t_full", "set_t_clustered", "set_t")


class Term:
    """
    Linear aggregate of an AdOpT model, a function of the ModelHub that returns a
    pyomo expression. Terms can be added, subtracted and multiplied with numbers.

    :param function: function (model_hub, model) -> pyomo expression
    :param str description: shown in logs
    """

    def __init__(self, function, description: str = "custom"):
        self.function = function
        self.description = description

    def __call__(self, model_hub):
        model = model_hub.model[model_hub.info_solving_algorithms["aggregation_model"]]
        return self.function(model_hub, model)

    def __add__(self, other):
        other = _as_term(other)
        return Term(
            lambda hub, model: self.function(hub, model) + other.function(hub, model),
            f"{self.description} + {other.description}",
        )

    __radd__ = __add__

    def __sub__(self, other):
        return self + (-1) * _as_term(other)

    def __rsub__(self, other):
        return _as_term(other) - self

    def __mul__(self, factor):
        if not isinstance(factor, Number):
            raise TypeError("Terms can only be multiplied with numbers (linear)")
        return Term(
            lambda hub, model: factor * self.function(hub, model),
            f"{factor} * ({self.description})",
        )

    __rmul__ = __mul__

    def __neg__(self):
        return (-1) * self

    def __repr__(self):
        return f"Term({self.description})"


def _as_term(value):
    if isinstance(value, Term):
        return value
    if isinstance(value, Number):
        return Term(lambda hub, model: value, str(value))
    raise TypeError(f"Cannot combine a Term with {type(value)}")


def custom(function, description: str = "custom"):
    """
    Term from any function (model_hub, model) -> pyomo expression, for everything the
    level functions do not cover

    :param function: function (model_hub, model) -> linear pyomo expression
    :param str description: shown in logs
    """
    return Term(function, description)


# --------------------------------------------------------------------- selection
def _matcher(select):
    """name -> bool for None, a name or pattern, a list of them or a callable"""
    if select is None:
        return lambda name: True
    if callable(select):
        return select
    patterns = [select] if isinstance(select, (str, tuple)) else list(select)
    return lambda name: any(
        name == p or (isinstance(p, str) and fnmatch.fnmatchcase(str(name), p))
        for p in patterns
    )


def _index_matcher(select):
    """index -> bool for None, a value, a list of values or a callable"""
    if select is None:
        return lambda idx: True
    if callable(select):
        return select
    values = select if isinstance(select, (list, tuple, set)) else [select]
    return lambda idx: idx in values or (isinstance(idx, tuple) and any(i in values for i in idx))


def _periods(model, periods):
    match = _matcher(periods)
    return [(period, model.periods[period]) for period in model.set_periods if match(period)]


def _nodes(model, periods, nodes):
    match = _matcher(nodes)
    return [
        (period, b_period.node_blocks[node])
        for period, b_period in _periods(model, periods)
        for node in model.set_nodes
        if match(node)
    ]


def _technologies(model, periods, nodes, technologies):
    match = _matcher(technologies)
    return [
        (period, b_node.tech_blocks_active[tec])
        for period, b_node in _nodes(model, periods, nodes)
        for tec in b_node.tech_blocks_active
        if match(tec)
    ]


def _networks(model, periods, networks):
    match = _matcher(networks)
    return [
        (period, b_period.network_block[netw])
        for period, b_period in _periods(model, periods)
        if hasattr(b_period, "network_block")
        for netw in b_period.network_block
        if match(netw)
    ]


def _arcs(model, periods, networks, arcs):
    # arcs are matched as tuple (from, to) and, for names and patterns, as "from-to"
    match = _matcher(arcs)
    match_name = (lambda arc: False) if callable(arcs) else (
        lambda arc: match(f"{arc[0]}-{arc[1]}")
    )
    return [
        (period, b_netw.arc_block[arc])
        for period, b_netw in _networks(model, periods, networks)
        for arc in b_netw.set_arcs
        if match(arc) or match_name(arc)
    ]


# ------------------------------------------------------------------ aggregation
def _time_weights(model_hub, period, component):
    """
    Position of the time index of a component and the weight of each time step
    (number of occurrences of a clustered hour with typical days, else 1)

    :return: None if the component is not time-indexed, else weight function t -> w
    """
    if not component.is_indexed():
        return None
    first_set = list(component.index_set().subsets())[0]
    if first_set.local_name not in TIME_SETS:
        return None
    config = model_hub.data.model_config
    if (
        config["optimization"]["typicaldays"]["N"]["value"] != 0
        and first_set.local_name == "set_t_clustered"
    ):
        factors = model_hub.data.k_means_specs[period]["factors"]
        return lambda t: factors[t - 1]
    return lambda t: 1


def _aggregate(model_hub, blocks, component_name, index, time_steps):
    """Weighted sum of a component over blocks and indices"""
    index_match = _index_matcher(index)
    if time_steps is None:
        time_match = lambda t: True
    elif callable(time_steps):
        time_match = time_steps
    else:
        time_steps = set(time_steps)
        time_match = lambda t: t in time_steps
    terms = []
    n_blocks = 0
    for period, block in blocks:
        component = block.component(component_name)
        if component is None:
            continue
        n_blocks += 1
        if not component.is_indexed():
            terms.append(component)
            continue
        weight = _time_weights(model_hub, period, component)
        for idx, data in component.items():
            if weight is None:
                if index_match(idx):
                    terms.append(data)
                continue
            t, rest = (idx[0], idx[1:]) if isinstance(idx, tuple) else (idx, ())
            rest = rest[0] if len(rest) == 1 else rest
            if not time_match(t) or (rest != () and not index_match(rest)):
                continue
            w = weight(t)
            terms.append(data if w == 1 else w * data)
    if n_blocks == 0:
        log.warning(f"{component_name} is in none of the selected blocks, it is 0")
    return pyo.quicksum(terms) if terms else 0


def _level_term(level, blocks_function, component, index, time_steps, selection):
    description = f"{level}.{component}" + "".join(
        f", {name}={value}" for name, value in selection.items() if value is not None
    )
    return Term(
        lambda hub, model: _aggregate(
            hub, blocks_function(model), component, index, time_steps
        ),
        description,
    )


def model_level(component: str, index=None, time_steps=None):
    """
    Component of the model, e.g. var_npv, var_emissions_net, var_emissions_neg

    :param str component: name of the variable, parameter or expression
    :param index: selection of non-time indices
    :param time_steps: selection of time steps
    """
    return _level_term(
        "model", lambda model: [(None, model)], component, index, time_steps, {}
    )


def period_level(component: str, periods=None, index=None, time_steps=None):
    """
    Component of investment periods, e.g. var_emissions_pos, var_cost_imports

    :param str component: name of the variable, parameter or expression
    :param periods: selection of investment periods
    :param index: selection of non-time indices
    :param time_steps: selection of time steps
    """
    return _level_term(
        "period",
        lambda model: _periods(model, periods),
        component, index, time_steps,
        {"periods": periods},
    )


def node_level(component: str, nodes=None, periods=None, index=None, time_steps=None):
    """
    Component of nodes, e.g. var_import_flow, var_export_flow (index: carrier),
    var_car_emissions_pos

    :param str component: name of the variable, parameter or expression
    :param nodes: selection of nodes
    :param periods: selection of investment periods
    :param index: selection of non-time indices (e.g. carrier)
    :param time_steps: selection of time steps
    """
    return _level_term(
        "node",
        lambda model: _nodes(model, periods, nodes),
        component, index, time_steps,
        {"nodes": nodes, "periods": periods},
    )


def technology(
    component: str, technologies=None, nodes=None, periods=None, index=None, time_steps=None
):
    """
    Component of technologies, e.g. var_size, var_capex, var_input / var_output
    (index: carrier), var_tec_emissions_pos

    :param str component: name of the variable, parameter or expression
    :param technologies: selection of technologies (existing ones: <name>_existing)
    :param nodes: selection of nodes
    :param periods: selection of investment periods
    :param index: selection of non-time indices (e.g. carrier)
    :param time_steps: selection of time steps
    """
    return _level_term(
        "technology",
        lambda model: _technologies(model, periods, nodes, technologies),
        component, index, time_steps,
        {"technologies": technologies, "nodes": nodes, "periods": periods},
    )


def network(component: str, networks=None, periods=None, index=None, time_steps=None):
    """
    Component of networks, e.g. var_capex, var_inflow / var_outflow

    :param str component: name of the variable, parameter or expression
    :param networks: selection of networks (existing ones: <name>_existing)
    :param periods: selection of investment periods
    :param index: selection of non-time indices
    :param time_steps: selection of time steps
    """
    return _level_term(
        "network",
        lambda model: _networks(model, periods, networks),
        component, index, time_steps,
        {"networks": networks, "periods": periods},
    )


def res_curtailment(technologies=None, nodes=None, periods=None, time_steps=None):
    """
    Curtailment of technologies of type RES and its subtypes (e.g. RES_CAP), summed
    over time (annual total, weighted
    with typical days) and output carriers:
    capfactor[t] * rated_capacity * var_size - output[t, car]

    :param technologies: selection of technologies, only RES technologies (and
        subclasses) are used
    :param nodes: selection of nodes
    :param periods: selection of investment periods
    :param time_steps: selection of time steps
    """
    if time_steps is None:
        time_match = lambda t: True
    elif callable(time_steps):
        time_match = time_steps
    else:
        time_steps = set(time_steps)
        time_match = lambda t: t in time_steps

    def function(hub, model):
        terms = []
        for period, b_tec in _technologies(model, periods, nodes, technologies):
            node = b_tec.parent_block().index()
            tec_data = hub.data.technology_data[period][node][b_tec.index()]
            if not isinstance(tec_data, Res):
                continue
            capfactor = tec_data.processed_coeff.time_dependent_used["capfactor"]
            rated_capacity = tec_data.processed_coeff.time_independent["rated_capacity"]
            # output on the time steps of the performance (var_output_aux if the
            # technology has a lower resolution than the balances)
            output = b_tec.component("var_output_aux")
            if output is None:
                output = b_tec.var_output
            weight = _time_weights(hub, period, output)
            for (t, car), var in output.items():
                if time_match(t):
                    terms.append(
                        weight(t) * (capfactor[t - 1] * rated_capacity * b_tec.var_size - var)
                    )
        return pyo.quicksum(terms) if terms else 0

    selection = {"technologies": technologies, "nodes": nodes, "periods": periods}
    description = "res_curtailment" + "".join(
        f", {name}={value}" for name, value in selection.items() if value is not None
    )
    return Term(function, description)


def arc(component: str, networks=None, arcs=None, periods=None, index=None, time_steps=None):
    """
    Component of network arcs, e.g. var_size, var_capex, var_flow

    :param str component: name of the variable, parameter or expression
    :param networks: selection of networks (existing ones: <name>_existing)
    :param arcs: selection of arcs, as tuple (from, to), name or pattern "from-to",
        or callable (from, to) -> bool
    :param periods: selection of investment periods
    :param index: selection of non-time indices
    :param time_steps: selection of time steps
    """
    return _level_term(
        "arc",
        lambda model: _arcs(model, periods, networks, arcs),
        component, index, time_steps,
        {"networks": networks, "arcs": arcs, "periods": periods},
    )
