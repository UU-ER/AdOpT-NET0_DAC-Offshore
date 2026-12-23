"""
Rule 1 checks (spec section 6): is the extreme design of a direction of cost change in
the near-optimal region? For each direction, the extreme of the feasible set (cost cap
off) is compared with the extreme of the region (cost cap on). The region extremes and
the cheapest design at each extreme (e.g. d_on, d_offmax) are near-optimal points and are
recorded as inner points: they make re-pricing exact in that direction.
"""

import logging

import pyomo.environ as pyo

from adopt_net0.wrappers import exploration_variables as ev

from . import costs

log = logging.getLogger(__name__)

# (name, expression, sense); C_min is the cheapest design at the target. The cost
# decreases pi < 1 and kappa < 1 are not checked: their extreme design (all pipelines or all
# DAC at the size limit, idle) is never in a near-optimal region, rule 3 decides instead
RULE1_DIRECTIONS = [
    ("C_min", ev.model_level("var_npv"), pyo.minimize),
    ("S_off_min", costs.S_OFF, pyo.minimize),  # xi > 1
    ("S_off_max", costs.S_OFF, pyo.maximize),  # xi < 1
    ("K_pipe_min", costs.K_PIPE, pyo.minimize),  # pi > 1
]


def rule1_checks(explorer, hub, targets, directions=RULE1_DIRECTIONS, fix_target=True):
    """
    Feasible extremes (cost cap off) and region extremes (cost cap on) at each target

    With a rising cap the target is fixed (var_emissions_neg == q): a design with
    Q(d) > q may be in the region only because the cap is higher there, and does not
    bound the cost of the winner at q (rule 1 needs C(d_ext) <= cap(q)). With a flat cap
    (one target, Q >= q in the model) every design of the region is a candidate at q,
    so the target is not fixed (fix_target=False).

    :param explorer: NearOptimalExplorer with the cost cap
    :param hub: ModelHub of the explorer
    :param targets: capture targets (t/yr)
    :param directions: list of (name, term, sense)
    :param bool fix_target: fix var_emissions_neg == q
    :return: list of dicts (Q, direction, sense, feasible, region, cheapest design at
        the region extreme, exploration variables of the solutions)
    """
    model = explorer.model
    checks = []
    for q in targets:
        if fix_target:
            explorer.add_constraint("const_rule1_target", model.var_emissions_neg == q)
        for name, term, sense in directions:
            checks.append(
                _check_direction(explorer, hub, q, name, term, sense, fix_target)
            )
    explorer.remove_constraint("const_rule1_target")
    return checks


def _check_direction(explorer, hub, q, name, term, sense, fix_target):
    """
    Rule 1 check of one direction at one target
    """
    expr = term(hub)
    explorer.set_cost_cap(False)
    feasible, y_feasible = explorer.optimize(
        expr, sense, kind=f"feasible {name} at Q={q}", record=False
    )
    explorer.set_cost_cap(True)
    region, y_region = explorer.optimize(expr, sense, kind=f"region {name} at Q={q}")
    check = {
        "Q": q,
        "slice": "Q == q" if fix_target else "Q >= q",
        "direction": name,
        "sense": "min" if sense == pyo.minimize else "max",
        "feasible": feasible,
        "region": region,
        "y_feasible": y_feasible.tolist(),
        "y_region": y_region.tolist(),
    }

    if name != "C_min":
        # cheapest design at the region extreme (lexicographic solve)
        slack = 1e-7 * max(abs(region), 1.0)
        if sense == pyo.maximize:
            at_extreme = expr >= region - slack
        else:
            at_extreme = expr <= region + slack
        explorer.add_constraint("const_rule1_extreme", at_extreme)
        cost, y_cheapest = explorer.optimize(
            explorer.model.var_npv,
            pyo.minimize,
            kind=f"region cheapest at {name}, Q={q}",
        )
        explorer.remove_constraint("const_rule1_extreme")
        check.update(region_cheapest_cost=cost, y_region_cheapest=y_cheapest.tolist())

    message = f"Rule 1 at Q = {q}: {name} feasible {feasible}, region {region}"
    print(message)
    log.info(message)
    return check
