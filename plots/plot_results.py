"""Rysuje porównanie trybów (mediana i rozstęp międzykwartylowy) oraz przebieg w czasie."""
import argparse
import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from plots.style import SERIES, apply_style

MODE_ORDER = ["fuzzy", "schedutil", "performance", "powersave"]
MODE_COLORS = dict(zip(MODE_ORDER, SERIES))  # kolor przypisany do trybu, nie do pozycji
MODE_LABELS = {"fuzzy": "rozmyty"}
BARS = {
    "bars_time.png": ("time_s", "Czas [s]"),
    "bars_energy.png": ("energy_j", "Energia [J]"),
    "bars_temp.png": ("temp_max_c", "Temperatura maks. [°C]"),
}


def _values(rows: list[dict], metric: str) -> list[float]:
    return [float(r[metric]) for r in rows if r.get(metric) not in ("", None)]


def plot_bars(rows: list[dict], metric: str, ylabel: str, path: Path, caption: str = "") -> bool:
    """Osobny panel dla każdego obciążenia, bo ich skale się różnią. Bez danych nie rysuje nic."""
    if not _values(rows, metric):
        return False
    workloads = sorted({r["workload"] for r in rows})
    fig, axes = plt.subplots(1, len(workloads), figsize=(3.2 * len(workloads), 3.4), squeeze=False)
    for ax, workload in zip(axes[0], workloads):
        subset = [r for r in rows if r["workload"] == workload]
        modes = [m for m in MODE_ORDER if _values([r for r in subset if r["mode"] == m], metric)]
        for position, mode in enumerate(modes):
            q1, median, q3 = np.percentile(_values([r for r in subset if r["mode"] == mode], metric), [25, 50, 75])
            ax.bar(position, median, width=0.6, color=MODE_COLORS[mode])
            ax.errorbar(position, median, yerr=[[median - q1], [q3 - median]],
                        color="#0b0b0b", capsize=3, linewidth=1)
        ax.set_xticks(range(len(modes)), [MODE_LABELS.get(m, m) for m in modes], rotation=30, ha="right")
        ax.set_title(workload)
        ax.grid(axis="x", visible=False)
    axes[0][0].set_ylabel(ylabel)
    if caption:
        fig.suptitle(caption, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return True


def plot_timeline(log: Path, path: Path, caption: str = "") -> None:
    """Trzy panele nad wspólną osią czasu zamiast jednego wykresu z wieloma skalami."""
    with log.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    times = [float(r["t_s"]) for r in rows]
    panels = [("load_pct", "Obciążenie [%]"), ("limit_pct", "Limit [% maks.]"), ("temp_c", "Temp. [°C]")]
    fig, axes = plt.subplots(3, 1, figsize=(8, 5), sharex=True)
    for ax, (column, title) in zip(axes, panels):
        ax.plot(times, [float(r[column]) for r in rows], color=SERIES[0])
        ax.set_ylabel(title)
    axes[-1].set_xlabel("Czas [s]")
    if caption:
        axes[0].set_title(caption, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", help="plik wyników, np. results/raw.csv")
    parser.add_argument("--timeline", help="log kontrolera do wykresu przebiegu w czasie")
    parser.add_argument("--out", default="results/figures")
    parser.add_argument("--caption", default="", help="np. „Symulacja w emulatorze”")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    apply_style()
    with Path(args.raw).open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for filename, (metric, ylabel) in BARS.items():
        plot_bars(rows, metric, ylabel, out / filename, args.caption)
    if args.timeline:
        plot_timeline(Path(args.timeline), out / "timeline_bursty.png", args.caption)
    return 0


if __name__ == "__main__":
    sys.exit(main())
