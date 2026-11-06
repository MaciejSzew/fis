"""Pokazuje na żywo pracę sterownika na podstawie jego logu CSV."""
import argparse
import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

from fuzzy_cpu.controller import LOG_COLUMNS
from fuzzy_cpu.model import fire_rules
from plots.style import SERIES, apply_style

WINDOW_S = 90
PANELS = [("load_pct", "Obciążenie [%]", (0, 105)),
          ("limit_pct", "Limit [% maks.]", (0, 105)),
          ("temp_c", "Temperatura [°C]", (30, 100))]


def read_new_rows(path: Path, offset: int) -> tuple[list[dict], int]:
    """Czyta wiersze dopisane od `offset`; niedokończony ostatni wiersz zostawia na później."""
    try:
        with Path(path).open("rb") as handle:
            handle.seek(offset)
            data = handle.read()
    except OSError:
        return [], offset
    complete = data[: data.rfind(b"\n") + 1]
    rows = []
    for line in complete.decode("utf-8").splitlines():
        values = line.strip().split(",")
        if values[0] == LOG_COLUMNS[0] or len(values) != len(LOG_COLUMNS):
            continue
        rows.append({c: float(v) if v else None for c, v in zip(LOG_COLUMNS, values)})
    return rows, offset + len(complete)


def top_rules(load: float, trend: float, temp: float, n: int = 3) -> list[str]:
    fired = sorted(fire_rules(load, trend, temp), key=lambda rule: rule.strength, reverse=True)
    return [f"{rule.id} (siła {rule.strength:.2f}): zmiana {rule.output:+g}%" for rule in fired[:n]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", help="log kontrolera, np. results/live.csv")
    parser.add_argument("--caption", default="Sterownik rozmyty na żywo")
    args = parser.parse_args(argv)

    apply_style(headless=False)
    fig, axes = plt.subplots(3, 1, figsize=(10, 6.5), sharex=True)
    fig.suptitle(args.caption)
    lines = {}
    for ax, (column, title, limits) in zip(axes, PANELS):
        lines[column] = ax.plot([], [], color=SERIES[0])[0]
        ax.set(ylabel=title, ylim=limits)
    axes[-1].set_xlabel("Czas [s]")
    rules_text = fig.text(0.13, 0.015, "Czekam na dane…", fontsize=11)
    fig.subplots_adjust(bottom=0.2, top=0.93)
    history = []
    state = {"offset": 0}

    def update(_frame):
        rows, state["offset"] = read_new_rows(args.log, state["offset"])
        history.extend(rows)
        if history:
            last = history[-1]
            times = [row["t_s"] for row in history]
            for column, line in lines.items():
                line.set_data(times, [row[column] for row in history])
            axes[0].set_xlim(max(0, last["t_s"] - WINDOW_S), max(WINDOW_S, last["t_s"]))
            active = top_rules(last["load_pct"], last["trend"], last["temp_c"])
            rules_text.set_text("Aktywne reguły:  " + "   |   ".join(active))
        return list(lines.values())

    _animation = FuncAnimation(fig, update, interval=500, cache_frame_data=False)
    plt.show()
    return 0


if __name__ == "__main__":
    sys.exit(main())
