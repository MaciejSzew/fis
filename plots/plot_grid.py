"""Rysuje siatki limitu: zmianę z reguł modelu i limit ustalony w symulacji."""
import argparse
import csv
import sys
import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

from demo.interactive import InteractiveSession
from fuzzy_cpu.model import infer
from plots.style import DIVERGING, SERIES, SURFACE, apply_style

LOADS = list(range(0, 101, 10))
TEMPS = list(range(100, 29, -10))
DEMANDS = list(range(0, 101, 10))
AMBIENTS = list(range(50, 9, -10))
PERIOD_S = 0.5


def change_grid(loads: list[float], temps: list[float]) -> list[list[float]]:
    """Zmiana limitu w jednym cyklu przy stałym obciążeniu (trend 0). Wiersze to temperatury."""
    return [[infer(load, 0, temp) for load in loads] for temp in temps]


def steady_limit(demand_pct: float, ambient_c: float, seconds: float = 180, average_s: float = 60,
                 seed: int = 1) -> float:
    """Średni limit po ustaleniu się pętli sterowania, przy 8 zajętych rdzeniach."""
    with tempfile.TemporaryDirectory() as directory:
        session = InteractiveSession(directory, seed=seed)
        session.set_inputs(demand_pct=demand_pct, ambient_c=ambient_c)
        limits = [session.step()["limit_pct"] for _ in range(int(seconds / PERIOD_S))]
        session.close()
    tail = limits[-max(1, int(average_s / PERIOD_S)):]
    return sum(tail) / len(tail)


def steady_grid(demands: list[float], ambients: list[float], seconds: float = 180,
                average_s: float = 60) -> list[list[float]]:
    return [[steady_limit(d, a, seconds, average_s) for d in demands] for a in ambients]


def _draw(grid, x_values, y_values, cmap, vmin, vmax, xlabel, ylabel, title, bar_label, cell_format, path, midpoint):
    fig, ax = plt.subplots(figsize=(9.5, 5))
    image = ax.imshow(grid, cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto")
    ax.set_xticks(range(len(x_values)), x_values)
    ax.set_yticks(range(len(y_values)), y_values)
    ax.set(xlabel=xlabel, ylabel=ylabel, title=title)
    ax.grid(False)
    ax.set_xticks([i - 0.5 for i in range(1, len(x_values))], minor=True)
    ax.set_yticks([i - 0.5 for i in range(1, len(y_values))], minor=True)
    ax.grid(which="minor", color=SURFACE, linewidth=2)
    ax.tick_params(which="minor", length=0)
    span = (vmax - vmin) / 2
    for row, values in enumerate(grid):
        for column, value in enumerate(values):
            strong = abs(value - midpoint) > 0.55 * span
            ax.text(column, row, format(value, cell_format), ha="center", va="center", fontsize=9,
                    color="#fcfcfb" if strong else "#0b0b0b")
    fig.colorbar(image, ax=ax, label=bar_label, pad=0.02)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="results/figures")
    parser.add_argument("--seconds", type=float, default=180, help="czas symulacji jednej komórki")
    parser.add_argument("--average", type=float, default=60, help="końcowy okres uśredniania")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    apply_style()

    _draw(change_grid(LOADS, TEMPS), LOADS, TEMPS,
          LinearSegmentedColormap.from_list("zmiana", DIVERGING), -20, 20,
          "Obciążenie [%]", "Temperatura [°C]", "Zmiana limitu w jednym cyklu (trend stały)",
          "Zmiana limitu [%]", "+.0f", out / "siatka_zmiana_limitu.png", 0)

    grid = steady_grid(DEMANDS, AMBIENTS, args.seconds, args.average)
    _draw(grid, DEMANDS, AMBIENTS,
          LinearSegmentedColormap.from_list("limit", ["#cde2fb", SERIES[0], "#0d366b"]), 20, 100,
          "Zapotrzebowanie na moc [%]", "Temperatura otoczenia [°C]",
          "Ustalony limit, 8 zajętych rdzeni. Symulacja w emulatorze, nie pomiar",
          "Średni limit [% maks.]", ".0f", out / "siatka_ustalony_limit.png", 20)
    with (out / "siatka_ustalony_limit.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["otoczenie_c \\ zapotrzebowanie_pct", *DEMANDS])
        for ambient, row in zip(AMBIENTS, grid):
            writer.writerow([ambient, *(round(value, 1) for value in row)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
