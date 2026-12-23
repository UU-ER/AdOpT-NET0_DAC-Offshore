"""
Plots of re-priced explorations (used by the analysis scripts
main_dac_offshore_repricing_analysis*.py): the lower edge C1(x), offshore capacity
against the markup xi, and the DAC cost scan, each with the direct runs.
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import repricing as rp

XI_GRID = np.round(np.arange(0.2, 2.0001, 0.02), 4)
KAPPA_GRID = np.round(np.arange(0.2, 1.0001, 0.02), 4)
BAND_MARGIN = 10e6  # EUR/yr: near-optimal band of the plots (about 2 % of dC* at Q_min)

BLUE, ORANGE, AQUA, RED = "#257de0", "#f47230", "#00b894", "#d63031"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
REGION = "#d6e6f9"


def set_style():
    """
    Matplotlib style of the analysis plots
    """
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.edgecolor": "#bbbbbb",
            "axes.labelcolor": INK,
            "xtick.color": INK2,
            "ytick.color": INK2,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "legend.frameon": False,
            "savefig.dpi": 160,
            "lines.linewidth": 2,
        }
    )


def plot_lower_edge(exploration, truth, q, path):
    xmax = exploration.info["hi"][exploration.index["S_off"]]
    xs = np.linspace(0, xmax, 61)
    edge = rp.lower_edge(exploration, q, xs)
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    ax.fill_between(
        edge["x"] / 1e6,
        edge["C1_outer"] / 1e9,
        edge["C1_inner"] / 1e9,
        color=REGION,
        lw=0,
    )
    ax.plot(
        edge["x"] / 1e6, edge["C1_inner"] / 1e9, color=BLUE, label="inner (upper bound)"
    )
    ax.plot(
        edge["x"] / 1e6,
        edge["C1_outer"] / 1e9,
        color=BLUE,
        ls=(0, (3, 2)),
        lw=1.2,
        label="outer (lower bound)",
    )
    cap = exploration.cap.cap(q)
    ax.axhline(cap / 1e9, color=INK2, lw=1, ls=(0, (4, 3)))
    ax.text(
        0.01, cap / 1e9, " cost cap at Q_min", va="bottom", fontsize=8.5, color=INK2
    )
    t = (
        truth[(truth["tag"] == "E11_edge") & (truth["termination"] == "optimal")]
        if not truth.empty
        else []
    )
    if len(t):
        x = t["fix"].apply(lambda f: f["S_off"])
        ax.plot(
            x / 1e6,
            t["npv"] / 1e9,
            "o",
            ms=6,
            color=ORANGE,
            mec="white",
            mew=1.5,
            label="direct runs, S_off fixed",
            zorder=5,
        )
    ax.set_xlabel("Offshore DAC capacity x (Mt CO₂/yr)")
    ax.set_ylabel("System cost at parity (bn €/yr)")
    ax.set_title(
        f"Lower edge C₁(x) at Q_min = {q / 1e6:.3f} Mt/yr (small model, ε = {exploration.cap.epsilon:.3f})",
        loc="left",
        fontsize=10.5,
    )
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
        ax.fill_between(
            df["xi"],
            df["S_off_range_lo"].astype(float) / 1e6,
            df["S_off_range_hi"].astype(float) / 1e6,
            color=REGION,
            lw=0,
            step="mid",
            label="designs within 10 M€/yr of the optimum (inner)",
        )
        exact = df["exact_flag"].values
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
        if not truth.empty:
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
        ax.set_title(f"{label}: Q = {q / 1e6:.3f} Mt/yr", loc="left", fontsize=10.5)
    axs[0][0].legend(fontsize=8, loc="upper right")
    fig.suptitle(title, x=0.01, ha="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return tables


def plot_kappa(exploration, truth, q, path):
    df, kappa_star, s_base = rp.dac_cost_scan(
        exploration, q, KAPPA_GRID, margin=BAND_MARGIN
    )
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    exact = df["exact_flag"].values
    for ax, col, lab in [
        (axs[0], "S_dac", "DAC capacity S_on + S_off (Mt/yr)"),
        (axs[1], "Cu", "Curtailment (TWh/yr)"),
    ]:
        scale = 1e6
        y = df[col].values / scale
        ax.plot(
            df["kappa"],
            np.where(exact, y, np.nan),
            color=BLUE,
            label="re-priced, flagged exact",
        )
        ax.plot(
            df["kappa"],
            np.where(~exact, y, np.nan),
            color=RED,
            ls=(0, (2, 2)),
            label="re-priced, flagged conservative",
        )
        if col == "Cu":
            ax.fill_between(
                df["kappa"],
                df["Cu_lo"].astype(float) / scale,
                df["Cu_hi"].astype(float) / scale,
                color=REGION,
                lw=0,
                label="range within 10 M€/yr (inner)",
            )
        if not truth.empty:
            t = truth[
                np.isclose(truth["q"], q)
                & np.isclose(truth["xi"], 1)
                & np.isclose(truth["pi"], 1)
                & truth["fix"].isna()
                & (truth["termination"] == "optimal")
            ]
            ty = (t["S_on"] + t["S_off"]) if col == "S_dac" else t["Cu"]
            ax.plot(
                t["kappa"],
                ty / scale,
                "o",
                ms=6,
                color=ORANGE,
                mec="white",
                mew=1.5,
                label="direct re-optimisation",
                zorder=5,
            )
        ax.set_xlabel("DAC cost factor κ")
        ax.set_ylabel(lab)
    axs[0].legend(fontsize=8)
    axs[0].set_title(
        f"DAC cost scan at Q_min = {q / 1e6:.3f} Mt/yr", loc="left", fontsize=10.5
    )
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return df, kappa_star, s_base
