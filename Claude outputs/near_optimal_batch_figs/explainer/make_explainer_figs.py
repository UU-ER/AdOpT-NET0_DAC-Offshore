"""Figures for near_optimal_repricing_explained.md.

Numbers come from dac_offshore/results/near_optimal_repricing/Run_1 (analysis.json, references.json).
Run from the repository root:  python "Claude outputs/near_optimal_repricing_figs/explainer/make_explainer_figs.py"
"""
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

RUN = Path("dac_offshore/results/near_optimal_repricing/Run_1")
OUT = Path(__file__).parent

INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
BLUE, ORANGE, AQUA, RED = "#2a78d6", "#eb6834", "#1baf7a", "#e34948"
BLUE_RAMP = ["#104281", "#2a78d6", "#86b6ef"]

plt.rcParams.update({
    "figure.facecolor": SURF, "axes.facecolor": SURF, "savefig.facecolor": SURF,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False,
    "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "legend.frameon": False, "lines.linewidth": 2,
})

an = json.loads((RUN / "analysis.json").read_text())
refs = json.loads((RUN / "references.json").read_text())
A = 841.172889  # EUR/yr per t/yr = M EUR/yr per Mt/yr

# Lower edge at Q_min from direct runs with S_off fixed (ground truth)
c1 = an["E11"]["truth"]["C1"]
X = np.array([float(k) for k in c1]) / 1e6           # Mt/yr
C = np.array(list(c1.values())) / 1e6                 # M EUR/yr
order = np.argsort(X)
X, C = X[order], C[order]
CAP_QMIN = (an["cap"]["C_ref"] + (1 + an["E7_epsilon"]) * an["cap"]["dC_min"]) / 1e6


