"""
Evaluation of the re-pricing experiments E0-E12 (CLAUDE_CODE_TASK_near_optimal_repricing.md)
on the small model (main_dac_offshore_repricing_experiments.py): compares the re-priced
explorations (dac_offshore.near_optimal.repricing) with the ground truth runs, writes
all numbers to <run>/analysis.json and the plots to
Claude outputs/near_optimal_repricing_figs.

Usage: python main_dac_offshore_repricing_analysis.py --run Run_1
"""
import argparse
import json
from pathlib import Path

import h5py
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from dac_offshore.near_optimal import repricing as rp
from dac_offshore.global_vars import SAVE_PATHS

FIGS = Path("Claude outputs") / "near_optimal_repricing_figs"
XI_GRID = np.round(np.arange(0.2, 2.0001, 0.02), 4)
BAND_MARGIN = 10e6  # EUR/yr: near-optimal band of the plots (about 2 % of dC* at Q_min)
KAPPA_GRID = np.round(np.arange(0.2, 1.0001, 0.02), 4)

BLUE, ORANGE, AQUA, RED = "#257de0", "#f47230", "#00b894", "#d63031"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
REGION = "#d6e6f9"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#bbbbbb",
    "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "legend.frameon": False, "savefig.dpi": 160, "lines.linewidth": 2,
})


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
    sel = truth[(np.isclose(truth["q"], q)) & np.isclose(truth["xi"], xi) & np.isclose(truth["pi"], pi)
                & np.isclose(truth["kappa"], kappa) & truth["fix"].isna() & (truth["termination"] == "optimal")]
    return None if sel.empty else sel.iloc[-1]


# --------------------------------------------------------------------- comparison
def compare(exploration, q, truth, xi=1.0, pi=1.0, kappa=1.0, experiment=""):
    """Re-priced bounds and flags against the ground truth, with the pass criterion"""
    r = rp.reprice(exploration, q, xi=xi, pi=pi, kappa=kappa)
    row = {"experiment": experiment, "q": q, "xi": xi, "pi": pi, "kappa": kappa,
           "LB": r["LB"], "UB": r["UB"], "delta": r["delta"], "delta_cost": r["delta_cost"],
           "S_off_inner": r["inner"]["S_off"], "S_on_inner": r["inner"]["S_on"], "Cu_inner": r["inner"]["Cu"],
           "K_pipe_inner": r["inner"]["K_pipe"], "cap_slack_inner": r["cap_slack_inner"],
           "cap_binding": r["cap_binding"], "rule1": r["rule1"].get("holds"),
           "rule1_direction": r["rule1_direction"], "exact_flag": r["exact_flag"]}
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
    lo_i, hi_i = rp.near_optimal_range(exploration, q, "S_off", xi=xi, pi=pi, kappa=kappa,
                                       margin=r["delta_cost"])
    row["S_off_range_inner"] = (lo_i, hi_i)
    t = truth_row(truth, q, xi, pi, kappa)
    if t is None:
        row["truth"] = None
        return row
    row.update(truth=t["npv"], truth_S_off=t["S_off"], truth_S_on=t["S_on"], truth_Cu=t["Cu"],
               truth_K_pipe=t["K_pipe"])
    d = r["delta"]
    in_bounds = r["LB"] - d <= t["npv"] <= r["UB"] + d
    s_tol = exploration.tolerance * exploration.range("S_off") + 1e-3
    s_in = (lo is not None and lo - s_tol <= t["S_off"] <= -hi + s_tol)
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


