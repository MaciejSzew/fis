"""Porównuje sterownik rozmyty z politykami Linuksa na tych samych obciążeniach."""
import argparse
import csv
import random
import signal
import subprocess
import sys
import time
from pathlib import Path

from fuzzy_cpu import sysfs
from fuzzy_cpu.controller import DEFAULT_STATE_PATH, Controller

RAW_COLUMNS = ["mode", "workload", "repeat", "time_s", "energy_j", "temp_max_c", "temp_mean_c"]
MODES = ["fuzzy", "schedutil", "performance", "powersave"]
BURSTY_SCRIPT = "for i in 1 2 3 4 5 6; do stress-ng --cpu 0 --timeout 10; sleep 10; done"


def build_workloads(full_ops: int = 20000, single_ops: int = 3000) -> dict[str, list[str]]:
    """Liczby operacji dobierz tak, by przy `performance` każde zadanie trwało około 60 s."""
    matrix = ["--cpu-method", "matrixprod", "--cpu-ops"]
    return {
        "full": ["stress-ng", "--cpu", "0", *matrix, str(full_ops)],
        "single": ["stress-ng", "--cpu", "1", *matrix, str(single_ops)],
        "bursty": ["bash", "-c", BURSTY_SCRIPT],
        "idle": ["sleep", "120"],
    }


WORKLOADS = build_workloads()


def plan_runs(modes: list[str], workloads: list[str], repeats: int, available: set[str],
              seed: int = 1) -> list[tuple[str, str, int]]:
    """Losowa kolejność przebiegów, żeby np. nagrzewanie nie faworyzowało żadnego trybu."""
    usable = []
    for mode in modes:
        needed = "performance" if mode == "fuzzy" else mode
        if needed in available:
            usable.append(mode)
        else:
            print(f"Pomijam tryb {mode}: brak governora {needed}.")
    runs = [(m, w, r) for m in usable for w in workloads for r in range(repeats)]
    random.Random(seed).shuffle(runs)
    return runs


def wait_until_cool(root: Path, idle_temp_c: float, margin_c: float = 3.0, timeout_s: float = 180.0) -> bool:
    """Czeka, aż temperatura wróci w pobliże temperatury bezczynności."""
    end = time.monotonic() + timeout_s
    while sysfs.read_temp_c(root) > idle_temp_c + margin_c:
        if time.monotonic() >= end:
            return False
        time.sleep(1)
    return True


def run_one(root: Path, mode: str, workload: str, repeat: int, command: list[str],
            state_path: Path = DEFAULT_STATE_PATH, period_s: float = 0.5) -> dict:
    root = Path(root)
    original = sysfs.read_cpufreq_state(root)
    controller = None
    energy_range = sysfs.read_energy_range_uj(root)
    energy_uj = 0
    temps = []
    process = None
    try:
        if mode == "fuzzy":
            controller = Controller(root, period_s=period_s, state_path=state_path)
            controller.start()
        else:
            sysfs.set_governor(root, mode)
            sysfs.set_limit_pct(root, 100)
        last_energy = sysfs.read_energy_uj(root)
        started = time.monotonic()
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while True:
            try:
                process.wait(timeout=period_s)
                finished = True
            except subprocess.TimeoutExpired:
                finished = False
            elapsed = time.monotonic() - started
            if controller:
                controller.step()
            temps.append(sysfs.read_temp_c(root))
            energy = sysfs.read_energy_uj(root)
            if energy is not None:
                energy_uj += sysfs.energy_delta_uj(last_energy, energy, energy_range)
                last_energy = energy
            if finished:
                break
        if process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode, command)
    finally:
        if process and process.poll() is None:
            process.terminate()
            process.wait()
        if controller:
            controller.stop()
        sysfs.restore_state(root, original)
    return {
        "mode": mode,
        "workload": workload,
        "repeat": repeat,
        "time_s": elapsed,
        "energy_j": "" if last_energy is None else energy_uj / 1e6,
        "temp_max_c": max(temps),
        "temp_mean_c": sum(temps) / len(temps),
    }


def _raise_keyboard_interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/")
    parser.add_argument("--modes", nargs="+", default=MODES)
    parser.add_argument("--workloads", nargs="+", default=list(WORKLOADS))
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--out", default="results/raw.csv")
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--period", type=float, default=0.5)
    parser.add_argument("--cool-timeout", type=float, default=180.0)
    parser.add_argument("--full-ops", type=int, help="liczba operacji dla obciążenia full")
    parser.add_argument("--single-ops", type=int, help="liczba operacji dla obciążenia single")
    args = parser.parse_args(argv)

    root = Path(args.root)
    workloads = dict(WORKLOADS)
    defaults = build_workloads(args.full_ops or 20000, args.single_ops or 3000)
    if args.full_ops:
        workloads["full"] = defaults["full"]
    if args.single_ops:
        workloads["single"] = defaults["single"]

    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    is_new = not out.exists()
    runs = plan_runs(args.modes, args.workloads, args.repeats, sysfs.available_governors(root))
    idle_temp = sysfs.read_temp_c(root)
    with out.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, RAW_COLUMNS)
        if is_new:
            writer.writeheader()
        try:
            for number, (mode, workload, repeat) in enumerate(runs, 1):
                wait_until_cool(root, idle_temp, timeout_s=args.cool_timeout)
                print(f"[{number}/{len(runs)}] {mode} / {workload} / powtórzenie {repeat}", flush=True)
                writer.writerow(run_one(root, mode, workload, repeat, workloads[workload],
                                        Path(args.state), args.period))
                handle.flush()
        except KeyboardInterrupt:
            print("Przerwano; wyniki dotąd zapisane, ustawienia przywrócone.")
            return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
