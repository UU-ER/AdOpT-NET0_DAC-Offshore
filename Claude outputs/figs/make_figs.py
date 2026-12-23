import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

OUT = Path(__file__).parent  # the figures are saved next to this script

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
REGION = "#d6e6f9"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#bbbbbb",
    "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "legend.frameon": False, "savefig.dpi": 160, "lines.linewidth": 2,
})
def note(fig):
    fig.text(0.995, 0.005, "Illustrative numbers, not model results", ha="right", va="bottom",
             fontsize=8, color=INK2, style="italic")

# ---------------- Fig 1: toy example, cost lines in xi
xi = np.linspace(0.6, 1.6, 201)
designs = {"A: all onshore": (4.00, 0.00, BLUE), "B: half offshore": (3.85, 0.50, ORANGE),
           "C: all offshore": (3.80, 1.00, AQUA)}
fig, ax = plt.subplots(figsize=(7.2, 4.2))
costs = []
for name, (c, k, col) in designs.items():
    y = c + (xi - 1) * k
    costs.append(y)
    ax.plot(xi, y, color=col, lw=2)
    ax.text(1.61, y[-1], name, color=INK, va="center", fontsize=9)
env = np.min(costs, axis=0)
ax.plot(xi, env, color=INK, lw=4, alpha=0.18, solid_capstyle="round", zorder=0)
for x0, lab, ha in [(1.1, "C → B at ξ = 1.1 ", "right"), (1.3, " B → A at ξ = 1.3", "left")]:
    ax.axvline(x0, color=INK2, lw=1, ls=(0, (3, 3)))
    ax.text(x0, 3.53, lab, ha=ha, va="bottom", fontsize=8.5, color=INK2)
ax.axvline(1.0, color=INK2, lw=1)
ax.text(1.0, 4.38, "parity", ha="center", fontsize=8.5, color=INK2)
ax.set_xlim(0.6, 1.6); ax.set_ylim(3.5, 4.45)
ax.set_xlabel("Offshore markup ξ  (offshore cost / onshore cost)")
ax.set_ylabel("System cost after re-pricing (bn €/yr)")
ax.set_title("Each design is a straight line in ξ; the optimum is the lower envelope (grey)",
             loc="left", fontsize=10.5, color=INK)
fig.subplots_adjust(right=0.8, bottom=0.14)
note(fig); fig.savefig(OUT / "fig1_cost_lines.png"); plt.close(fig)

# ---------------- stylised lower edge C1(x): piecewise linear (LP)
a = 0.10                       # bn€/yr per Mt offshore capacity (K_mark = a x)
bp = np.array([0, 2, 4, 6, 8, 10, 12, 13.0])
slopes = np.array([-0.05, -0.03, -0.01, 0.005, 0.015, 0.03, 0.05])
C1 = np.concatenate([[4.00], 4.00 + np.cumsum(slopes * np.diff(bp))])
def edge(x): return np.interp(x, bp, C1)
xs = np.linspace(0, 13, 521)
def opt_x(xival):
    y = edge(xs) + (xival - 1) * a * xs
    return xs[np.argmin(y)], y
XMAX, XSTAR = 13.0, 6.0

# ---------------- Fig 2: what we read off
fig, axs = plt.subplots(1, 3, figsize=(13, 4.2))
ax = axs[0]
cap = 4.05
ax.fill_between(xs, edge(xs), cap, color=REGION, lw=0)
ax.plot(xs, edge(xs), color=BLUE)
ax.axhline(cap, color=INK2, lw=1, ls=(0, (4, 3)))
ax.text(0.2, cap + 0.008, "cost cap", fontsize=8.5, color=INK2)
ax.text(6.5, 3.99, "near-optimal\nregion", fontsize=9, color=INK, ha="center")
for x0, lab, dy in [(0, "d_on", 0.012), (XSTAR, "parity optimum x*", -0.03), (XMAX, "d_offmax", 0.012)]:
    ax.plot(x0, edge(x0), "o", ms=8, color=BLUE, mec="white", mew=2, zorder=5)
    ax.text(x0 + (0.3 if x0 < 12 else -0.3), edge(x0) + dy, lab, fontsize=8.5,
            ha="left" if x0 < 12 else "right", color=INK)
ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
ax.set_ylabel("System cost at parity (bn €/yr)")
ax.set_title("a) Lower edge C₁(x) of the region", loc="left", fontsize=10.5)
ax.set_ylim(3.78, 4.08)

