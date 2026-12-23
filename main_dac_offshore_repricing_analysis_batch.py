"""
Evaluation of the one-target batch explorations of the small model
(main_dac_offshore_repricing_experiments.py explore_target --method batch): re-prices each
exploration at its target, compares with the ground truth runs (truth_main.json) and with
the ORACLE exploration over the target range (E7, epsilon = 0.286, from analysis.json of
the same run), and writes the numbers to <run>/analysis_batch.json and the plots to
Claude outputs/near_optimal_batch_figs.

Besides the sampled gap that batch_oracle stops on, the certified worst-case l-inf distance
between the outer and the inner approximation is computed with the max-min problem of
ORACLE (pyoNearOpt.exploration_methods.ORACLE.solve_max_min_distance), so that the
accuracy is comparable with ORACLE's tolerance.

Usage: python main_dac_offshore_repricing_analysis_batch.py --run Run_1
"""

import argparse
import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import pyomo.environ as pyo

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from dac_offshore.global_vars import SAVE_PATHS
from dac_offshore.near_optimal import analysis
from dac_offshore.near_optimal import repricing as rp
from dac_offshore.near_optimal.plots import (
    BAND_MARGIN,
    BLUE,
    INK2,
    ORANGE,
    RED,
    REGION,
    XI_GRID,
    plot_kappa,
    set_style,
)

FIGS = Path("Claude outputs") / "near_optimal_batch_figs"
TARGETS = (("Q_min", "qmin"), ("Q_mid", "qmid"), ("Q_max", "qmax"))
GREY = "#8a8a8a"


def question_key(xi=1.0, pi=1.0, kappa=1.0):
    return (round(xi, 4), round(pi, 4), round(kappa, 4))


def queued_keys(exploration):
    return {question_key(**q) for q in exploration.info.get("queue", [])}


def certified_distance(exploration, time_limit=600):
    """
    Certified max. l-inf distance (scaled) of the outer to the inner approximation: the best
    bound of ORACLE's max-min problem (an upper bound, if the solve stops at the time limit)
    """
    from pyoNearOpt import approximation
    from pyoNearOpt.exploration_methods.ORACLE import solve_max_min_distance

    solver = pyo.SolverFactory("gurobi")
    solver.options["TimeLimit"] = time_limit
    solver.options["MIPGap"] = 1e-3
    pa = approximation(
        A=exploration.A,
        X=exploration.X,
        b=exploration.b,
        name_list=exploration.names,
        use_bigM=False,
        lp_solver=pyo.SolverFactory("gurobi"),
    )
    _, point, distance, solve_time = solve_max_min_distance(pa, solver, use_bigM=False)
    return {
        "distance": None if distance is None else float(distance),
        "solve_time_s": float(solve_time),
        "point": None if point is None else np.asarray(point).tolist(),
    }


def compare_all(exploration, truth, q, label):
    """All ground truth runs at q (no fixed S_off) against the re-priced exploration"""
    t = truth[
        np.isclose(truth["q"], q)
        & truth["fix"].isna()
        & (truth["termination"] == "optimal")
    ]
    cases = sorted({question_key(r.xi, r.pi, r.kappa) for r in t.itertuples()})
    queued = queued_keys(exploration)
    rows = []
    for xi, pi, kappa in cases:
        row = analysis.compare(
            exploration, q, truth, xi=xi, pi=pi, kappa=kappa, experiment=label
        )
        row["queued"] = (xi, pi, kappa) in queued
        row["gap_UB_LB"] = row["UB"] - row["LB"]
        rows.append(row)
    return rows


def oracle_rows(old_analysis, q):
    """Comparisons of the ORACLE E7 exploration (range of targets) at q, by question"""
    rows = {}
    for key in ("E7", "E7_pi_kappa", "E3"):
        for r in old_analysis.get(key, []):
            if np.isclose(r["q"], q) and r.get("truth") is not None:
                if key == "E3":
                    continue  # parity of the main run, not E7
                rows[question_key(r["xi"], r["pi"], r["kappa"])] = r
    return rows


