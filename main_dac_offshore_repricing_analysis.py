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
import numpy as np

from dac_offshore.global_vars import SAVE_PATHS
from dac_offshore.near_optimal import repricing as rp
from dac_offshore.near_optimal.analysis import (
    compare,
    e11_break_even,
    e2_windows,
    e4_rule1,
    load_truth,
    to_json,
    truth_row,
)
from dac_offshore.near_optimal.plots import (
    plot_kappa,
    plot_lower_edge,
    plot_xi,
    set_style,
)

FIGS = Path("Claude outputs") / "near_optimal_repricing_figs"


# --------------------------------------------------------------------------- E1
def e1_cost_units(run_root, survey, fractions=(0.05, 0.1, 0.2)):
    rows = []
    folders = sorted((run_root / "1995" / "DAC").glob("*_survey_*"))
    for fraction in fractions:
        target = next(
            (t for t in survey["targets"] if np.isclose(t["fraction"], fraction)), None
        )
        folder = next(
            (
                f
                for f in folders
                if f.name.endswith(f"_survey_{fraction}-1")
                or f.name.endswith(f"_survey_{fraction}")
            ),
            None,
        )
        if target is None or folder is None:
            continue
        check = target["check"]
        with h5py.File(folder / "optimization_results.h5", "r") as f:
            h5 = {"K_on": 0.0, "K_mark": 0.0, "K_pipe": 0.0}
            nodes = f["design/nodes/period1"]
            for node in nodes:
                for tec, key in (
                    ("DAC_Adsorption_onshore", "K_on"),
                    ("DAC_Adsorption_offshore", "K_mark"),
                ):
                    if tec in nodes[node]:
                        g = nodes[node][tec]
                        h5[key] += float(
                            np.sum(g["capex_tot"][()])
                            + np.sum(g["opex_fixed"][()])
                            + np.sum(g["opex_variable"][()])
                        )
            pipe = f["design/networks/period1/CO2_Pipeline"]
            for arc in pipe:
                g = pipe[arc]
                h5["K_pipe"] += float(
                    np.sum(g["capex"][()])
                    + np.sum(g["opex_fixed"][()])
                    + np.sum(g["opex_variable"][()])
                )
            npv_h5 = float(f["summary/total_npv"][()])
        rows.append(
            {
                "fraction": fraction,
                "Q": target["Q"],
                "npv": check["npv"],
                "npv_h5": npv_h5,
                **{f"{k}_model": check[k] for k in ("K_on", "K_mark", "K_pipe")},
                **{f"{k}_h5": v for k, v in h5.items()},
                **{f"{k}_diff": check[k] - h5[k] for k in ("K_on", "K_mark", "K_pipe")},
                "K_on_minus_aS": check["K_on_minus_aS"],
                "K_mark_minus_aS": check["K_mark_minus_aS"],
                "npv_minus_K_minus_rest": check["npv_minus_K_minus_rest"],
            }
        )
    return rows