ax = axs[1]
for xv, col in [(0.6, AQUA), (1.0, BLUE), (1.4, ORANGE)]:
    xo, y = opt_x(xv)
    ax.plot(xs, y, color=col)
    ax.plot(xo, y.min(), "o", ms=8, color=col, mec="white", mew=2, zorder=5)
    ax.text(13.2, y[-1], f"ξ = {xv}", fontsize=9, va="center", color=INK)
ax.set_xlim(0, 15)
ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
ax.set_ylabel("Re-priced cost C₁(x) + (ξ−1)·K_mark(x)")
ax.set_title("b) Re-priced edge; dot = optimum", loc="left", fontsize=10.5)

ax = axs[2]
xig = np.linspace(0.3, 1.8, 601)
xo_list, lo_list, hi_list = [], [], []
for v in xig:
    xo, y = opt_x(v)
    ok = xs[y <= y.min() + 0.01]
    xo_list.append(xo); lo_list.append(ok.min()); hi_list.append(ok.max())
ax.fill_between(xig, lo_list, hi_list, color=REGION, lw=0, step="mid")
ax.plot(xig, xo_list, color=BLUE, drawstyle="steps-mid")
for v, lab in [(1.5, "ξ_first"), (0.5, "ξ_sat")]:
    ax.axvline(v, color=INK2, lw=1, ls=(0, (3, 3)))
    ax.text(v, 14.4, lab, ha="center", fontsize=9, color=INK2)
ax.axvline(1.0, color=INK2, lw=1)
ax.text(1.0, 14.4, "parity", ha="center", fontsize=9, color=INK2)
ax.text(1.32, 8.5, "shaded: designs within\n0.01 bn €/yr of optimum", fontsize=8.5, color=INK2)
ax.set_ylim(-0.5, 15.3)
ax.set_xlabel("Offshore markup ξ")
ax.set_ylabel("Optimal offshore capacity (Mt CO₂/yr)")
ax.set_title("c) Offshore capacity against markup", loc="left", fontsize=10.5)
fig.tight_layout(rect=(0, 0.03, 1, 1))
note(fig); fig.savefig(OUT / "fig2_read_off.png"); plt.close(fig)

# ---------------- Fig 3: rule 1 for xi < 1 (d_offmax in / out of the region)
slopes3 = np.array([-0.05, -0.03, -0.01, 0.01, 0.03, 0.06, 0.08])
C13 = np.concatenate([[4.00], 4.00 + np.cumsum(slopes3 * np.diff(bp))])
def edge3(x): return np.interp(x, bp, C13)
fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
for ax, cap, title, ok in [(axs[0], 4.15, "a) Wide ε: d_on and d_offmax inside → exact for all ξ", True),
                           (axs[1], 4.04, "b) Narrow ε: d_offmax outside → conservative for small ξ", False)]:
    inside = edge3(xs) <= cap
    ax.fill_between(xs, edge3(xs), cap, where=inside, color=REGION, lw=0)
    ax.plot(xs, edge3(xs), color=BLUE, label="feasible lower edge")
    ax.axhline(cap, color=INK2, lw=1, ls=(0, (4, 3)))
    ax.text(6, cap + 0.006, "cost cap", fontsize=8.5, color=INK2, ha="center")
    ax.plot(0, edge3(0), "o", ms=9, color=BLUE, mec="white", mew=2, zorder=5)
    ax.text(0.3, edge3(0) + 0.01, "d_on", fontsize=9, color=INK)
    ax.plot(XMAX, edge3(XMAX), "o", ms=9, color=BLUE if ok else ORANGE, mec="white", mew=2, zorder=5)
    ax.text(XMAX - 0.3, edge3(XMAX) + 0.012, "d_offmax" + ("" if ok else " (outside)"),
            ha="right", fontsize=9, color=INK)
    if not ok:
        xcut = xs[inside].max()
        ax.plot(xcut, cap, "o", ms=8, color=INK2, mec="white", mew=2, zorder=5)
        ax.annotate("for ξ < 0.2 the region's best design\nsits on the cap (x ≈ %.2f), while the\ntrue optimum is x = 13: rule 3 flags it" % xcut,
                    xy=(xcut, cap), xytext=(3.0, 3.93), fontsize=8.5, color=INK,
                    arrowprops=dict(arrowstyle="-", color=INK2, lw=1))
    ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
    ax.set_title(title, loc="left", fontsize=10.5)
