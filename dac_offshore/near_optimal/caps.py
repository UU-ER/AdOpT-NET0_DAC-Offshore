"""
Cost caps of the near-optimal region (offshore_markup_from_near_optimal_space.md,
sections 11 and 13) and the choice of epsilon.

- RisingCostCap: one exploration over the capture targets Q_min..Q_max,
  var_npv <= C_ref + (1 + epsilon) * L(Q) with L linear through dC*(Q_min), dC*(Q_max)
- FlatCostCap: one exploration at one capture target q (Q >= q),
  var_npv <= C_ref + (1 + epsilon) * dC*(q)

Both are callables model -> linear pyomo expression, for
NearOptimalExplorer(cost_limit=...), and can be saved with to_dict.
"""

EPSILON_FACTOR = 1.5  # epsilon = factor x the relative gap of the extreme designs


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
        return cls(
            d["C_ref"],
            d["C_star_min"],
            d["C_star_max"],
            d["Q_min"],
            d["Q_max"],
            d["epsilon"],
        )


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
    return (
        FlatCostCap.from_dict(d)
        if d.get("type") == "flat"
        else RisingCostCap.from_dict(d)
    )


def choose_epsilon(c_ref, references, factor=EPSILON_FACTOR):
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


def epsilon_at_target(c_ref, reference, rule, factor=EPSILON_FACTOR):
    """
    epsilon at one target: 'on' = factor x (C_on - C*) / dC* (all-onshore design in the
    region, covers xi > 1); 'on_offmax' also covers d_offmax ((C_offmax - C*) / dC*,
    xi < 1)

    :param c_ref: cost without DAC
    :param dict reference: C_star, C_on, C_offmax at the target
    :param str rule: 'on' or 'on_offmax'
    :return: epsilon, the relative gaps
    """
    dc = reference["C_star"] - c_ref
    gaps = {"C_on": (reference["C_on"] - reference["C_star"]) / dc}
    if rule == "on_offmax" and reference.get("C_offmax") is not None:
        gaps["C_offmax"] = (reference["C_offmax"] - reference["C_star"]) / dc
    return factor * max(gaps.values()), gaps
