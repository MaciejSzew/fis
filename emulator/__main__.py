"""Uruchamia sterownik bez Linuksa: `python -m emulator run` albo `python -m emulator compare`."""
import argparse
import csv
import sys
from pathlib import Path

from emulator.simulate import simulate_run
from experiments.analyze import summarize
from experiments.run_experiment import MODES, RAW_COLUMNS, plan_runs

GOVERNORS = {"performance", "schedutil", "powersave"}
BANNER = "SYMULACJA w emulatorze: to wyniki modelu, a nie pomiary prawdziwego procesora."


def run_command(args) -> int:
    print(f"{BANNER}\nObciążenie: {args.workload}. Log: {args.log}. Przerwij przez Ctrl+C.")
    if args.log:
        Path(args.log).parent.mkdir(parents=True, exist_ok=True)
    try:
        row = simulate_run("fuzzy", args.workload, seed=args.seed, log_path=args.log,
                           root=args.root, speed=args.speed, soak_s=0)
    except KeyboardInterrupt:
        print("Przerwano.")
        return 0
    print(f"Czas {row['time_s']:.1f} s, energia {row['energy_j']:.0f} J, temp. maks. {row['temp_max_c']:.1f} C")
    return 0


def compare_command(args) -> int:
    print(BANNER)
    runs = sorted(plan_runs(args.modes, args.workloads, args.repeats, GOVERNORS))
    rows = []
    for mode, workload, repeat in runs:
        # To samo ziarno w danym powtórzeniu, żeby tryby porównywać przy tym samym szumie.
        rows.append(simulate_run(mode, workload, repeat=repeat, seed=args.seed + repeat))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, RAW_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    for entry in summarize(rows):
        print(f"{entry['workload']:7} {entry['mode']:12} czas {entry['time_s_median']:6.1f} s  "
              f"energia {entry['energy_j_median']:7.0f} J  temp. maks. {entry['temp_max_c_median']:5.1f} C")
    print(f"Zapisano {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="sterownik rozmyty na emulatorze")
    run.add_argument("--workload", default="demo", help="idle, full, single, bursty albo demo")
    run.add_argument("--speed", type=float, default=1.0, help="1 to czas rzeczywisty, 0 bez czekania")
    run.add_argument("--log", default="results/live.csv")
    run.add_argument("--root", help="katalog na pliki emulatora (domyślnie tymczasowy)")
    run.add_argument("--seed", type=int, default=1)
    run.set_defaults(func=run_command)

    compare = commands.add_parser("compare", help="porównanie wszystkich trybów w czasie wirtualnym")
    compare.add_argument("--modes", nargs="+", default=MODES)
    compare.add_argument("--workloads", nargs="+", default=["full", "single", "bursty", "idle"])
    compare.add_argument("--repeats", type=int, default=5)
    compare.add_argument("--out", default="results/emulator/raw.csv")
    compare.add_argument("--seed", type=int, default=1)
    compare.set_defaults(func=compare_command)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
