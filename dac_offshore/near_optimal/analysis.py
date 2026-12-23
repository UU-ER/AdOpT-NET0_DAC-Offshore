"""
Evaluation of re-priced explorations against ground-truth runs (used by the analysis
scripts main_dac_offshore_repricing_analysis*.py): loading the ground truth, comparing a
re-priced question with its direct run (bounds, flags and the pass criterion of the task),
and the checks E2, E4 and E11.
"""

import json

import numpy as np
import pandas as pd

from . import repricing as rp


def load_truth(run_root, name="truth_main"):
    path = run_root / f"{name}.json"
    if not path.exists():
        return pd.DataFrame()
    df = pd.DataFrame(json.loads(path.read_text()))
    for col, default in (("xi", 1.0), ("pi", 1.0), ("kappa", 1.0)):
        df[col] = df[col].fillna(default) if col in df else default
    if "fix" not in df:
        df["fix"] = None
    return df


def truth_row(truth, q, xi=1.0, pi=1.0, kappa=1.0):
    if truth.empty:
        return None
    sel = truth[
        (np.isclose(truth["q"], q))
        & np.isclose(truth["xi"], xi)
        & np.isclose(truth["pi"], pi)
        & np.isclose(truth["kappa"], kappa)
        & truth["fix"].isna()
        & (truth["termination"] == "optimal")
    ]
    return None if sel.empty else sel.iloc[-1]


def compare(exploration, q, truth, xi=1.0, pi=1.0, kappa=1.0, experiment=""):
    """Re-priced bounds and flags against the ground truth, with the pass criterion"""
    r = rp.reprice(exploration, q, xi=xi, pi=pi, kappa=kappa)
    row = {
        "experiment": experiment,
        "q": q,
        "xi": xi,
        "pi": pi,
        "kappa": kappa,
        "LB": r["LB"],
        "UB": r["UB"],
        "delta": r["delta"],
        "delta_cost": r["delta_cost"],
        "S_off_inner": r["inner"]["S_off"],
        "S_on_inner": r["inner"]["S_on"],
        "Cu_inner": r["inner"]["Cu"],
        "K_pipe_inner": r["inner"]["K_pipe"],
        "cap_slack_inner": r["cap_slack_inner"],
        "cap_binding": r["cap_binding"],
        "rule1": r["rule1"].get("holds"),
        "rule1_direction": r["rule1_direction"],
        "exact_flag": r["exact_flag"],
    }
    w = exploration.weights(xi, pi, kappa)
    # S_off of all designs in the outer approximation with re-priced cost <= UB: contains
    # the true optimum if it lies in the region
    e = np.zeros(len(exploration.names))
    e[exploration.index["S_off"]] = 1
    bound = [(w, r["UB"] + r["delta"] * 1e-3)]
    lo, _ = exploration.minimize_outer(e, q=q, ub=bound)
    hi, _ = exploration.minimize_outer(-e, q=q, ub=bound)
    row["S_off_range_outer"] = (lo, -hi if hi is not None else None)
    if lo is None or hi is None:  # LP failed numerically: no range check
        lo, hi = -np.inf, -np.inf
    lo_i, hi_i = rp.near_optimal_range(
        exploration, q, "S_off", xi=xi, pi=pi, kappa=kappa, margin=r["delta_cost"]
    )
    row["S_off_range_inner"] = (lo_i, hi_i)
    t = truth_row(truth, q, xi, pi, kappa)
    if t is None:
        row["truth"] = None
        return row
    row.update(
        truth=t["npv"],
        truth_S_off=t["S_off"],
        truth_S_on=t["S_on"],
        truth_Cu=t["Cu"],
        truth_K_pipe=t["K_pipe"],
    )
    d = r["delta"]
    in_bounds = r["LB"] - d <= t["npv"] <= r["UB"] + d
    s_tol = exploration.tolerance * exploration.range("S_off") + 1e-3
    s_in = lo is not None and lo - s_tol <= t["S_off"] <= -hi + s_tol
    row["truth_in_bounds"] = bool(in_bounds)
    row["truth_S_off_in_range"] = bool(s_in)
    row["UB_minus_truth"] = r["UB"] - t["npv"]
    row["truth_minus_LB"] = t["npv"] - r["LB"]
    row["actually_exact"] = bool(r["UB"] - t["npv"] <= d)
    if r["exact_flag"]:
        row["pass"] = bool(in_bounds and s_in)
        row["criterion"] = "exact: truth in [LB-d, UB+d] and S_off in range"
    else:
        row["pass"] = bool(r["UB"] >= t["npv"] - d)
        row["criterion"] = "conservative: UB >= truth - d"
    # rule 3 soundness: whenever the cap does not bind the result must be exact
    row["rule3_sound"] = bool(r["cap_binding"] or in_bounds)
    return row


def e2_windows(exploration):
    cap = exploration.cap
    refs = exploration.info["references"]["references"]
    return [
        {
            "Q": ref["Q"],
            "C_star": ref["C_star"],
            "cap": cap.cap(ref["Q"]),
            "window": cap.window(ref["Q"], ref["C_star"]),
            "epsilon": cap.epsilon,
        }
        for ref in refs
    ]


def e4_rule1(exploration):
    rows = []
    for check in exploration.info.get("rule1", []):
        status = rp.rule1_status(exploration, check["Q"], check["direction"])
        rows.append(
            {
                "Q": check["Q"],
                "direction": check["direction"],
                "feasible": check["feasible"],
                "region": check["region"],
                "gap": status.get("gap"),
                "allowed": status.get("allowed"),
                "holds": status.get("holds"),
            }
        )
    return rows


def e11_break_even(exploration, truth, q, a_off, xs=(200000, 400000, 800000)):
    edge = (
        truth[(truth["tag"] == "E11_edge") & (truth["termination"] == "optimal")].copy()
        if not truth.empty
        else pd.DataFrame()
    )
    out = {"region": {}, "truth": {}}
    for which in ("inner", "outer"):
        out["region"][which] = rp.xi_first_sat(exploration, q, which=which)
        out["region"][which]["xi_max"] = {
            x: rp.break_even(exploration, q, 0.0, x, which=which) for x in xs
        }
    if not edge.empty:
        edge["x"] = edge["fix"].apply(lambda f: f["S_off"])
        edge = edge.sort_values("x")
        c1 = dict(zip(edge["x"], edge["npv"]))
        out["truth"]["C1"] = c1
        if 0 in c1:
            out["truth"]["xi_max"] = {
                x: 1 + (c1[0] - c1[x]) / (a_off * x) for x in xs if x in c1
            }
            xs_sorted = sorted(c1)
            out["truth"]["xi_first_fd"] = 1 - (c1[xs_sorted[1]] - c1[0]) / (
                a_off * xs_sorted[1]
            )
            out["truth"]["xi_sat_fd"] = 1 - (c1[xs_sorted[-1]] - c1[xs_sorted[-2]]) / (
                a_off * (xs_sorted[-1] - xs_sorted[-2])
            )
    return out


def to_json(obj):
    """
    JSON encoder for numpy values and DataFrames (json.dumps(default=to_json))
    """
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, pd.DataFrame):
        return obj.to_dict(orient="records")
    return str(obj)
