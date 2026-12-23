"""
Tests of the cost limit of NearOptimalExplorer and of the re-pricing of saved
explorations (dac_offshore.near_optimal_repricing), on hand-made models and polytopes
"""
from types import SimpleNamespace

import numpy as np
import pyomo.environ as pyo
import pytest

from dac_offshore.near_optimal_costs import FlatCostCap, RisingCostCap, choose_epsilon, cost_cap_from_dict
from dac_offshore.near_optimal_repricing import Exploration, break_even, reprice, xi_first_sat

NAMES = ["NPV", "Negative emissions", "DAC onshore capacity", "DAC offshore capacity",
         "CO2 pipeline cost", "Curtailment"]
AXES = {"cost": "NPV", "Q": "Negative emissions", "S_on": "DAC onshore capacity",
        "S_off": "DAC offshore capacity", "K_pipe": "CO2 pipeline cost", "Cu": "Curtailment"}

SOLVEROPTIONS = {name: {"value": value} for name, value in {
    "solver": "gurobi", "timelim": 1, "mipgap": 1e-4, "mipfocus": 0, "threads": 1,
    "nodefilestart": 0.5, "method": -1, "heuristics": 0.05, "presolve": -1, "branchdir": 0,
    "lpwarmstart": 0, "intfeastol": 1e-5, "feastol": 1e-6, "cuts": -1, "numericfocus": 0,
    "crossover": -1, "nodemethod": -1}.items()}


def _gurobi_available():
    try:
        return pyo.SolverFactory("gurobi_persistent", solver_io="python").available(exception_flag=False)
    except Exception:
        return False


def toy_hub():
    """
    LP with var_npv = 3 + x + 2 y (x: onshore, y: offshore capacity), negative emissions
    q = x + y in [1, 2], x, y in [0, 3], solved at the optimum (x = 1, y = 0, npv = 4)
    """
    m = pyo.ConcreteModel()
    m.x = pyo.Var(bounds=(0, 3))
    m.y = pyo.Var(bounds=(0, 3))
    m.var_npv = pyo.Var()
    m.var_emissions_neg = pyo.Var()
    m.c_npv = pyo.Constraint(expr=m.var_npv == 3 + m.x + 2 * m.y)
    m.c_q = pyo.Constraint(expr=m.var_emissions_neg == m.x + m.y)
    m.c_qmin = pyo.Constraint(expr=m.var_emissions_neg >= 1)
    m.c_qmax = pyo.Constraint(expr=m.var_emissions_neg <= 2)
    m.obj = pyo.Objective(expr=m.var_npv)
    pyo.SolverFactory("gurobi").solve(m)
    return SimpleNamespace(model={"full": m}, info_solving_algorithms={"aggregation_model": "full"},
                           data=SimpleNamespace(model_config={"solveroptions": SOLVEROPTIONS}))