# --------------------------------------------------------------------------- E1
def e1_cost_units(run_root, survey, fractions=(0.05, 0.1, 0.2)):
    rows = []
    folders = sorted((run_root / "1995" / "DAC").glob("*_survey_*"))
    for fraction in fractions:
        target = next((t for t in survey["targets"] if np.isclose(t["fraction"], fraction)), None)
        folder = next((f for f in folders if f.name.endswith(f"_survey_{fraction}-1")
                       or f.name.endswith(f"_survey_{fraction}")), None)
        if target is None or folder is None:
            continue
        check = target["check"]
        with h5py.File(folder / "optimization_results.h5", "r") as f:
            h5 = {"K_on": 0.0, "K_mark": 0.0, "K_pipe": 0.0}
            nodes = f["design/nodes/period1"]
            for node in nodes:
                for tec, key in (("DAC_Adsorption_onshore", "K_on"), ("DAC_Adsorption_offshore", "K_mark")):
                    if tec in nodes[node]:
                        g = nodes[node][tec]
                        h5[key] += float(np.sum(g["capex_tot"][()]) + np.sum(g["opex_fixed"][()])
                                         + np.sum(g["opex_variable"][()]))
            pipe = f["design/networks/period1/CO2_Pipeline"]
            for arc in pipe:
                g = pipe[arc]
                h5["K_pipe"] += float(np.sum(g["capex"][()]) + np.sum(g["opex_fixed"][()])
                                      + np.sum(g["opex_variable"][()]))
            npv_h5 = float(f["summary/total_npv"][()])
        rows.append({
            "fraction": fraction, "Q": target["Q"], "npv": check["npv"], "npv_h5": npv_h5,
            **{f"{k}_model": check[k] for k in ("K_on", "K_mark", "K_pipe")},
            **{f"{k}_h5": v for k, v in h5.items()},
            **{f"{k}_diff": check[k] - h5[k] for k in ("K_on", "K_mark", "K_pipe")},
            "K_on_minus_aS": check["K_on_minus_aS"], "K_mark_minus_aS": check["K_mark_minus_aS"],
            "npv_minus_K_minus_rest": check["npv_minus_K_minus_rest"],
        })
    return rows


# --------------------------------------------------------------------------- E2
def e2_windows(exploration):
    cap = exploration.cap
    refs = exploration.info["references"]["references"]
    return [{"Q": ref["Q"], "C_star": ref["C_star"], "cap": cap.cap(ref["Q"]),
             "window": cap.window(ref["Q"], ref["C_star"]), "epsilon": cap.epsilon} for ref in refs]


# --------------------------------------------------------------------------- E4
def e4_rule1(exploration):
    rows = []
    for check in exploration.info.get("rule1", []):
        status = rp.rule1_status(exploration, check["Q"], check["direction"])
        rows.append({"Q": check["Q"], "direction": check["direction"], "feasible": check["feasible"],
                     "region": check["region"], "gap": status.get("gap"), "allowed": status.get("allowed"),
                     "holds": status.get("holds")})
    return rows


# -------------------------------------------------------------------------- E11
def e11_break_even(exploration, truth, q, a_off, xs=(200000, 400000, 800000)):
    edge = truth[(truth["tag"] == "E11_edge") & (truth["termination"] == "optimal")].copy() if not truth.empty else pd.DataFrame()
    out = {"region": {}, "truth": {}}
    for which in ("inner", "outer"):
        out["region"][which] = rp.xi_first_sat(exploration, q, which=which)
        out["region"][which]["xi_max"] = {x: rp.break_even(exploration, q, 0.0, x, which=which) for x in xs}
    if not edge.empty:
        edge["x"] = edge["fix"].apply(lambda f: f["S_off"])
        edge = edge.sort_values("x")
        c1 = dict(zip(edge["x"], edge["npv"]))
        out["truth"]["C1"] = c1
        if 0 in c1:
            out["truth"]["xi_max"] = {x: 1 + (c1[0] - c1[x]) / (a_off * x) for x in xs if x in c1}
            xs_sorted = sorted(c1)
            out["truth"]["xi_first_fd"] = 1 - (c1[xs_sorted[1]] - c1[0]) / (a_off * xs_sorted[1])
            out["truth"]["xi_sat_fd"] = 1 - (c1[xs_sorted[-1]] - c1[xs_sorted[-2]]) / (
                a_off * (xs_sorted[-1] - xs_sorted[-2]))
    return out