# ---------------------------------------------------------------- fig 1: tilting the lower edge
def fig_tilt():
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    cases = [(0.2, BLUE_RAMP[0]), (0.6, BLUE_RAMP[1]), (1.0, INK2), (1.1, "#f0a07f"), (1.3, ORANGE)]
    for xi, col in cases:
        y = C + (xi - 1) * A * X - C[0]
        ax.plot(X, y, color=col, lw=2, ls="--" if xi == 1.0 else "-")
        i = int(np.argmin(y))
        ax.plot(X[i], y[i], "o", ms=8, color=col, mec=SURF, mew=2, zorder=5)
        ax.annotate(f"ξ = {xi}", (X[-1], y[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", color=INK, fontsize=9)
    ax.axhline(0, color=INK2, lw=0.8)
    ax.set_xlim(0, 1.36)
    ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
    ax.set_ylabel("Cost relative to all-onshore (M€/yr)")
    ax.set_title("Re-pricing tilts the lower edge C₁(x); the optimum (dot) moves")
    ax.text(0.01, 0.97, "Q_min = 0.465 Mt/yr, direct runs with S_off fixed, small model",
            transform=ax.transAxes, color=INK2, fontsize=8, va="top")
    fig.tight_layout()
    fig.savefig(OUT / "fig_tilt.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- fig 2: rule 3 picture (real numbers)
def fig_rule3():
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.3), sharey=True)
    xs = np.linspace(0, 1.2, 400)
    edge = np.interp(xs, X, C)
    top = 5.25e3
    for ax, xi in zip(axes, (1.3, 0.2)):
        inside = edge <= CAP_QMIN
        ax.fill_between(xs, edge, top, color="#cde2fb", alpha=0.45, lw=0, label="feasible, above the cap")
        ax.fill_between(xs, edge, CAP_QMIN, where=inside, color=BLUE, alpha=0.35, lw=0,
                        label="near-optimal region")
        ax.plot(xs, edge, color=BLUE, lw=2)
        ax.axhline(CAP_QMIN, color=INK2, ls="--", lw=1.2)
        ax.text(0.01, CAP_QMIN + 8, "cost cap at Q_min (ε = 0.286)", color=INK2, fontsize=8)

        s = (1 - xi) * A  # iso-cost lines in the parity plane: C = const + (1 - xi) A x
        val_all = edge - s * xs
        i_all = int(np.argmin(val_all))
        val_reg = np.where(inside, val_all, np.inf)
        i_reg = int(np.argmin(val_reg))
        line_x = np.array([0, 1.2])
        ax.plot(line_x, val_all[i_all] + s * line_x, color=ORANGE, lw=1.6)
        ax.plot(xs[i_all], edge[i_all], "o", ms=9, color=ORANGE, mec=SURF, mew=2, zorder=6,
                label="true optimum (direct)")
        if i_reg != i_all:
            ax.plot(line_x, val_reg[i_reg] + s * line_x, color=RED, lw=1.6, ls=":")
            ax.plot(xs[i_reg], edge[i_reg], "s", ms=8, color=RED, mec=SURF, mew=2, zorder=6,
                    label="best design in the region")
            ax.annotate("cap binding\n→ flagged conservative", (xs[i_reg], edge[i_reg]),
                        xytext=(-115, 35), textcoords="offset points", color=INK, fontsize=9,
                        arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
            note = (f"re-priced cost = intercept at x = 0\n"
                    f"region: {val_reg[i_reg]:.0f}   truth: {val_all[i_all]:.0f} M€/yr")
        else:
            ax.annotate("cap not binding\n→ exact", (xs[i_all], edge[i_all]), xytext=(25, 60),
                        textcoords="offset points", color=INK, fontsize=9,
                        arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
            note = f"re-priced cost = intercept at x = 0\nregion = truth = {val_all[i_all]:.0f} M€/yr"
        ax.text(0.98, 0.04, note, transform=ax.transAxes, ha="right", fontsize=8, color=INK2)
        ax.set_title(f"ξ = {xi}: offshore {'30 % dearer' if xi > 1 else '80 % cheaper'}")
        ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
        ax.set_xlim(0, 1.2)
        ax.set_ylim(4.2e3, top)
    axes[0].set_ylabel("System cost at parity prices C(d) (M€/yr)")
    h, l = axes[1].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=4, fontsize=9, bbox_to_anchor=(0.5, -0.01))
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(OUT / "fig_rule3.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- fig 3: gaps vs epsilon
def fig_gaps():
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    labels = ["Q_min\n0.47 Mt", "Q_mid\n1.16 Mt", "Q_max\n1.86 Mt"]
    pos = np.arange(3)
    c_ref = refs["C_ref"]
    g_on, g_off = [], []
    for r in refs["references"]:
        dc = r["C_star"] - c_ref
        g_on.append((r["C_on"] - r["C_star"]) / dc)
        g_off.append((r["C_offmax"] - r["C_star"]) / dc)
    for e, lab, col in ((1.4306, "ε = 1.43 (spec rule, from d_offmax)", INK2), (0.2861, "ε = 0.286 (E7)", INK2)):
        ax.axhline(e, color=col, ls="--" if e > 1 else ":", lw=1.2)
        ax.text(2.45, e, lab, va="bottom", ha="right", fontsize=8, color=INK2)
    ax.plot(pos - 0.08, g_on, "o", ms=9, color=BLUE, mec=SURF, mew=2, label="d_on: all onshore (needed for ξ > 1)")
    off_plot = [g if g > 1e-6 else np.nan for g in g_off]
    ax.plot(pos + 0.08, off_plot, "s", ms=9, color=ORANGE, mec=SURF, mew=2,
            label="d_offmax: most offshore (needed for ξ < 1)")
    for p, g in zip(pos, g_on):
        ax.annotate(f"{g:.3f}", (p - 0.08, g), xytext=(-8, 0), textcoords="offset points", ha="right",
                    va="center", fontsize=8, color=INK)
    for p, g in zip(pos, g_off):
        if g > 1e-6:
            ax.annotate(f"{g:.3f}", (p + 0.08, g), xytext=(8, 0), textcoords="offset points",
                        va="center", fontsize=8, color=INK)
        else:
            ax.text(p + 0.08, 0.012, "0 (optimum is\nalready max offshore)", ha="left", fontsize=7.5, color=INK2)
    ax.set_yscale("log")
    ax.set_ylim(0.01, 3)
    ax.set_xticks(pos, labels)
    ax.set_xlim(-0.4, 2.5)
    ax.set_ylabel("Extra cost over the optimum, (C − C*)/ΔC*")
    ax.set_title("How far the extreme designs sit above the optimum")
    ax.legend(loc="upper right", fontsize=8.5, bbox_to_anchor=(1.0, 0.86))
    fig.tight_layout()
    fig.savefig(OUT / "fig_gaps.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- fig 4: inner / outer schematic
def fig_oracle():
    fig, ax = plt.subplots(figsize=(6.2, 4.4))
    t = np.linspace(0, 2 * np.pi, 400)
    rx, ry = 1.0 + 0.12 * np.cos(3 * t), 0.7 + 0.05 * np.sin(2 * t)
    bx, by = rx * np.cos(t), ry * np.sin(t)
    ax.fill(bx, by, color=BLUE, alpha=0.18, lw=0, label="true near-optimal region")
    ax.plot(bx, by, color=BLUE, lw=1)
    k = np.array([10, 60, 120, 170, 215, 265, 320, 370])
    px, py = bx[k], by[k]
    ax.fill(px, py, facecolor="none", edgecolor=BLUE, lw=2, label="inner approximation (designs found)")
    ax.plot(px, py, "o", ms=7, color=BLUE, mec=SURF, mew=1.5)
    # outer: tangent lines at the found points
    ang = t[k]
    nx = np.gradient(by)[k]
    ny = -np.gradient(bx)[k]
    nrm = np.hypot(nx, ny)
    nx, ny = nx / nrm, ny / nrm
    verts = []
    for i in range(len(k)):
        j = (i + 1) % len(k)
        M = np.array([[nx[i], ny[i]], [nx[j], ny[j]]])
        b = np.array([nx[i] * px[i] + ny[i] * py[i], nx[j] * px[j] + ny[j] * py[j]])
        verts.append(np.linalg.solve(M, b))
    verts = np.array(verts + [verts[0]])
    ax.plot(verts[:, 0], verts[:, 1], color=ORANGE, lw=1.6, ls="--", label="outer approximation (cuts)")
    # a re-priced objective direction
    w = np.array([0.55, 1.0])
    w = w / np.linalg.norm(w)
    vin = (px * w[0] + py * w[1]).min()
    vout = (verts[:-1, 0] * w[0] + verts[:-1, 1] * w[1]).min()
    for v, col, lab, end in ((vin, BLUE, "UB (best design found)", 0.06), (vout, ORANGE, "LB (best point of the cuts)", -0.06)):
        d = np.array([-w[1], w[0]])
        p0 = v * w
        seg = np.array([p0 - 0.9 * d, p0 + 0.9 * d])
        ax.plot(seg[:, 0], seg[:, 1], color=col, lw=1.2)
        q = p0 - 0.95 * d
        ax.text(q[0], q[1] + end, lab, color=col, fontsize=8.5, fontweight="bold",
                ha="left", va="bottom" if end > 0 else "top")
    ax.annotate("", xy=-0.35 * w + np.array([1.25, -0.1]), xytext=np.array([1.25, -0.1]),
                arrowprops=dict(arrowstyle="->", color=INK2, lw=1.2))
    ax.text(1.27, -0.3, "cheaper\n(re-priced)", fontsize=8, color=INK2)
    ax.set_aspect("equal")
    ax.set_xlim(-1.7, 1.75)
    ax.set_ylim(-1.5, 1.1)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.grid(False)
    ax.set_xlabel("exploration axis 1 (e.g. offshore capacity)")
    ax.set_ylabel("exploration axis 2 (e.g. cost)")
    ax.set_title("Schematic: inner and outer approximation")
    ax.legend(loc="upper left", fontsize=8, bbox_to_anchor=(0.0, 1.02))
    fig.tight_layout()
    fig.savefig(OUT / "fig_oracle.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- fig 5: bound width, one target vs a range
def fig_delta():
    """delta = tol x range(cost). One target: range = eps * dC*(Q). Range of targets: from the runs."""
    tol = 0.05
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    labels = ["Q_min\n0.47 Mt", "Q_mid\n1.16 Mt", "Q_max\n1.86 Mt"]
    pos = np.arange(3)
    c_ref = refs["C_ref"]
    quarter, d_on, d_both = [], [], []
    for r in refs["references"]:
        dc = r["C_star"] - c_ref
        g_on = (r["C_on"] - r["C_star"]) / dc
        g_off = max((r["C_offmax"] - r["C_star"]) / dc, 0.0)
        quarter.append((r["C_on"] - r["C_star"]) / 4e6)
        d_on.append(tol * 1.5 * g_on * dc / 1e6)
        d_both.append(tol * 1.5 * max(g_on, g_off) * dc / 1e6)
    for v, lab, ls in ((an["delta_cost"] / 1e6, "range of targets, ε = 1.43 (main run)", "--"),
                       (an["E7"][0]["delta_cost"] / 1e6, "range of targets, ε = 0.286 (E7)", ":")):
        ax.axhline(v, color=INK2, ls=ls, lw=1.2)
        ax.text(2.45, v, f"{lab}: {v:.0f}", va="bottom", ha="right", fontsize=8, color=INK2)
    ax.plot(pos, quarter, "_", ms=26, mew=2.5, color=INK, label="¼ of the onshore/offshore gap (needed)")
    ax.plot(pos - 0.08, d_on, "o", ms=9, color=BLUE, mec=SURF, mew=2,
            label="one target, ε = 1.5 × all-onshore gap")
    ax.plot(pos + 0.08, d_both, "s", ms=9, color=ORANGE, mec=SURF, mew=2,
            label="one target, ε also covers d_offmax")
    for p, v in zip(pos, d_on):
        ax.annotate(f"{v:.1f}", (p - 0.08, v), xytext=(-8, 0), textcoords="offset points",
                    ha="right", va="center", fontsize=8, color=INK)
    for p, v in zip(pos, d_both):
        ax.annotate(f"{v:.1f}", (p + 0.08, v), xytext=(8, 0), textcoords="offset points",
                    va="center", fontsize=8, color=INK)
    ax.set_yscale("log")
    ax.set_ylim(1, 2000)
    ax.set_xticks(pos, labels)
    ax.set_xlim(-0.4, 2.5)
    ax.set_ylabel("Bound width δ = tol × cost range (M€/yr)")
    batch_path = RUN / "analysis_batch.json"
    if batch_path.exists():
        batch = json.loads(batch_path.read_text())["targets"]
        got = [batch[k]["delta_cost"] / 1e6 for k in ("Q_min", "Q_mid", "Q_max")]
        ax.plot(pos + 0.24, got, "D", ms=8, color=AQUA, mec=SURF, mew=2,
                label="one target, batch runs (certified tol)")
        for p, v in zip(pos, got):
            ax.annotate(f"{v:.1f}", (p + 0.24, v), xytext=(8, 0), textcoords="offset points",
                        va="center", fontsize=8, color=INK)
    ax.set_title("Exploring one target at a time shrinks the bounds 10–100×")
    ax.text(0.01, 0.02, "tol = 0.05; circles and squares predicted from the references, diamonds achieved",
            transform=ax.transAxes, fontsize=8, color=INK2)
    ax.legend(loc="upper center", fontsize=8.5, bbox_to_anchor=(0.5, -0.17), ncol=2)
    fig.set_size_inches(7.2, 5.0)
    fig.tight_layout()
    fig.savefig(OUT / "fig_delta.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- fig 6: ORACLE step vs batch step
def fig_two_methods():
    t = np.linspace(0, 2 * np.pi, 600)
    rx, ry = 1.0 + 0.12 * np.cos(3 * t), 0.7 + 0.05 * np.sin(2 * t)
    bx, by = rx * np.cos(t), ry * np.sin(t)
    k = np.array([20, 130, 260, 380, 470, 560])
    px, py = bx[k], by[k]
    nx, ny = np.gradient(by)[k], -np.gradient(bx)[k]
    nrm = np.hypot(nx, ny)
    nx, ny = nx / nrm, ny / nrm
    verts = []
    for i in range(len(k)):
        j = (i + 1) % len(k)
        M = np.array([[nx[i], ny[i]], [nx[j], ny[j]]])
        rhs = np.array([nx[i] * px[i] + ny[i] * py[i], nx[j] * px[j] + ny[j] * py[j]])
        verts.append(np.linalg.solve(M, rhs))
    verts = np.array(verts)

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4))
    for ax in axes:
        ax.fill(bx, by, color=BLUE, alpha=0.15, lw=0)
        ax.plot(bx, by, color=BLUE, lw=1)
        ax.fill(px, py, facecolor="none", edgecolor=BLUE, lw=1.8)
        ax.plot(px, py, "o", ms=6, color=BLUE, mec=SURF, mew=1.5)
        closed = np.vstack([verts, verts[:1]])
        ax.plot(closed[:, 0], closed[:, 1], color=ORANGE, lw=1.4, ls="--")
        ax.set_aspect("equal")
        ax.set_xlim(-1.75, 1.75)
        ax.set_ylim(-1.25, 1.25)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.grid(False)

    # (a) ORACLE: farthest outer vertex, nearest region point, cut from the duals
    ax = axes[0]
    dist = [np.min(np.hypot(bx - v[0], by - v[1])) for v in verts]
    v = verts[int(np.argmax(dist))]
    i_near = int(np.argmin(np.hypot(bx - v[0], by - v[1])))
    near = np.array([bx[i_near], by[i_near]])
    ax.plot(*v, "X", ms=10, color=RED, zorder=6)
    ax.plot([v[0], near[0]], [v[1], near[1]], color=RED, lw=1.2, ls=":")
    ax.plot(*near, "o", ms=7, color=RED, mec=SURF, mew=1.5, zorder=6)
    n = (v - near) / np.linalg.norm(v - near)
    d = np.array([-n[1], n[0]])
    seg = np.array([near - 0.7 * d, near + 0.7 * d])
    ax.plot(seg[:, 0], seg[:, 1], color=RED, lw=2)
    ax.annotate("1. worst outer corner\n(max-min MIP)", v, xytext=(10, 18), textcoords="offset points",
                fontsize=8, color=INK)
    ax.annotate("2. nearest design\n3. cut from its duals", near, xytext=(40, -75), textcoords="offset points",
                fontsize=8, color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
    ax.set_title("ORACLE: one hard question per iteration")
    ax.text(0.02, 0.02, "needs exact duals; one solve after another", transform=ax.transAxes, fontsize=8, color=INK2)

    # (b) batch: k directions, the furthest design in each, a tangent cut at each
    ax = axes[1]
    for ang in np.deg2rad([25, 115, 205, 300]):
        w = np.array([np.cos(ang), np.sin(ang)])
        i_sup = int(np.argmax(bx * w[0] + by * w[1]))
        s = np.array([bx[i_sup], by[i_sup]])
        ax.annotate("", xy=s + 0.35 * w, xytext=s, arrowprops=dict(arrowstyle="->", color=AQUA, lw=1.6))
        dd = np.array([-w[1], w[0]])
        seg = np.array([s - 0.6 * dd, s + 0.6 * dd])
        ax.plot(seg[:, 0], seg[:, 1], color=AQUA, lw=2)
        ax.plot(*s, "o", ms=7, color=AQUA, mec=SURF, mew=1.5, zorder=6)
    ax.set_title("Batch ORACLE: k easy questions per iteration")
    ax.text(0.02, 0.02, "furthest design in direction w: primal values only;\nthe k solves run in parallel",
            transform=ax.transAxes, fontsize=8, color=INK2)
    fig.tight_layout()
    fig.savefig(OUT / "fig_two_methods.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    fig_two_methods()
    fig_delta()
    fig_tilt()
    fig_rule3()
    fig_gaps()
    fig_oracle()
    print("written to", OUT)