@pytest.mark.skipif(not _gurobi_available(), reason="gurobi not available")
def test_cost_limit_builds_rising_cap():
    from adopt_net0.wrappers import NearOptimalExplorer
    from adopt_net0.wrappers import exploration_variables as ev

    hub = toy_hub()
    m = hub.model["full"]
    # C_ref = 3, C*(1) = 4, C*(2) = 5: cap = 3 + 1.5 * q
    cap = RisingCostCap(3, 4, 5, 1, 2, epsilon=0.5)
    explorer = NearOptimalExplorer(
        hub, {"y": ev.custom(lambda h, model: model.y, "y"),
              "NPV": ev.model_level("var_npv")},
        epsilon=0.5, cost_limit=cap, info={"cap": cap.to_dict()})
    # the constraint is var_npv - (3 + 1.5 q) <= 0: check it at two points
    for x, y in [(1, 0), (0.5, 0.25)]:
        m.x.set_value(x)
        m.y.set_value(y)
        m.var_emissions_neg.set_value(x + y)
        m.var_npv.set_value(3 + x + 2 * y)
        assert pyo.value(m.var_npv - explorer.cost_limit) == pytest.approx(3 + x + 2 * y - 3 - 1.5 * (x + y))

    # max y in the region: 3 + x + 2y <= 3 + 1.5 (x + y), x + y >= 1, x + y <= 2
    # -> 0.5 y <= 0.5 x -> y <= x, with x + y <= 2: y = 1
    value, y = explorer.optimize(m.y, pyo.maximize, kind="test")
    assert value == pytest.approx(1, abs=1e-6)
    n_records = len(explorer.records)
    # without the cap: y = 2 (x + y <= 2); not recorded
    explorer.set_cost_cap(False)
    value, _ = explorer.optimize(m.y, pyo.maximize, kind="test", record=False)
    assert value == pytest.approx(2, abs=1e-6)
    assert len(explorer.records) == n_records
    with pytest.raises(ValueError):
        explorer.optimize(m.y, pyo.maximize, kind="test", record=True)
    explorer.set_cost_cap(True)
    # extra constraint through the persistent solver
    explorer.add_constraint("const_test", m.var_emissions_neg >= 1.8)
    value, _ = explorer.optimize(m.y, pyo.maximize, kind="test")
    assert value == pytest.approx(1, abs=1e-6)
    value, _ = explorer.optimize(m.y, pyo.minimize, kind="test")
    assert value == pytest.approx(0, abs=1e-6)
    explorer.remove_constraint("const_test")
    assert explorer.block.component("const_test") is None


def test_default_cost_limit_unchanged():
    if not _gurobi_available():
        pytest.skip("gurobi not available")
    from adopt_net0.wrappers import NearOptimalExplorer
    from adopt_net0.wrappers import exploration_variables as ev

    hub = toy_hub()
    explorer = NearOptimalExplorer(hub, {"NPV": ev.model_level("var_npv")}, epsilon=0.1)
    assert explorer.cost_limit == pytest.approx(4 * 1.1)


def test_rising_cap_window_and_epsilon():
    cap = RisingCostCap(c_ref=100, c_star_min=110, c_star_max=150, q_min=1, q_max=3, epsilon=0.2)
    assert cap.line(1) == pytest.approx(10)
    assert cap.line(3) == pytest.approx(50)
    assert cap.cap(2) == pytest.approx(100 + 1.2 * 30)
    # window is epsilon at the ends and larger in the middle for convex C*
    assert cap.window(1, 110) == pytest.approx(0.2)
    assert cap.window(3, 150) == pytest.approx(0.2)
    assert cap.window(2, 125) > 0.2
    epsilon, ratios = choose_epsilon(100, [{"Q": 1, "C_star": 110, "C_on": 111, "C_offmax": 112},
                                           {"Q": 3, "C_star": 150, "C_on": 160, "C_offmax": None}])
    # (112 - 110) / 10 = 0.2 and (160 - 150) / 50 = 0.2
    assert epsilon == pytest.approx(1.5 * 0.2)