# ------------------------------------------------------------------------- plots
def plot_lower_edge(exploration, truth, q, path):
    xmax = exploration.info["hi"][exploration.index["S_off"]]
    xs = np.linspace(0, xmax, 61)
    edge = rp.lower_edge(exploration, q, xs)
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    ax.fill_between(edge["x"] / 1e6, edge["C1_outer"] / 1e9, edge["C1_inner"] / 1e9, color=REGION, lw=0)
    ax.plot(edge["x"] / 1e6, edge["C1_inner"] / 1e9, color=BLUE, label="inner (upper bound)")
    ax.plot(edge["x"] / 1e6, edge["C1_outer"] / 1e9, color=BLUE, ls=(0, (3, 2)), lw=1.2,
            label="outer (lower bound)")
    cap = exploration.cap.cap(q)
    ax.axhline(cap / 1e9, color=INK2, lw=1, ls=(0, (4, 3)))
    ax.text(0.01, cap / 1e9, " cost cap at Q_min", va="bottom", fontsize=8.5, color=INK2)
    t = truth[(truth["tag"] == "E11_edge") & (truth["termination"] == "optimal")] if not truth.empty else []
    if len(t):
        x = t["fix"].apply(lambda f: f["S_off"])
        ax.plot(x / 1e6, t["npv"] / 1e9, "o", ms=6, color=ORANGE, mec="white", mew=1.5,
                label="direct runs, S_off fixed", zorder=5)
    ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
    ax.set_ylabel("System cost at parity (bn €/yr)")
    ax.set_title(f"Lower edge C₁(x) at Q_min = {q / 1e6:.3f} Mt/yr (small model, ε = {exploration.cap.epsilon:.3f})",
                 loc="left", fontsize=10.5)
    ax.legend(loc="upper center", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return edge


def plot_xi(exploration, truth, qs, path, title):
    fig, axs = plt.subplots(1, len(qs), figsize=(6.2 * len(qs), 4.4), squeeze=False)
    tables = {}
    for ax, (label, q) in zip(axs[0], qs):
        df = rp.offshore_vs_markup(exploration, q, XI_GRID, margin=BAND_MARGIN)
        tables[label] = df
        ax.fill_between(df["xi"], df["S_off_range_lo"].astype(float) / 1e6, df["S_off_range_hi"].astype(float) / 1e6,
                        color=REGION, lw=0,
                        step="mid", label="designs within 10 M€/yr of the optimum (inner)")
        exact = df["exact_flag"].values
        y = df["S_off_inner"].values / 1e6
        ax.plot(df["xi"], np.where(exact, y, np.nan), color=BLUE, label="re-priced optimum, flagged exact")
        ax.plot(df["xi"], np.where(~exact, y, np.nan), color=RED, ls=(0, (2, 2)),
                label="re-priced optimum, flagged conservative")
        if not truth.empty:
            t = truth[np.isclose(truth["q"], q) & np.isclose(truth["pi"], 1) & np.isclose(truth["kappa"], 1)
                      & truth["fix"].isna() & (truth["termination"] == "optimal")]
            ax.plot(t["xi"], t["S_off"] / 1e6, "o", ms=6, color=ORANGE, mec="white", mew=1.5,
                    label="direct re-optimisation", zorder=5)
        ax.axvline(1.0, color=INK2, lw=1)
        ax.set_xlabel("Offshore markup ξ")
        ax.set_ylabel("Offshore DAC capacity (Mt CO₂/yr)")
        ax.set_title(f"{label}: Q = {q / 1e6:.3f} Mt/yr", loc="left", fontsize=10.5)
    axs[0][0].legend(fontsize=8, loc="upper right")
    fig.suptitle(title, x=0.01, ha="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return tables


def plot_kappa(exploration, truth, q, path):
    df, kappa_star, s_base = rp.dac_cost_scan(exploration, q, KAPPA_GRID, margin=BAND_MARGIN)
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    exact = df["exact_flag"].values
    for ax, col, lab in [(axs[0], "S_dac", "DAC capacity S_on + S_off (Mt/yr)"), (axs[1], "Cu", "Curtailment (TWh/yr)")]:
        scale = 1e6
        y = df[col].values / scale
        ax.plot(df["kappa"], np.where(exact, y, np.nan), color=BLUE, label="re-priced, flagged exact")
        ax.plot(df["kappa"], np.where(~exact, y, np.nan), color=RED, ls=(0, (2, 2)), label="re-priced, flagged conservative")
        if col == "Cu":
            ax.fill_between(df["kappa"], df["Cu_lo"].astype(float) / scale, df["Cu_hi"].astype(float) / scale,
                            color=REGION, lw=0,
                            label="range within 10 M€/yr (inner)")
        if not truth.empty:
            t = truth[np.isclose(truth["q"], q) & np.isclose(truth["xi"], 1) & np.isclose(truth["pi"], 1)
                      & truth["fix"].isna() & (truth["termination"] == "optimal")]
            ty = (t["S_on"] + t["S_off"]) if col == "S_dac" else t["Cu"]
            ax.plot(t["kappa"], ty / scale, "o", ms=6, color=ORANGE, mec="white", mew=1.5,
                    label="direct re-optimisation", zorder=5)
        ax.set_xlabel("DAC cost factor κ")
        ax.set_ylabel(lab)
    axs[0].legend(fontsize=8)
    axs[0].set_title(f"DAC cost scan at Q_min = {q / 1e6:.3f} Mt/yr", loc="left", fontsize=10.5)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return df, kappa_star, s_base


def write_table(out, path):
    """Markdown table of all comparisons with a ground truth (M EUR/yr)"""
    lines = ["| ID | Q (Mt/yr) | change | LB | UB | direct | UB − direct | δ | S_off re-priced / direct (kt) "
             "| cap binding | rule 1 | flagged | pass |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for key in ("E3", "E5", "E6", "xi_scan", "xi_low", "E7", "E7_pi_kappa", "E7_geq", "E8", "E9", "E10"):
        for r in out.get(key, []):
            if r.get("truth") is None:
                continue
            change = ", ".join(f"{n} = {r[n]}" for n in ("xi", "pi", "kappa") if r[n] != 1) or "parity"
            r1 = {True: "holds", False: "fails", None: "–"}[r["rule1"]]
            lines.append(
                f"| {key} | {r['q'] / 1e6:.3f} | {change} | {r['LB'] / 1e6:.1f} | {r['UB'] / 1e6:.1f} | "
                f"{r['truth'] / 1e6:.1f} | {(r['UB'] - r['truth']) / 1e6:.1f} | {r['delta'] / 1e6:.0f} | "
                f"{r['S_off_inner'] / 1e3:.0f} / {r['truth_S_off'] / 1e3:.0f} | {'yes' if r['cap_binding'] else 'no'} | "
                f"{r1} | {'exact' if r['exact_flag'] else 'conservative'} | {'✓' if r['pass'] else '✗'} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _json(obj):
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="Run_1")
    parser.add_argument("--small_label", default="eps_small")
    args = parser.parse_args()
    run_root = SAVE_PATHS["local"] / "near_optimal_repricing" / args.run
    FIGS.mkdir(parents=True, exist_ok=True)
    main_path = Path((run_root / "exploration_main.txt").read_text().strip())
    exploration = rp.Exploration.load(main_path)
    truth = load_truth(run_root)
    survey = json.loads((run_root / "survey.json").read_text())
    q_min, q_mid, q_max = exploration.info["targets"]
    a_off = exploration.a_off
    out = {"exploration": str(main_path), "tolerance": exploration.tolerance,
           "epsilon": exploration.cap.epsilon, "cap": exploration.info["cap"],
           "n_points": int(exploration.X.shape[0]), "n_cuts": int(exploration.A.shape[0]),
           "delta_cost": exploration.delta_cost(), "range": {a: exploration.range(a) for a in exploration.index}}

    out["E1"] = e1_cost_units(run_root, survey)
    out["E2"] = e2_windows(exploration)
    out["E3"] = [compare(exploration, q, truth, experiment="E3") for q in (q_min, q_mid, q_max)]
    refs = {round(r["Q"]): r for r in exploration.info["references"]["references"]}
    for row in out["E3"]:
        ref = refs.get(round(row["q"]))
        row["C_star_penalised_run"] = ref["C_star"] if ref else None
        row["C_star_in_bounds"] = bool(ref and row["LB"] - row["delta"] <= ref["C_star"] <= row["UB"] + row["delta"])
    out["E4"] = e4_rule1(exploration)
    out["E5"] = [compare(exploration, q, truth, xi=xi, experiment="E5") for q in (q_min, q_max) for xi in (1.2, 1.4, 1.6, 2.0)]
    out["E6"] = [compare(exploration, q, truth, xi=xi, experiment="E6") for q in (q_min, q_max) for xi in (0.4, 0.6, 0.8)]
    out["xi_scan"] = [compare(exploration, q, truth, xi=xi, experiment="xi_scan") for q in (q_min, q_max)
                      for xi in (1.05, 1.1, 1.15, 1.3)]
    out["E8"] = [compare(exploration, q_min, truth, pi=pi, experiment="E8") for pi in (1.5, 2.0, 0.5, 0.25)]
    out["E9"] = [compare(exploration, q_min, truth, kappa=k, experiment="E9") for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4)]
    out["E10"] = [compare(exploration, q_min, truth, xi=1.3, pi=1.5, experiment="E10")]
    out["xi_low"] = ([compare(exploration, q_min, truth, xi=xi, experiment="xi_low") for xi in (0.2, 0.3)]
                     + [compare(exploration, q_min, truth, kappa=0.2, experiment="xi_low")]
                     + [compare(exploration, q_mid, truth, xi=xi, experiment="xi_mid") for xi in (0.6, 1.05)])
    out["E11"] = e11_break_even(exploration, truth, q_min, a_off)
    bisect = run_root / "bisect.json"
    if bisect.exists():
        out["E11"]["truth"]["xi_first_bisection"] = json.loads(bisect.read_text())[-1]["interval"]

    small_file = run_root / f"exploration_{args.small_label}.txt"
    if small_file.exists():
        small = rp.Exploration.load(Path(small_file.read_text().strip()))
        out["E7_epsilon"] = small.cap.epsilon
        out["E7_rule1"] = e4_rule1(small)
        out["E7"] = [compare(small, q, truth, xi=xi, experiment="E7") for q in (q_min, q_max)
                     for xi in (0.2, 0.3, 0.4, 0.6, 0.8, 1.2, 1.4, 1.6, 2.0)]
        out["E7_pi_kappa"] = ([compare(small, q_min, truth, pi=pi, experiment="E7") for pi in (1.5, 2.0, 0.5, 0.25)]
                              + [compare(small, q_min, truth, kappa=k, experiment="E7") for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4)])
        out["E7_lower_edge"] = plot_lower_edge(small, truth, q_min, FIGS / "lower_edge_qmin_small_eps.png")
        out["E7_E11"] = e11_break_even(small, truth, q_min, a_off)
        out["E7_kappa_table"], out["E7_kappa_star_region"], _ = plot_kappa(
            small, truth, q_min, FIGS / "dac_cost_scan_qmin_small_eps.png")
        out["E7_xi_table"] = plot_xi(small, truth, [("Q_min", q_min), ("Q_max", q_max)], FIGS / "e7_offshore_vs_xi_small_eps.png",
                                     f"E7: ε = {small.cap.epsilon:.3f} (one fifth): re-priced offshore capacity vs. direct runs")
    geq_file = run_root / "exploration_eps_small_geq.txt"
    if geq_file.exists():
        # first E7 run: rule 1 checked with Q(d) >= q (counterexample, learnings L16)
        geq = rp.Exploration.load(Path(geq_file.read_text().strip()))
        out["E7_geq_rule1"] = e4_rule1(geq)
        out["E7_geq"] = [compare(geq, q_min, truth, xi=xi, experiment="E7 (Q>=q check)") for xi in (0.2, 0.3)]
        out["E7_geq_slices"] = [compare(geq, q, truth, experiment="E3 on E7 (Q>=q)") for q in (q_min, q_mid, q_max)]
    tol2_file = run_root / "exploration_tol002.txt"
    if tol2_file.exists():
        fine = rp.Exploration.load(Path(tol2_file.read_text().strip()))
        out["E8_tol002"] = [compare(fine, q_min, truth, pi=pi, experiment="E8 tol 0.02") for pi in (1.5, 2.0, 0.5, 0.25)]
        out["E9_tol002"] = [compare(fine, q_min, truth, kappa=k, experiment="E9 tol 0.02") for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4)]

    # E12: all comparisons with a truth
    rows = [r for key in ("E3", "E5", "E6", "xi_scan", "xi_low", "E7", "E7_pi_kappa", "E8", "E9", "E10", "E8_tol002", "E9_tol002")
            for r in out.get(key, []) if r.get("truth") is not None]
    out["E12"] = {
        "n": len(rows),
        "exact_flag_violations": [r for r in rows if r["exact_flag"] and not r["truth_in_bounds"]],
        "S_off_violations": [r for r in rows if r["exact_flag"] and not r["truth_S_off_in_range"]],
        "UB_below_truth": [r for r in rows if r["UB"] < r["truth"] - r["delta"]],
        "rule3_unsound": [r for r in rows if not r["rule3_sound"]],
        "failed": [r for r in rows if not r["pass"]],
    }

    # plots
    out["lower_edge"] = plot_lower_edge(exploration, truth, q_min, FIGS / "lower_edge_qmin.png")
    out["xi_table"] = plot_xi(exploration, truth, [("Q_min", q_min), ("Q_max", q_max)], FIGS / "offshore_vs_xi.png",
                              f"Offshore capacity vs. markup ξ (ε = {exploration.cap.epsilon:.3f}, achieved tol = {exploration.tolerance:.3f})")
    out["kappa_table"], out["kappa_star_region"], out["S_dac_parity"] = plot_kappa(
        exploration, truth, q_min, FIGS / "dac_cost_scan_qmin.png")
    t9 = [r for r in out["E9"] if r.get("truth") is not None]
    base = truth_row(truth, q_min)
    if base is not None and t9:
        s0 = base["S_on"] + base["S_off"]
        over = [r["kappa"] for r in t9 if r["truth_S_on"] + r["truth_S_off"] > 1.01 * s0]
        out["kappa_star_truth"] = max(over) if over else None
        out["S_dac_truth_parity"] = s0

    (run_root / "analysis.json").write_text(json.dumps(out, indent=1, default=_json))
    write_table(out, FIGS / "results_table.md")
    print(json.dumps({k: out[k] for k in ("tolerance", "epsilon", "n_points", "n_cuts", "delta_cost")}, default=_json))
    for key in ("E3", "E5", "E6", "xi_scan", "xi_low", "E7", "E7_pi_kappa", "E7_geq", "E7_geq_slices", "E8", "E9", "E10",
                "E8_tol002", "E9_tol002"):
        for r in out.get(key, []):
            print(f"{key:8s} q={r['q'] / 1e6:.3f} xi={r['xi']} pi={r['pi']} k={r['kappa']} "
                  f"LB={r['LB'] / 1e6:.2f} UB={r['UB'] / 1e6:.2f} truth={(r['truth'] or 0) / 1e6:.2f} d={r['delta'] / 1e6:.2f} "
                  f"Soff_in={r['S_off_inner'] / 1e3:.0f}k Soff_t={(r.get('truth_S_off') or 0) / 1e3:.0f}k "
                  f"bind={r['cap_binding']} r1={r['rule1']} exact={r['exact_flag']} actual={r.get('actually_exact')} pass={r.get('pass')}")
    print("E12", {k: (len(v) if isinstance(v, list) else v) for k, v in out["E12"].items()})


if __name__ == "__main__":
    main()
