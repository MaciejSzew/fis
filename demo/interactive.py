"""Okno z suwakami: zmieniasz warunki pracy emulowanego procesora, a sterownik reaguje na żywo."""
import argparse
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Slider

from demo.live import top_rules
from emulator.cpu import CpuEmulator
from fuzzy_cpu.controller import Controller
from plots.style import SERIES, apply_style

WINDOW_S = 90
PANELS = [("load_pct", "Obciążenie [%]", (0, 105)),
          ("limit_pct", "Limit [% maks.]", (0, 105)),
          ("temp_c", "Temperatura [°C]", (10, 110))]
# nazwa wejścia: etykieta, minimum, maksimum, wartość początkowa, krok
SLIDERS = {
    "demand_pct": ("Zapotrzebowanie na moc [%]", 0, 100, 0, 1),
    "cores": ("Zajęte rdzenie", 1, 8, 8, 1),
    "ambient_c": ("Temperatura otoczenia [°C]", 10, 50, 30, 1),
    "thermal_r": ("Słabość chłodzenia [K/W]", 0.3, 1.5, 0.9, 0.05),
}


class InteractiveSession:
    """Emulator i sterownik w jednym procesie, z wejściami zmienianymi w trakcie pracy."""

    def __init__(self, directory, seed: int = 1, period_s: float = 0.5, log_path=None):
        directory = Path(directory)
        self.period_s = period_s
        self.history = []
        self.emulator = CpuEmulator(directory / "root", seed=seed)
        self.emulator.set_manual(demand_pct=0)
        self.controller = Controller(self.emulator.root, period_s=period_s, log_path=log_path,
                                     state_path=directory / "state.json", clock=lambda: self.emulator.time_s)
        self.controller.start()

    def set_inputs(self, demand_pct=None, cores=None, ambient_c=None, thermal_r=None) -> None:
        self.emulator.set_manual(demand_pct=demand_pct, cores=cores)
        if ambient_c is not None:
            self.emulator.ambient_c = float(ambient_c)
        if thermal_r is not None:
            self.emulator.thermal_r = float(thermal_r)

    def step(self) -> dict:
        self.emulator.tick(self.period_s)
        sample = self.controller.step()
        self.history.append(sample)
        return sample

    def close(self) -> None:
        self.controller.stop()


@dataclass
class Window:
    figure: object
    sliders: dict
    update: object
    rules_text: object
    status_text: object


def build_window(session: InteractiveSession, caption: str = "Sterownik rozmyty, symulacja w emulatorze") -> Window:
    figure = plt.figure(figsize=(10, 8.2))
    figure.suptitle(caption)
    grid = figure.add_gridspec(3, 1, left=0.1, right=0.96, top=0.93, bottom=0.42, hspace=0.12)
    axes = []
    lines = {}
    for row, (column, title, limits) in enumerate(PANELS):
        ax = figure.add_subplot(grid[row], sharex=axes[0] if axes else None)
        lines[column] = ax.plot([], [], color=SERIES[0])[0]
        ax.set(ylabel=title, ylim=limits)
        if row < len(PANELS) - 1:
            ax.tick_params(labelbottom=False)
        axes.append(ax)
    axes[-1].set_xlabel("Czas [s]")

    status_text = figure.text(0.1, 0.325, "Czekam na dane…", fontsize=11)
    rules_text = figure.text(0.1, 0.29, "", fontsize=11)

    sliders = {}
    for row, (name, (label, low, high, start, step)) in enumerate(SLIDERS.items()):
        slider_axes = figure.add_axes([0.32, 0.2 - row * 0.05, 0.55, 0.03])
        slider = Slider(slider_axes, label, low, high, valinit=start, valstep=step, color=SERIES[0])
        slider.on_changed(lambda value, name=name: session.set_inputs(**{name: value}))
        sliders[name] = slider

    def update(_frame):
        sample = session.step()
        times = [row["t_s"] for row in session.history]
        for column, line in lines.items():
            line.set_data(times, [row[column] for row in session.history])
        axes[0].set_xlim(max(0, sample["t_s"] - WINDOW_S), max(WINDOW_S, sample["t_s"]))
        status_text.set_text(
            f"Częstotliwość {sample['cur_khz'] / 1000:.0f} MHz   |   moc {session.emulator.power_w:.0f} W   |   "
            f"trend {sample['trend']:+.1f} p.p.   |   zmiana limitu {sample['delta_pct']:+.1f}%")
        rules_text.set_text("Aktywne reguły:  " + "   |   ".join(
            top_rules(sample["load_pct"], sample["trend"], sample["temp_c"])))
        return list(lines.values())

    return Window(figure, sliders, update, rules_text, status_text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=float, default=1.0, help="przyspieszenie czasu, np. 4")
    parser.add_argument("--log", help="plik CSV z przebiegiem")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    apply_style(headless=False)
    with tempfile.TemporaryDirectory() as directory:
        session = InteractiveSession(directory, seed=args.seed, log_path=args.log)
        try:
            window = build_window(session)
            _animation = FuncAnimation(window.figure, window.update, interval=500 / args.speed,
                                       cache_frame_data=False)
            plt.show()
        finally:
            session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
