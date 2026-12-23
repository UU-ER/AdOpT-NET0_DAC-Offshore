"""
Figures and tables of a near-optimal exploration (main_dac_offshore_explore_near_optimal*.py).

python plot_near_optimal.py <exploration folder> [--cost NPV] [--out <folder>]

-> near_optimal/<run>_<climate year>_<scenario>_<exploration>/figures/*.png, data/*.csv
   (default output folder, next to this script)

Figures:
1. fig1_projections: projections of the near-optimal region on all pairs of variables.
   Filled: inner approximation (convex hull of the solves, achievable), darker for smaller
   cost increases. Dashed: outer approximation (no near-optimal system outside).
2. fig2_cost_slices: range of each variable as a function of the allowed cost increase.
3. fig3_parallel_coordinates: all solves, scaled to the near-optimal range.
4. fig4_convergence: distance between inner and outer approximation per iteration.
"""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import Normalize

from data_reading.near_optimal import load

here = Path(__file__).parent

# display unit and factor of known exploration variables (unknown: model units)
UNITS = {
    "NPV": ("bn EUR", 1e-9),
    "Battery investment cost": ("bn EUR", 1e-9),
    "Grid investment cost": ("bn EUR", 1e-9),
    "Electricity import": ("TWh", 1e-6),
    "Curtailment": ("TWh", 1e-6),
    "Negative emissions": ("Mt", 1e-6),
}
SLICES = [0.05, 0.10]  # cost increases shown as nested regions (plus epsilon)
CMAP = plt.get_cmap("viridis")


def unit(name):
    return UNITS.get(name, ("model units", 1.0))


def label(name):
    return f"{name} [{unit(name)[0]}]"


def default_output(path):
    # .../<run>/<climate year>/<scenario>/<exploration>
    parts = Path(path).resolve().parts
    return here / "near_optimal" / "_".join(parts[-4:])


def relative_cost(space, cost, y):
    optimum = space.optimum[space.index(cost)]
    return (np.asarray(y)[..., space.index(cost)] - optimum) / abs(optimum)


