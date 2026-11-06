"""Liczy mediany i rozstępy międzykwartylowe wyników eksperymentów."""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np

METRICS = ["time_s", "energy_j", "temp_max_c", "temp_mean_c"]


def _stats(values: list) -> tuple[float | None, float | None]:
    numbers = [float(v) for v in values if v not in ("", None)]
    if not numbers:
        return None, None
    q1, median, q3 = np.percentile(numbers, [25, 50, 75])
    return float(median), float(q3 - q1)


def summarize(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        groups.setdefault((row["mode"], row["workload"]), []).append(row)
    summary = []
    for (mode, workload), items in sorted(groups.items()):
        entry = {"mode": mode, "workload": workload, "n": len(items)}
        for metric in METRICS:
            median, iqr = _stats([item[metric] for item in items])
            entry[f"{metric}_median"] = median
            entry[f"{metric}_iqr"] = iqr
        summary.append(entry)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", help="plik wyników, np. results/raw.csv")
    parser.add_argument("--out", help="plik podsumowania (domyślnie summary.csv obok wyników)")
    args = parser.parse_args(argv)
    raw = Path(args.raw)
    with raw.open(encoding="utf-8") as handle:
        summary = summarize(list(csv.DictReader(handle)))
    out = Path(args.out) if args.out else raw.with_name("summary.csv")
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    for entry in summary:
        energy = entry["energy_j_median"]
        energy_text = "brak" if energy is None else f"{energy:.0f} J"
        print(f"{entry['mode']:12} {entry['workload']:8} czas {entry['time_s_median']:.1f} s, "
              f"energia {energy_text}, temp. maks. {entry['temp_max_c_median']:.1f} C")
    return 0


if __name__ == "__main__":
    sys.exit(main())