axs[0].set_ylabel("System cost at parity (bn €/yr)")
axs[0].set_ylim(3.78, 4.18)
fig.tight_layout(rect=(0, 0.03, 1, 1))
note(fig); fig.savefig(OUT / "fig3_rule1_offmax.png"); plt.close(fig)

# ---------------- Fig 4: rising cost cap over targets
Q = np.linspace(5, 25, 200)
dC = 0.30 * Q + 0.006 * Q**2
L = dC[0] + (dC[-1] - dC[0]) * (Q - Q[0]) / (Q[-1] - Q[0])
eps = 0.15
fig, ax = plt.subplots(figsize=(7.2, 4.2))
ax.fill_between(Q, dC, (1 + eps) * L, color=REGION, lw=0)
ax.plot(Q, dC, color=BLUE)
ax.plot(Q, L, color=INK2, lw=1.2, ls=(0, (4, 3)))
ax.plot(Q, (1 + eps) * L, color=ORANGE)
ax.text(19.5, 7.0, "ΔC*(Q), optimum", fontsize=9, color=INK, ha="left")
ax.annotate("L(Q), straight line", xy=(17, np.interp(17, Q, L)), xytext=(10.5, 8.6), fontsize=9, color=INK,
            arrowprops=dict(arrowstyle="-", color=INK2, lw=1))
ax.text(25.3, (1 + eps) * L[-1], "cap (1+ε)·L(Q)", fontsize=9, va="center", color=INK)
ax.text(8.5, 4.9, "near-optimal\nregion", ha="center", fontsize=9, color=INK)
ax.set_xlim(5, 25)
ax.set_xlabel("Negative emissions Q (Mt CO₂/yr)")
ax.set_ylabel("DAC-related cost above C_ref (bn €/yr)")
ax.set_title("A linear cap above the convex optimum: every target gets a window ≥ ε",
             loc="left", fontsize=10.5)
fig.subplots_adjust(right=0.78, bottom=0.14)
note(fig); fig.savefig(OUT / "fig5_cost_cap.png"); plt.close(fig)

# ---------------- Fig 5: DAC cost and curtailment
k = np.linspace(0.3, 1.0, 300)
kstar, kvalid = 0.65, 0.55
over = np.where(k >= kstar, 1.0, 1.0 + 1.6 * np.clip(kstar - k, 0, None) ** 1.2)
curt = np.where(k >= kstar, 100.0, 100.0 - 75 * (np.clip(kstar - k, 0, None) / (kstar - 0.3)) ** 0.8)
fig, axs = plt.subplots(1, 2, figsize=(11, 4.0))
for ax, y, ylab, ttl in [(axs[0], over, "DAC capacity / baseload minimum", "a) DAC oversizing"),
                         (axs[1], curt, "Curtailment (% of κ = 1 value)", "b) System curtailment")]:
    ax.axvspan(0.3, kvalid, color="#f2f2f2", lw=0)
    ax.plot(k, y, color=BLUE)
    ax.axvline(kstar, color=INK2, lw=1, ls=(0, (3, 3)))
    ax.text(kstar + 0.01, ax.get_ylim()[1] if False else (y.max() * 0.995), "κ*", fontsize=9, color=INK2, va="top")
    ax.set_xlabel("DAC cost factor κ  (1 = baseline DAC cost)")
    ax.set_ylabel(ylab)
    ax.set_title(ttl, loc="left", fontsize=10.5)
    ax.set_xlim(0.3, 1.0)
axs[0].text(0.425, 1.05, "cost cap binds:\nuse direct runs", ha="center", fontsize=8.5, color=INK2)
axs[0].text(0.8, 1.25, "exact from the region\n(rule 3 holds)", ha="center", fontsize=8.5, color=INK2)
fig.tight_layout(rect=(0, 0.03, 1, 1))
note(fig); fig.savefig(OUT / "fig4_dac_cost.png"); plt.close(fig)
print("ok", C1)