def write_table(out, path):
    """Markdown table of all comparisons with a ground truth (M EUR/yr)"""
    lines = [
        "| ID | Q (Mt/yr) | change | LB | UB | direct | UB − direct | δ | S_off re-priced / direct (kt) "
        "| cap binding | rule 1 | flagged | pass |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in (
        "E3",
        "E5",
        "E6",
        "xi_scan",
        "xi_low",
        "E7",
        "E7_pi_kappa",
        "E7_geq",
        "E8",
        "E9",
        "E10",
    ):
        for r in out.get(key, []):
            if r.get("truth") is None:
                continue
            change = (
                ", ".join(f"{n} = {r[n]}" for n in ("xi", "pi", "kappa") if r[n] != 1)
                or "parity"
            )
            r1 = {True: "holds", False: "fails", None: "–"}[r["rule1"]]
            lines.append(
                f"| {key} | {r['q'] / 1e6:.3f} | {change} | {r['LB'] / 1e6:.1f} | {r['UB'] / 1e6:.1f} | "
                f"{r['truth'] / 1e6:.1f} | {(r['UB'] - r['truth']) / 1e6:.1f} | {r['delta'] / 1e6:.0f} | "
                f"{r['S_off_inner'] / 1e3:.0f} / {r['truth_S_off'] / 1e3:.0f} | {'yes' if r['cap_binding'] else 'no'} | "
                f"{r1} | {'exact' if r['exact_flag'] else 'conservative'} | {'✓' if r['pass'] else '✗'} |"
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="Run_1")
    parser.add_argument("--small_label", default="eps_small")
    args = parser.parse_args()
    run_root = SAVE_PATHS["local"] / "near_optimal_repricing" / args.run
    set_style()
    FIGS.mkdir(parents=True, exist_ok=True)
    main_path = Path((run_root / "exploration_main.txt").read_text().strip())
    exploration = rp.Exploration.load(main_path)
    truth = load_truth(run_root)
    survey = json.loads((run_root / "survey.json").read_text())
    q_min, q_mid, q_max = exploration.info["targets"]
    a_off = exploration.a_off
    out = {
        "exploration": str(main_path),
        "tolerance": exploration.tolerance,
        "epsilon": exploration.cap.epsilon,
        "cap": exploration.info["cap"],
        "n_points": int(exploration.X.shape[0]),
        "n_cuts": int(exploration.A.shape[0]),
        "delta_cost": exploration.delta_cost(),
        "range": {a: exploration.range(a) for a in exploration.index},
    }

    out["E1"] = e1_cost_units(run_root, survey)
    out["E2"] = e2_windows(exploration)
    out["E3"] = [
        compare(exploration, q, truth, experiment="E3") for q in (q_min, q_mid, q_max)
    ]
    refs = {round(r["Q"]): r for r in exploration.info["references"]["references"]}
    for row in out["E3"]:
        ref = refs.get(round(row["q"]))
        row["C_star_penalised_run"] = ref["C_star"] if ref else None
        row["C_star_in_bounds"] = bool(
            ref
            and row["LB"] - row["delta"] <= ref["C_star"] <= row["UB"] + row["delta"]
        )
    out["E4"] = e4_rule1(exploration)
    out["E5"] = [
        compare(exploration, q, truth, xi=xi, experiment="E5")
        for q in (q_min, q_max)
        for xi in (1.2, 1.4, 1.6, 2.0)
    ]
    out["E6"] = [
        compare(exploration, q, truth, xi=xi, experiment="E6")
        for q in (q_min, q_max)
        for xi in (0.4, 0.6, 0.8)
    ]
    out["xi_scan"] = [
        compare(exploration, q, truth, xi=xi, experiment="xi_scan")
        for q in (q_min, q_max)
        for xi in (1.05, 1.1, 1.15, 1.3)
    ]
    out["E8"] = [
        compare(exploration, q_min, truth, pi=pi, experiment="E8")
        for pi in (1.5, 2.0, 0.5, 0.25)
    ]
    out["E9"] = [
        compare(exploration, q_min, truth, kappa=k, experiment="E9")
        for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4)
    ]
    out["E10"] = [compare(exploration, q_min, truth, xi=1.3, pi=1.5, experiment="E10")]
    out["xi_low"] = (
        [
            compare(exploration, q_min, truth, xi=xi, experiment="xi_low")
            for xi in (0.2, 0.3)
        ]
        + [compare(exploration, q_min, truth, kappa=0.2, experiment="xi_low")]
        + [
            compare(exploration, q_mid, truth, xi=xi, experiment="xi_mid")
            for xi in (0.6, 1.05)
        ]
    )
    out["E11"] = e11_break_even(exploration, truth, q_min, a_off)
    bisect = run_root / "bisect.json"
    if bisect.exists():
        out["E11"]["truth"]["xi_first_bisection"] = json.loads(bisect.read_text())[-1][
            "interval"
        ]

    small_file = run_root / f"exploration_{args.small_label}.txt"
    if small_file.exists():
        small = rp.Exploration.load(Path(small_file.read_text().strip()))
        out["E7_epsilon"] = small.cap.epsilon
        out["E7_rule1"] = e4_rule1(small)
        out["E7"] = [
            compare(small, q, truth, xi=xi, experiment="E7")
            for q in (q_min, q_max)
            for xi in (0.2, 0.3, 0.4, 0.6, 0.8, 1.2, 1.4, 1.6, 2.0)
        ]
        out["E7_pi_kappa"] = [
            compare(small, q_min, truth, pi=pi, experiment="E7")
            for pi in (1.5, 2.0, 0.5, 0.25)
        ] + [
            compare(small, q_min, truth, kappa=k, experiment="E7")
            for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4)
        ]
        out["E7_lower_edge"] = plot_lower_edge(
            small, truth, q_min, FIGS / "lower_edge_qmin_small_eps.png"
        )
        out["E7_E11"] = e11_break_even(small, truth, q_min, a_off)
        out["E7_kappa_table"], out["E7_kappa_star_region"], _ = plot_kappa(
            small, truth, q_min, FIGS / "dac_cost_scan_qmin_small_eps.png"
        )
        out["E7_xi_table"] = plot_xi(
            small,
            truth,
            [("Q_min", q_min), ("Q_max", q_max)],
            FIGS / "e7_offshore_vs_xi_small_eps.png",
            f"E7: ε = {small.cap.epsilon:.3f} (one fifth): re-priced offshore capacity vs. direct runs",
        )
    geq_file = run_root / "exploration_eps_small_geq.txt"
    if geq_file.exists():
        # first E7 run: rule 1 checked with Q(d) >= q (counterexample, learnings L16)
        geq = rp.Exploration.load(Path(geq_file.read_text().strip()))
        out["E7_geq_rule1"] = e4_rule1(geq)
        out["E7_geq"] = [
            compare(geq, q_min, truth, xi=xi, experiment="E7 (Q>=q check)")
            for xi in (0.2, 0.3)
        ]
        out["E7_geq_slices"] = [
            compare(geq, q, truth, experiment="E3 on E7 (Q>=q)")
            for q in (q_min, q_mid, q_max)
        ]
    tol2_file = run_root / "exploration_tol002.txt"
    if tol2_file.exists():
        fine = rp.Exploration.load(Path(tol2_file.read_text().strip()))
        out["E8_tol002"] = [
            compare(fine, q_min, truth, pi=pi, experiment="E8 tol 0.02")
            for pi in (1.5, 2.0, 0.5, 0.25)
        ]
        out["E9_tol002"] = [
            compare(fine, q_min, truth, kappa=k, experiment="E9 tol 0.02")
            for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4)
        ]

    # E12: all comparisons with a truth
    rows = [
        r
        for key in (
            "E3",
            "E5",
            "E6",
            "xi_scan",
            "xi_low",
            "E7",
            "E7_pi_kappa",
            "E8",
            "E9",
            "E10",
            "E8_tol002",
            "E9_tol002",
        )
        for r in out.get(key, [])
        if r.get("truth") is not None
    ]
    out["E12"] = {
        "n": len(rows),
        "exact_flag_violations": [
            r for r in rows if r["exact_flag"] and not r["truth_in_bounds"]
        ],
        "S_off_violations": [
            r for r in rows if r["exact_flag"] and not r["truth_S_off_in_range"]
        ],
        "UB_below_truth": [r for r in rows if r["UB"] < r["truth"] - r["delta"]],
        "rule3_unsound": [r for r in rows if not r["rule3_sound"]],
        "failed": [r for r in rows if not r["pass"]],
    }

    # plots
    out["lower_edge"] = plot_lower_edge(
        exploration, truth, q_min, FIGS / "lower_edge_qmin.png"
    )
    out["xi_table"] = plot_xi(
        exploration,
        truth,
        [("Q_min", q_min), ("Q_max", q_max)],
        FIGS / "offshore_vs_xi.png",
        f"Offshore capacity vs. markup ξ (ε = {exploration.cap.epsilon:.3f}, achieved tol = {exploration.tolerance:.3f})",
    )
    out["kappa_table"], out["kappa_star_region"], out["S_dac_parity"] = plot_kappa(
        exploration, truth, q_min, FIGS / "dac_cost_scan_qmin.png"
    )
    t9 = [r for r in out["E9"] if r.get("truth") is not None]
    base = truth_row(truth, q_min)
    if base is not None and t9:
        s0 = base["S_on"] + base["S_off"]
        over = [
            r["kappa"] for r in t9 if r["truth_S_on"] + r["truth_S_off"] > 1.01 * s0
        ]
        out["kappa_star_truth"] = max(over) if over else None
        out["S_dac_truth_parity"] = s0

    (run_root / "analysis.json").write_text(json.dumps(out, indent=1, default=to_json))
    write_table(out, FIGS / "results_table.md")
    print(
        json.dumps(
            {
                k: out[k]
                for k in ("tolerance", "epsilon", "n_points", "n_cuts", "delta_cost")
            },
            default=to_json,
        )
    )
    for key in (
        "E3",
        "E5",
        "E6",
        "xi_scan",
        "xi_low",
        "E7",
        "E7_pi_kappa",
        "E7_geq",
        "E7_geq_slices",
        "E8",
        "E9",
        "E10",
        "E8_tol002",
        "E9_tol002",
    ):
        for r in out.get(key, []):
            print(
                f"{key:8s} q={r['q'] / 1e6:.3f} xi={r['xi']} pi={r['pi']} k={r['kappa']} "
                f"LB={r['LB'] / 1e6:.2f} UB={r['UB'] / 1e6:.2f} truth={(r['truth'] or 0) / 1e6:.2f} d={r['delta'] / 1e6:.2f} "
                f"Soff_in={r['S_off_inner'] / 1e3:.0f}k Soff_t={(r.get('truth_S_off') or 0) / 1e3:.0f}k "
                f"bind={r['cap_binding']} r1={r['rule1']} exact={r['exact_flag']} actual={r.get('actually_exact')} pass={r.get('pass')}"
            )
    print(
        "E12",
        {k: (len(v) if isinstance(v, list) else v) for k, v in out["E12"].items()},
    )


if __name__ == "__main__":
    main()