def abc_exploration(tolerance=0.0):
    """
    Designs A, B, C of the spec (section 4) at one target Q = 1, a_off = 1 so that
    K_mark = S_off: A (all onshore) 4.00 / 0, B 3.85 / 0.5, C 3.80 / 1.0
    """
    Y = np.array([
        # cost, Q, S_on, S_off, K_pipe, Cu
        [4.00, 1.0, 1.0, 0.0, 0.0, 0.0],
        [3.85, 1.0, 0.5, 0.5, 0.0, 0.0],
        [3.80, 1.0, 0.0, 1.0, 0.0, 0.0],
    ])
    lo, hi = Y.min(axis=0), Y.max(axis=0)
    scale = np.where(hi - lo > 0, hi - lo, 1.0)
    X = (Y - lo) / scale
    # outer approximation = the triangle (exact), in scaled coordinates:
    # z_cost = (c - 3.8) / 0.2, z_off = S_off; edges A-B: c >= 4 - 0.3 x, B-C: c >= 3.9 - 0.1 x,
    # A-C: c <= 4 - 0.2 x; S_on = 1 - S_off; other axes fixed (z = 0)
    n = 6
    rows, rhs = [], []

    def add(coef, value):  # coef @ y <= value, in z: (coef * scale) @ z <= value - coef @ lo
        coef = np.asarray(coef, dtype=float)
        rows.append(coef * scale)
        rhs.append(value - coef @ lo)

    add([-1, 0, 0, -0.3, 0, 0], -4.0)
    add([-1, 0, 0, -0.1, 0, 0], -3.9)
    add([1, 0, 0, 0.2, 0, 0], 4.0)
    add([0, 0, 1, 1, 0, 0], 1.0)
    add([0, 0, -1, -1, 0, 0], -1.0)
    for i in (1, 4, 5):
        e = np.zeros(n)
        e[i] = 1
        add(e, lo[i])
        add(-e, -lo[i])
    info = {"names": NAMES, "lo": lo.tolist(), "hi": hi.tolist(), "cost_axes": AXES,
            "a_on": 1.0, "a_off": 1.0,
            "cap": RisingCostCap(3.0, 3.8, 3.8 + 1e-9, 0.5, 1.5, 0.3).to_dict()}
    exploration = Exploration(names=NAMES, X=X, A=np.array(rows), b=np.array(rhs), offset=lo,
                              scale=scale, info=info, tolerance=tolerance)
    exploration.index = {axis: NAMES.index(name) for axis, name in AXES.items()}
    return exploration


@pytest.mark.parametrize("xi, cost, s_off", [(0.8, 3.60, 1.0), (1.0, 3.80, 1.0), (1.2, 3.95, 0.5),
                                             (1.5, 4.00, 0.0)])
def test_reprice_abc(xi, cost, s_off):
    exploration = abc_exploration()
    r = reprice(exploration, q=1.0, xi=xi)
    assert r["UB"] == pytest.approx(cost, abs=1e-7)
    assert r["LB"] == pytest.approx(cost, abs=1e-7)
    assert r["inner"]["S_off"] == pytest.approx(s_off, abs=1e-7)


def test_break_even_abc():
    exploration = abc_exploration()
    # spec 7a: design B against all onshore: 1 + 0.15 / 0.5 = 1.3
    assert break_even(exploration, 1.0, 0.0, 0.5) == pytest.approx(1.3)
    edge = xi_first_sat(exploration, 1.0)
    # first offshore unit: slope of the edge at 0 is -0.3 -> xi_first = 1.3,
    # last unit: slope -0.1 -> xi_sat = 1.1 (C optimal below 1.1, as in the spec)
    assert edge["xi_first"] == pytest.approx(1.3, rel=1e-6)
    assert edge["xi_sat"] == pytest.approx(1.1, rel=1e-6)


def test_unscale_round_trip():
    exploration = abc_exploration()
    y = np.array([3.9, 1.0, 0.3, 0.7, 0.0, 0.0])
    assert np.allclose(exploration.unscale(exploration.scale_y(y)), y)
    assert np.allclose(exploration.Y[1], [3.85, 1.0, 0.5, 0.5, 0.0, 0.0])


def test_flat_cap_round_trip():
    cap = FlatCostCap(c_ref=100, c_star=110, q=2, epsilon=0.2)
    assert cap.cap() == pytest.approx(112) and cap.cap(5) == pytest.approx(112)
    assert cap.window(2, 110) == pytest.approx(0.2)
    again = cost_cap_from_dict(cap.to_dict())
    assert isinstance(again, FlatCostCap) and again.cap() == pytest.approx(112)
    assert isinstance(cost_cap_from_dict(RisingCostCap(3, 4, 5, 1, 2, 0.5).to_dict()), RisingCostCap)


