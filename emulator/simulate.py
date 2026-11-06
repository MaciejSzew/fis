"""Uruchamia pojedynczy przebieg na emulatorze w czasie wirtualnym lub rzeczywistym."""
import tempfile
import time
from pathlib import Path

from emulator.cpu import CpuEmulator
from experiments.run_experiment import MODES
from fuzzy_cpu import sysfs
from fuzzy_cpu.controller import Controller

PERIOD_S = 0.5
DEFAULT_SOAK_S = 30.0  # bezczynność przed zadaniem, tak jak w prawdziwych pomiarach


def simulate_run(mode: str, workload: str, repeat: int = 0, seed: int = 1, log_path=None,
                 root=None, speed: float = 0, soak_s: float = DEFAULT_SOAK_S) -> dict:
    """Zwraca wiersz o kolumnach results/raw.csv. speed=0: bez czekania; speed=1: czas rzeczywisty."""
    if mode not in MODES:
        raise ValueError(f"nieznany tryb: {mode}")
    with tempfile.TemporaryDirectory() as tmp:
        emulator = CpuEmulator(Path(root) if root else Path(tmp) / "root", seed=seed)
        controller = None
        if mode == "fuzzy":
            controller = Controller(emulator.root, period_s=PERIOD_S, log_path=log_path,
                                    state_path=Path(tmp) / "state.json", clock=lambda: emulator.time_s)
            controller.start()
        else:
            sysfs.set_governor(emulator.root, mode)

        energy_range = sysfs.read_energy_range_uj(emulator.root)
        energy_uj = 0
        temps = []
        try:
            while emulator.time_s < soak_s:
                emulator.tick(PERIOD_S)
                if controller:
                    controller.step()
            emulator.set_workload(workload)
            last_energy = sysfs.read_energy_uj(emulator.root)
            while not emulator.finished:
                emulator.tick(PERIOD_S)
                if controller:
                    controller.step()
                temps.append(sysfs.read_temp_c(emulator.root))
                energy = sysfs.read_energy_uj(emulator.root)
                energy_uj += sysfs.energy_delta_uj(last_energy, energy, energy_range)
                last_energy = energy
                if speed > 0:
                    time.sleep(PERIOD_S / speed)
        finally:
            if controller:
                controller.stop()
    return {
        "mode": mode,
        "workload": workload,
        "repeat": repeat,
        "time_s": emulator.finish_time_s,
        "energy_j": energy_uj / 1e6,
        "temp_max_c": max(temps),
        "temp_mean_c": sum(temps) / len(temps),
    }
