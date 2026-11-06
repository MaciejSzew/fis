"""Porównuje sterownik rozmyty z politykami Linuksa na tych samych obciążeniach."""
import argparse
import csv
import random
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from fuzzy_cpu import sysfs
from fuzzy_cpu.controller import DEFAULT_STATE_PATH, Controller, recover_state, save_state

RAW_COLUMNS = ["mode", "workload", "repeat", "time_s", "energy_j", "temp_max_c", "temp_mean_c"]
MODES = ["fuzzy", "schedutil", "performance", "powersave"]
BURST_COUNT = 6
DEFAULT_SOAK_S = 30.0  # bezczynność przed zadaniem, żeby było widać, jak szybko tryb reaguje


def build_workloads(full_ops: int = 20000, single_ops: int = 3000) -> dict[str, list[str]]:
    """Liczby operacji dobierz tak, by przy `performance` full i single trwały około 60 s.

    W bursty każda seria ma stałą pracę, więc energię trybów można porównywać wprost.
    """
    matrix = ["--cpu-method", "matrixprod", "--cpu-ops"]
    burst = " ".join(["stress-ng", "--cpu", "0", *matrix, str(full_ops // BURST_COUNT)])
    return {
        "full": ["stress-ng", "--cpu", "0", *matrix, str(full_ops)],
        "single": ["stress-ng", "--cpu", "1", *matrix, str(single_ops)],
        "bursty": ["bash", "-c", f"for i in 1 2 3 4 5 6; do {burst} || exit 1; sleep 10; done"],
        "idle": ["sleep", "120"],
    }


WORKLOADS = build_workloads()


def required_programs(command: list[str]) -> set[str]:
    programs = {command[0]}
    if "stress-ng" in " ".join(command):
        programs.add("stress-ng")
    return programs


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
            state_path: Path = DEFAULT_STATE_PATH, period_s: float = 0.5, soak_s: float = 0.0) -> dict:
    """Jeden przebieg. Czas, energia i temperatura dotyczą samego zadania, bez bezczynności przed nim."""
    root = Path(root)
    state_path = Path(state_path)
    recover_state(root, state_path)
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
            save_state(state_path, original)
            sysfs.set_governor(root, mode)
            sysfs.set_limit_pct(root, 100)

        soak_end = time.monotonic() + soak_s
        while time.monotonic() < soak_end:
            if controller:
                controller.step()
            time.sleep(period_s)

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
        else:
            sysfs.restore_state(root, original)
            state_path.unlink(missing_ok=True)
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
    parser.add_argument("--soak", type=float, default=DEFAULT_SOAK_S, help="bezczynność przed zadaniem [s]")
    parser.add_argument("--full-ops", type=int, help="liczba operacji dla obciążeń full i bursty")
    parser.add_argument("--single-ops", type=int, help="liczba operacji dla obciążenia single")
    args = parser.parse_args(argv)

    root = Path(args.root)
    workloads = dict(WORKLOADS)
    custom = build_workloads(args.full_ops or 20000, args.single_ops or 3000)
    if args.full_ops:
        workloads["full"] = custom["full"]
        workloads["bursty"] = custom["bursty"]
    if args.single_ops:
        workloads["single"] = custom["single"]

    missing = sorted(
        program
        for name in args.workloads
        for program in required_programs(workloads[name])
        if shutil.which(program) is None
    )
    if missing:
        print(f"Błąd: brak programów: {', '.join(missing)}.", file=sys.stderr)
        return 1

    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    is_new = not out.exists()
    runs = plan_runs(args.modes, args.workloads, args.repeats, sysfs.available_governors(root))
    with out.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, RAW_COLUMNS)
        if is_new:
            writer.writeheader()
            handle.flush()
        try:
            idle_temp = sysfs.read_temp_c(root)
            for number, (mode, workload, repeat) in enumerate(runs, 1):
                wait_until_cool(root, idle_temp, timeout_s=args.cool_timeout)
                print(f"[{number}/{len(runs)}] {mode} / {workload} / powtórzenie {repeat}", flush=True)
                writer.writerow(run_one(root, mode, workload, repeat, workloads[workload],
                                        Path(args.state), args.period, args.soak))
                handle.flush()
        except KeyboardInterrupt:
            print("Przerwano; wyniki dotąd zapisane, ustawienia przywrócone.")
            return 130
        except sysfs.RestoreError as exc:
            print(f"NIE przywrócono wszystkich ustawień: {exc}\n"
                  f"Spróbuj: python -m fuzzy_cpu.restore --state {args.state}", file=sys.stderr)
            return 2
        except (sysfs.SensorError, OSError, subprocess.CalledProcessError) as exc:
            print(f"Błąd: {exc}. Seria przerwana, wyniki dotąd zapisane.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
