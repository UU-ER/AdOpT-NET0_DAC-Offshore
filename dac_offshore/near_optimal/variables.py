"""
Exploration variables of the near-optimal explorations of the DAC model (see
adopt_net0.wrappers.exploration_variables for how to define others).

- EXPLORATION_VARIABLES: exploration around the No_DAC baseline design (--cap fixed)
- EXPLORATION_VARIABLES_RISING: the 6 core axes of the re-pricing, over a range of
  capture targets (--cap rising, spec section 13)
- EXPLORATION_VARIABLES_TARGET: the same without negative emissions, at one capture
  target (--cap target)

Existing technologies and networks are included, their var_capex is 0.
"""

from adopt_net0.wrappers import exploration_variables as ev

from . import costs

# Annual curtailment: generic production (profile - production) and RES technologies
CURTAILMENT = (
    ev.node_level("para_production_profile", index="electricity")
    - ev.node_level("var_generic_production", index="electricity")
    + ev.res_curtailment()
)

EXPLORATION_VARIABLES = {
    "DAC onshore capacity": costs.S_ON,
    "DAC offshore capacity": costs.S_OFF,
    "Battery investment cost": ev.technology(
        "var_capex", technologies="Storage_Battery*"
    ),
    "Grid investment cost": ev.network("var_capex", networks="electricity*"),
    "Curtailment": CURTAILMENT,
    "NPV": ev.model_level("var_npv"),
    "Negative emissions": costs.Q_NEG,
}

EXPLORATION_VARIABLES_RISING = {
    "NPV": ev.model_level("var_npv"),
    "Negative emissions": costs.Q_NEG,
    "DAC onshore capacity": costs.S_ON,
    "DAC offshore capacity": costs.S_OFF,
    "CO2 pipeline cost": costs.K_PIPE,
    "Curtailment": CURTAILMENT,
}

EXPLORATION_VARIABLES_TARGET = {
    name: term
    for name, term in EXPLORATION_VARIABLES_RISING.items()
    if name != "Negative emissions"
}

# All variables by name (the worker processes get the names only)
EXPLORATION_TERMS = {**EXPLORATION_VARIABLES, **EXPLORATION_VARIABLES_RISING}

# Saved as the cost axis 'net_present_cost' in approximation.npz
COST_VARIABLE = "NPV"

# Re-pricing axes (dac_offshore.near_optimal.repricing) -> exploration variable
COST_AXES = {
    "cost": "NPV",
    "Q": "Negative emissions",
    "S_on": "DAC onshore capacity",
    "S_off": "DAC offshore capacity",
    "K_pipe": "CO2 pipeline cost",
    "Cu": "Curtailment",
}

UNITS = {
    # var_size of DAC is the nominal capture capacity (module of 1 t/yr at 20 C, 43 % RH)
    "DAC onshore capacity": "t/yr",
    "DAC offshore capacity": "t/yr",
    "Battery investment cost": "EUR/yr",
    "Grid investment cost": "EUR/yr",
    "CO2 pipeline cost": "EUR/yr",
    "Curtailment": "MWh/yr",
    # one investment period of one year, var_npv is an annual cost
    "NPV": "EUR/yr",
    "Negative emissions": "t/yr",
}


def cost_axes_of(exploration_variables):
    """
    Re-pricing axes that are exploration variables of an exploration
    """
    return {
        axis: name for axis, name in COST_AXES.items() if name in exploration_variables
    }


def units_of(exploration_variables):
    """
    Units of the exploration variables of an exploration
    """
    return {name: UNITS.get(name, "") for name in exploration_variables}