# ------------------------------------------------------------------------- plots
def plot_xi_targets(explorations, truth, path):
    fig, axs = plt.subplots(
        1, len(explorations), figsize=(5.6 * len(explorations), 4.3), squeeze=False
    )
    tables = {}
    for ax, (label, (exploration, q)) in zip(axs[0], explorations.items()):
        df = rp.offshore_vs_markup(exploration, q, XI_GRID, margin=BAND_MARGIN)
        tables[label] = df
        ax.fill_between(
            df["xi"],
            df["S_off_range_lo"].astype(float) / 1e6,
            df["S_off_range_hi"].astype(float) / 1e6,
            color=REGION,
            lw=0,
            step="mid",
            label="designs within 10 M€/yr of the optimum (inner)",
        )
        exact = df["exact_flag"].values.astype(bool)
        y = df["S_off_inner"].values / 1e6
        ax.plot(
            df["xi"],
            np.where(exact, y, np.nan),
            color=BLUE,
            label="re-priced optimum, flagged exact",
        )
        ax.plot(
            df["xi"],
            np.where(~exact, y, np.nan),
            color=RED,
            ls=(0, (2, 2)),
            label="re-priced optimum, flagged conservative",
        )
        t = truth[
            np.isclose(truth["q"], q)
            & np.isclose(truth["pi"], 1)
            & np.isclose(truth["kappa"], 1)
            & truth["fix"].isna()
            & (truth["termination"] == "optimal")
        ]
        ax.plot(
            t["xi"],
            t["S_off"] / 1e6,
            "o",
            ms=6,
            color=ORANGE,
            mec="white",
            mew=1.5,
            label="direct re-optimisation",
            zorder=5,
        )
        ax.axvline(1.0, color=INK2, lw=1)
        ax.set_xlabel("Offshore markup ξ")
        ax.set_ylabel("Offshore DAC capacity (Mt CO₂/yr)")
        ax.set_title(
            f"{label}: Q ≥ {q / 1e6:.3f} Mt/yr, ε = {exploration.cap.epsilon:.3f}",
            loc="left",
            fontsize=10.5,
        )
    axs[0][0].legend(fontsize=8, loc="upper right")
    fig.suptitle(
        "Batch ORACLE, one exploration per target: re-priced offshore capacity vs. direct runs",
        x=0.01,
        ha="left",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return tables


def plot_lower_edge(exploration, truth, q, old_analysis, path):
    xmax = exploration.info["hi"][exploration.index["S_off"]]
    xs = np.linspace(0, xmax, 41)
    edge = rp.lower_edge(exploration, q, xs)
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    ax.fill_between(
        edge["x"] / 1e6,
        edge["C1_outer"] / 1e6,
        edge["C1_inner"] / 1e6,
        color=REGION,
        lw=0,
    )
    ax.plot(
        edge["x"] / 1e6,
        edge["C1_inner"] / 1e6,
        color=BLUE,
        label="batch, inner (upper bound)",
    )
    ax.plot(
        edge["x"] / 1e6,
        edge["C1_outer"] / 1e6,
        color=BLUE,
        ls=(0, (3, 2)),
        lw=1.2,
        label="batch, outer (lower bound)",
    )
    e7 = pd.DataFrame(old_analysis.get("E7_lower_edge", []))
    if not e7.empty:
        e7 = e7[e7["x"] <= xmax * 1.001]
        ax.plot(
            e7["x"] / 1e6,
            e7["C1_inner"] / 1e6,
            color=GREY,
            lw=1.4,
            label="ORACLE E7 (range of targets), inner",
        )
    ax.axhline(exploration.cap.cap() / 1e6, color=INK2, lw=1, ls=(0, (4, 3)))
    ax.text(
        0.005,
        exploration.cap.cap() / 1e6,
        " cost cap",
        va="bottom",
        fontsize=8.5,
        color=INK2,
    )
    t = truth[(truth["tag"] == "E11_edge") & (truth["termination"] == "optimal")]
    t = t[t["fix"].apply(lambda f: f["S_off"] <= xmax * 1.001)]
    ax.plot(
        t["fix"].apply(lambda f: f["S_off"]) / 1e6,
        t["npv"] / 1e6,
        "o",
        ms=6,
        color=ORANGE,
        mec="white",
        mew=1.5,
        label="direct runs, S_off fixed",
        zorder=5,
    )
    ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
    ax.set_ylabel("System cost at parity (M€/yr)")
    ax.set_title(
        f"Lower edge C₁(x) at Q_min, one-target batch exploration (ε = {exploration.cap.epsilon:.3f})",
        loc="left",
        fontsize=10.5,
    )
    ax.legend(fontsize=8.5, loc="upper center")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return edge


def plot_convergence(histories, certified, path):
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    colors = {"Q_min": BLUE, "Q_mid": ORANGE, "Q_max": "#1baf7a"}
    for label, h in histories.items():
        gaps = h["max_gap_history"]
        ax.plot(
            np.arange(1, len(gaps) + 1),
            gaps,
            color=colors[label],
            lw=1.8,
            label=f"{label}: largest sampled gap",
        )
        c = certified[label]["distance"]
        if c is not None:
            ax.plot(
                len(gaps) + {"Q_min": 0, "Q_mid": -0.25, "Q_max": 0.25}[label],
                c,
                "D",
                ms=8,
                color=colors[label],
                mec="white",
                mew=1.5,
            )
            ax.annotate(
                f"{c:.3f}",
                (len(gaps), c),
                xytext=(12, {"Q_min": 0, "Q_mid": 7, "Q_max": -7}[label]),
                textcoords="offset points",
                fontsize=8,
                color=colors[label],
                va="center",
            )
    ax.axhline(0.05, color=INK2, lw=1, ls=(0, (4, 3)))
    ax.text(1, 0.05, " tol = 0.05", va="bottom", fontsize=8.5, color=INK2)
    ax.set_yscale("log")
    ax.set_xlabel("Batch iteration (4 support solves each)")
    ax.set_ylabel("Gap between outer and inner (scaled)")
    ax.set_title(
        "Convergence of batch ORACLE; diamonds: certified worst-case l∞ distance at the end",
        loc="left",
        fontsize=10.5,
    )
    ax.legend(fontsize=8.5)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_accuracy(rows, path):
    """UB - direct per comparison, batch vs ORACLE E7 (same question and target)"""
    sel = [r for r in rows if r.get("oracle_UB_minus_truth") is not None]
    sel.sort(key=lambda r: (r["q"], r["xi"], r["pi"], r["kappa"]))
    labels = [
        f"{r['target']} "
        + (
            ", ".join(f"{n}={r[n]:g}" for n in ("xi", "pi", "kappa") if r[n] != 1)
            or "parity"
        )
        for r in sel
    ]
    floor = 1e-3
    b = np.maximum([max(r["UB_minus_truth"], 0) / 1e6 for r in sel], floor)
    o = np.maximum([max(r["oracle_UB_minus_truth"], 0) / 1e6 for r in sel], floor)
    y = np.arange(len(sel))
    fig, ax = plt.subplots(figsize=(7.2, 0.26 * len(sel) + 1.4))
    ax.hlines(y, np.minimum(b, o), np.maximum(b, o), color="#d5d5d5", lw=1.5)
    ax.plot(o, y, "s", ms=6, color=GREY, label="ORACLE E7 (range of targets)")
    ax.plot(b, y, "o", ms=6, color=BLUE, label="batch, one target")
    for yi, r in zip(y, sel):
        if not r["exact_flag"]:
            ax.text(
                1.05,
                yi,
                "conservative",
                transform=ax.get_yaxis_transform(),
                fontsize=7.5,
                color=RED,
                va="center",
            )
    ax.set_yticks(y, labels, fontsize=7.5)
    ax.set_xscale("log")
    ax.set_xlabel(
        f"UB − direct (M€/yr, values below {floor * 1e3:.0f} k€/yr shown at the floor)"
    )
    ax.set_title("Re-pricing error per question", loc="left", fontsize=10.5)
    ax.legend(fontsize=8, loc="lower right")
    ax.invert_yaxis()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="Run_1")
    parser.add_argument("--skip_certified", action="store_true")
    args = parser.parse_args()
    run_root = SAVE_PATHS["local"] / "near_optimal_repricing" / args.run
    set_style()
    FIGS.mkdir(parents=True, exist_ok=True)
    truth = analysis.load_truth(run_root)
    old_analysis = json.loads((run_root / "analysis.json").read_text())

    out = {"targets": {}, "comparisons": []}
    explorations, histories, certified = {}, {}, {}
    for label, key in TARGETS:
        path = Path((run_root / f"exploration_batch_{key}.txt").read_text().strip())
        exploration = rp.Exploration.load(path)
        q = exploration.info["targets"][0]
        explorations[label] = (exploration, q)
        histories[label] = json.loads((path / "batch_history.json").read_text())
        info = exploration.info
        certified[label] = (
            {"distance": None}
            if args.skip_certified
            else certified_distance(exploration)
        )
        if certified[label]["distance"] is not None:
            # the sampled gap is no certificate: delta uses the certified distance where larger
            exploration.tolerance = max(
                exploration.tolerance, certified[label]["distance"]
            )
        out["targets"][label] = {
            "q": q,
            "epsilon": exploration.cap.epsilon,
            "cap": exploration.cap.cap(),
            "cost_range": exploration.range("cost"),
            "delta_cost": exploration.delta_cost(),
            "n_points": int(exploration.X.shape[0]),
            "n_cuts": int(exploration.A.shape[0]),
            "n_solves": info.get("n_solves"),
            "iterations": info.get("iterations"),
            "stop_reason": info.get("stop_reason"),
            "converged": info.get("converged"),
            "final_sampled_gap": info.get("final_gap"),
            "certified": certified[label],
            "setup_time_s": info.get("setup_time_s"),
            "queue_time_s": info.get("queue_time_s"),
            "exploration_time_s": info.get("exploration_time_s"),
            "total_time_s": info.get("total_time_s"),
            "batch_wall_s": float(np.sum(info.get("batch_wall_times_s", []))),
            "support_solve_sum_s": float(np.sum(info.get("support_solve_times_s", []))),
            "rule1": analysis.e4_rule1(exploration),
            "range": {a: exploration.range(a) for a in exploration.index},
        }
        oracle = oracle_rows(old_analysis, q)
        for row in compare_all(exploration, truth, q, label):
            row["target"] = label
            o = oracle.get(question_key(row["xi"], row["pi"], row["kappa"]))
            row["oracle_UB_minus_truth"] = None if o is None else o["UB_minus_truth"]
            row["oracle_gap_UB_LB"] = None if o is None else o["UB"] - o["LB"]
            row["oracle_exact_flag"] = None if o is None else o["exact_flag"]
            out["comparisons"].append(row)

    rows = out["comparisons"]
    out["summary"] = {
        "n": len(rows),
        "n_queued": sum(r["queued"] for r in rows),
        "exact_flag_violations": [
            r for r in rows if r["exact_flag"] and not r["truth_in_bounds"]
        ],
        "UB_below_truth": [r for r in rows if r["UB"] < r["truth"] - r["delta"]],
        "rule3_unsound": [r for r in rows if not r["rule3_sound"]],
        "failed": [r for r in rows if not r["pass"]],
        "max_UB_minus_truth_exact": max(
            (r["UB_minus_truth"] for r in rows if r["exact_flag"]), default=None
        ),
        "max_UB_minus_truth_exact_not_queued": max(
            (r["UB_minus_truth"] for r in rows if r["exact_flag"] and not r["queued"]),
            default=None,
        ),
        "max_gap_UB_LB_exact": max(
            (r["gap_UB_LB"] for r in rows if r["exact_flag"]), default=None
        ),
    }
    q_min_expl, q_min = explorations["Q_min"]
    out["xi_tables"] = plot_xi_targets(
        explorations, truth, FIGS / "offshore_vs_xi_batch.png"
    )
    out["lower_edge"] = plot_lower_edge(
        q_min_expl, truth, q_min, old_analysis, FIGS / "lower_edge_qmin_batch.png"
    )
    out["E11"] = analysis.e11_break_even(q_min_expl, truth, q_min, q_min_expl.a_off)
    out["kappa_table"], out["kappa_star_region"], _ = plot_kappa(
        q_min_expl, truth, q_min, FIGS / "dac_cost_scan_qmin_batch.png"
    )
    plot_convergence(histories, certified, FIGS / "convergence_batch.png")
    plot_accuracy(rows, FIGS / "accuracy_batch_vs_oracle.png")
    out["oracle_E7"] = {
        "epsilon": old_analysis.get("E7_epsilon"),
        "delta_cost": (old_analysis.get("E7") or [{}])[0].get("delta_cost"),
    }

    (run_root / "analysis_batch.json").write_text(
        json.dumps(out, indent=1, default=analysis.to_json)
    )
    for label, t in out["targets"].items():
        print(
            label,
            {
                k: t[k]
                for k in (
                    "q",
                    "epsilon",
                    "cost_range",
                    "delta_cost",
                    "n_points",
                    "n_cuts",
                    "n_solves",
                    "iterations",
                    "stop_reason",
                    "final_sampled_gap",
                    "total_time_s",
                )
            },
            "certified",
            t["certified"]["distance"],
        )
    for r in rows:
        print(
            f"{r['target']:6s} xi={r['xi']:<5} pi={r['pi']:<5} k={r['kappa']:<5} queued={r['queued']!s:5} "
            f"LB={r['LB'] / 1e6:9.2f} UB={r['UB'] / 1e6:9.2f} truth={r['truth'] / 1e6:9.2f} "
            f"UB-t={r['UB_minus_truth'] / 1e6:8.3f} gap={r['gap_UB_LB'] / 1e6:8.3f} bind={r['cap_binding']!s:5} "
            f"exact={r['exact_flag']!s:5} pass={r['pass']} "
            f"oracle UB-t={(r['oracle_UB_minus_truth'] or float('nan')) / 1e6:8.3f}"
        )
    print(
        "summary",
        {k: (len(v) if isinstance(v, list) else v) for k, v in out["summary"].items()},
    )


if __name__ == "__main__":
    main()