def test_reprice_without_q_axis():
    """One-target exploration (flat cap, no Q axis): same re-pricing as with the Q axis"""
    full = abc_exploration()
    keep = [i for i, name in enumerate(NAMES) if name != "Negative emissions"]
    names = [NAMES[i] for i in keep]
    axes = {axis: name for axis, name in AXES.items() if name in names}
    info = dict(full.info, names=names, lo=list(np.asarray(full.info["lo"])[keep]),
                hi=list(np.asarray(full.info["hi"])[keep]), cost_axes=axes,
                cap=FlatCostCap(3.0, 3.8, 1.0, 0.3).to_dict())
    exploration = Exploration(names=names, X=full.X[:, keep], A=full.A[:, keep], b=full.b, offset=full.offset[keep],
                              scale=full.scale[keep], info=info, tolerance=full.tolerance)
    exploration.index = {axis: names.index(name) for axis, name in axes.items()}
    assert not exploration.has_q_axis
    for xi in (0.8, 1.2, 1.5):
        r, r_full = reprice(exploration, q=1.0, xi=xi), reprice(full, q=1.0, xi=xi)
        assert r["UB"] == pytest.approx(r_full["UB"], abs=1e-7)
        assert r["LB"] == pytest.approx(r_full["LB"], abs=1e-7)
        assert r["cap_slack_inner"] == pytest.approx(3.0 + 1.3 * 0.8 - r["inner"]["cost"], abs=1e-7)


def test_question_direction_is_repriced_optimum():
    """The support direction of a question has its maximiser at the re-priced optimum"""
    from main_dac_offshore_explore_near_optimal import question_direction

    exploration = abc_exploration()
    explorer = SimpleNamespace(names=NAMES, n_explore=len(NAMES), width=exploration.scale)
    for xi in (0.8, 1.2, 1.5):
        d = question_direction(explorer, a_on=1.0, a_off=1.0, xi=xi)
        best = int(np.argmax(exploration.X @ d))
        r = reprice(exploration, q=1.0, xi=xi)
        assert exploration.weights(xi=xi) @ exploration.Y[best] == pytest.approx(r["UB"], abs=1e-7)


@pytest.mark.skipif(not _gurobi_available(), reason="gurobi not available")
def test_nearest_point_cut_is_valid():
    """The (validated) cut of find_nearest_point keeps all vertices of the region"""
    from adopt_net0.wrappers import NearOptimalExplorer
    from adopt_net0.wrappers import exploration_variables as ev

    hub = toy_hub()
    cap = RisingCostCap(3, 4, 5, 1, 2, epsilon=0.5)
    explorer = NearOptimalExplorer(
        hub, {"x": ev.custom(lambda h, model: model.x, "x"), "y": ev.custom(lambda h, model: model.y, "y")},
        epsilon=0.5, cost_limit=cap, validate_cuts=True)
    explorer.set_bounds([0, 0], [2, 1])
    # region in (x, y): y <= x, 1 <= x + y <= 2, y >= 0: vertices (1, 0), (2, 0), (1, 1), (0.5, 0.5)
    vertices = explorer.scale(np.array([[1, 0], [2, 0], [1, 1], [0.5, 0.5]]))
    for trial in ([0.0, 1.0], [1.0, 1.0], [0.0, 0.0]):
        z, dist, mu, b, _ = explorer.find_nearest_point(np.array(trial))
        assert dist > 0
        assert np.all(vertices @ mu <= b + 1e-7)
        assert mu @ np.array(trial) > b - 1e-9  # the trial point is cut off (or on the cut)
    assert len(explorer.diagnostics["cut_corrections"]) == 3


def test_floor_support_values():
    """A support value below a known inner point is raised to it (and recorded)"""
    from adopt_net0.wrappers import NearOptimalExplorer

    fake = SimpleNamespace(approximation=SimpleNamespace(X=np.array([[1.0, 0.0], [0.0, 1.0]])),
                           diagnostics={"support_corrections": []})
    directions = np.array([[1.0, 0.0], [0.0, 1.0]])
    points = np.array([[0.999999, 0.0], [0.0, 2.0]])
    values = np.array([0.999999, 2.0])
    out = NearOptimalExplorer.floor_support_values(fake, directions, points, values)
    assert out == pytest.approx([1.0, 2.0])
    assert fake.diagnostics["support_corrections"] == [pytest.approx(1e-6)]
