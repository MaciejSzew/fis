"""Rysuje funkcje przynależności i powierzchnie wnioskowania oraz zapisuje tabele parametrów."""
import argparse
import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from fuzzy_cpu.model import (
    LOAD_RANGE,
    LOAD_SETS,
    RULES,
    TEMP_RANGE,
    TEMP_SETS,
    TREND_RANGE,
    TREND_SETS,
    infer,
    membership,
)
from plots.style import DIVERGING, SERIES, apply_style

VARIABLES = {
    "load": ("Obciążenie [%]", LOAD_SETS, LOAD_RANGE),
    "trend": ("Trend obciążenia [p.p./cykl]", TREND_SETS, TREND_RANGE),
    "temp": ("Temperatura [°C]", TEMP_SETS, TEMP_RANGE),
}
SET_LABELS = {"srednie": "średnie", "srednia": "średnia", "staly": "stały", "rosnie": "rośnie"}


def label(name: str) -> str:
    return SET_LABELS.get(name, name)


def plot_membership(out: Path, key: str) -> None:
    title, sets, bounds = VARIABLES[key]
    xs = np.linspace(*bounds, 500)
    fig, ax = plt.subplots(figsize=(7, 3))
    for (name, params), color in zip(sets.items(), SERIES):
        ax.plot(xs, [membership(x, params) for x in xs], color=color, label=label(name))
    ax.set(xlabel=title, ylabel="Stopień przynależności", ylim=(0, 1.05), xlim=bounds)
    ax.legend(frameon=False, ncols=3, loc="upper center", bbox_to_anchor=(0.5, 1.2))
    fig.savefig(out / f"mf_{key}.png", bbox_inches="tight")
    plt.close(fig)


def plot_surface(out: Path, filename: str, x_key: str, y_key: str, function, caption: str) -> None:
    x_title, _, x_bounds = VARIABLES[x_key]
    y_title, _, y_bounds = VARIABLES[y_key]
    xs, ys = np.meshgrid(np.linspace(*x_bounds, 61), np.linspace(*y_bounds, 61))
    zs = np.vectorize(function)(xs, ys)
    cmap = LinearSegmentedColormap.from_list("zmiana", DIVERGING)
    fig = plt.figure(figsize=(7, 5))
    ax = fig.add_subplot(projection="3d")
    surface = ax.plot_surface(xs, ys, zs, cmap=cmap, vmin=-20, vmax=20, linewidth=0, antialiased=True)
    ax.set(xlabel=x_title, ylabel=y_title, zlabel="Zmiana limitu [%]", zlim=(-20, 20), title=caption)
    ax.view_init(elev=28, azim=-60)
    fig.colorbar(surface, ax=ax, shrink=0.6, pad=0.12, label="Zmiana limitu [%]")
    fig.savefig(out / filename, bbox_inches="tight")
    plt.close(fig)


def write_tables(out: Path) -> None:
    with (out / "rules.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "temp", "load", "trend", "output_pct"])
        for rule in RULES:
            writer.writerow([rule.id, label(rule.temp), label(rule.load) if rule.load else "dowolne",
                             label(rule.trend) if rule.trend else "dowolny", rule.output])
    with (out / "mf_params.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["zmienna", "zbior", "typ", "parametry"])
        for title, sets, _ in VARIABLES.values():
            for name, params in sets.items():
                kind = "trójkątna" if len(params) == 3 else "trapezowa"
                writer.writerow([title, label(name), kind, " ".join(str(p) for p in params)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="results/figures")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    apply_style()
    for key in VARIABLES:
        plot_membership(out, key)
    plot_surface(out, "surface_load_temp.png", "load", "temp",
                 lambda load, temp: infer(load, 0, temp), "Trend stały (0)")
    plot_surface(out, "surface_load_trend.png", "load", "trend",
                 lambda load, trend: infer(load, trend, 60), "Temperatura 60°C")
    write_tables(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