def plot_projections(space, cost, path):
    n = len(space.names)
    levels = sorted({*SLICES, space.epsilon})
    optimum_cost = space.optimum[space.index(cost)]
    points = space.points[space.names].to_numpy()
    norm = Normalize(0, space.epsilon * 100)
    fig, axes = plt.subplots(n - 1, n - 1, figsize=(3.2 * (n - 1), 3.0 * (n - 1)), squeeze=False)
    for row in range(1, n):
        for col in range(n - 1):
            ax = axes[row - 1, col]
            if col >= row:
                ax.axis("off")
                continue
            fx, fy = unit(space.names[col])[1], unit(space.names[row])[1]
            outer = space.projection(col, row, "outer")
            ax.plot(outer[:, 0] * fx, outer[:, 1] * fy, "--", color="0.4", lw=1, label="outer approximation")
            for level in reversed(levels):
                inner = space.projection(col, row, "inner", cost, optimum_cost + level * abs(optimum_cost))
                ax.fill(inner[:, 0] * fx, inner[:, 1] * fy, color=CMAP(norm(level * 100)), alpha=0.55, lw=0,
                        label=f"inner, cost ≤ +{level:.0%}")
            ax.scatter(points[1:, col] * fx, points[1:, row] * fy, c=relative_cost(space, cost, points[1:]) * 100,
                       cmap=CMAP, norm=norm, s=14, edgecolor="k", lw=0.4, zorder=3)
            ax.scatter(points[0, col] * fx, points[0, row] * fy, marker="*", s=180, color="red", edgecolor="k",
                       zorder=4, label="cost optimum")
            if row == n - 1:
                ax.set_xlabel(label(space.names[col]))
            if col == 0:
                ax.set_ylabel(label(space.names[row]))
    handles, labels = axes[n - 2, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", bbox_to_anchor=(0.98, 0.98), frameon=False)
    sm = plt.cm.ScalarMappable(norm=norm, cmap=CMAP)
    fig.colorbar(sm, ax=axes, shrink=0.4, location="right", label="cost increase of the solve [%]")
    fig.suptitle(f"Near-optimal region (ε = {space.epsilon:.0%}), projections")
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_cost_slices(slices, space, cost, path):
    names = [name for name in space.names if name != cost]
    fig, axes = plt.subplots(1, len(names), figsize=(3.6 * len(names), 3.2), squeeze=False)
    for ax, name in zip(axes[0], names):
        factor = unit(name)[1]
        data = slices[slices["variable"] == name]
        inner, outer = data[data["approximation"] == "inner"], data[data["approximation"] == "outer"]
        ax.fill_between(inner["level"] * 100, inner["min"] * factor, inner["max"] * factor, color=CMAP(0.35),
                        alpha=0.6, lw=0, label="inner (achievable)")
        for column in ("min", "max"):
            ax.plot(outer["level"] * 100, outer[column] * factor, "--", color="0.3", lw=1,
                    label="outer (bound)" if column == "min" else None)
        ax.plot(0, space.optimum[space.index(name)] * factor, "*", ms=12, color="red", mec="k", label="cost optimum")
        ax.set_xlabel("allowed cost increase [%]")
        ax.set_title(label(name), fontsize=10)
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_parallel_coordinates(space, cost, path):
    points = space.points[space.names].to_numpy()
    z = space.scale(points)
    norm = Normalize(0, space.epsilon * 100)
    fig, ax = plt.subplots(figsize=(1.8 * len(space.names) + 1, 3.5))
    x = np.arange(len(space.names))
    for zi, ci in zip(z[1:], relative_cost(space, cost, points[1:]) * 100):
        ax.plot(x, zi, color=CMAP(norm(ci)), alpha=0.7, lw=1)
    ax.plot(x, z[0], color="red", lw=2.5, label="cost optimum")
    for xi, name in zip(x, space.names):
        factor = unit(name)[1]
        # solver noise around 0 is shown as 0
        lo, hi = (0.0 if abs(v) < 1e-6 * abs(space.hi[xi]) else v * factor for v in (space.lo[xi], space.hi[xi]))
        ax.text(xi, -0.08, f"{lo:.3g}", ha="center", va="top", fontsize=7)
        ax.text(xi, 1.06, f"{hi:.3g}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x, [label(name).replace(" [", "\n[") for name in space.names], fontsize=8)
    ax.tick_params(axis="x", pad=14)
    ax.set_ylim(-0.15, 1.15)
    ax.set_ylabel("position in near-optimal range")
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.08), fontsize=8)
    fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=CMAP), ax=ax, label="cost increase [%]")
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_convergence(space, tolerance, path):
    history = space.history
    fig, ax = plt.subplots(figsize=(4.5, 3))
    if "max_min_distance" in history:  # ORACLE
        ax.plot(history["iteration"], history["max_min_distance"], "o-", ms=3, label="max. inner-outer distance")
        ax.set_xlabel("iteration")
        ax.set_ylabel("distance (scaled, l-inf)")
    else:  # probabilistic method
        for column in history:
            ax.plot(history[column], label=column)
        ax.set_xlabel("iteration")
    if tolerance is not None:
        ax.axhline(tolerance, color="k", ls=":", lw=1, label=f"tolerance {tolerance}")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def main(args):
    space = load(args.path)
    out = Path(args.out) if args.out else default_output(args.path)
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    cost = args.cost

    # tables
    ranges = pd.concat({a: space.ranges(approximation=a) for a in ("inner", "outer")}, axis=1)
    ranges.insert(0, "optimum", space.optimum)
    ranges.to_csv(out / "data" / "ranges.csv")
    slices = space.cost_slices(cost)
    slices.to_csv(out / "data" / "cost_slices.csv", index=False)
    points = space.points.copy()
    points["cost_increase"] = relative_cost(space, cost, points[space.names].to_numpy())
    points.to_csv(out / "data" / "points.csv", index=False)
    inner_volume, outer_volume = space.volumes()
    summary = {
        "path": str(Path(args.path).resolve()),
        "epsilon": space.epsilon,
        "solves": len(space.points),
        "iterations": None if space.history is None else len(space.history),
        "final_max_min_distance": None if space.history is None or "max_min_distance" not in space.history
        else float(space.history["max_min_distance"].iloc[-1]),
        "inner_vertices": len(space.inner_vertices),
        "outer_inequalities": len(space.A),
        "volume_inner": inner_volume,
        "volume_outer": outer_volume,
        "volume_ratio": inner_volume / outer_volume if outer_volume else None,
        "max_violation_inner_in_outer": space.max_violation(),
    }
    (out / "data" / "summary.json").write_text(json.dumps(summary, indent=2))

    # figures
    plot_projections(space, cost, out / "figures" / "fig1_projections.png")
    plot_cost_slices(slices, space, cost, out / "figures" / "fig2_cost_slices.png")
    plot_parallel_coordinates(space, cost, out / "figures" / "fig3_parallel_coordinates.png")
    if space.history is not None:
        plot_convergence(space, args.tolerance, out / "figures" / "fig4_convergence.png")

    pd.set_option("display.width", 200)
    print(json.dumps(summary, indent=2))
    print(ranges)
    print(f"-> {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="exploration folder (near_optimal_eps<epsilon>_<method>)")
    parser.add_argument("--cost", default="NPV", help="exploration variable of the cost")
    parser.add_argument("--tolerance", type=float, default=0.05, help="tolerance of the exploration (convergence plot)")
    parser.add_argument("--out", default=None, help="output folder")
    main(parser.parse_args())
