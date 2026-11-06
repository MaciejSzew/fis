"""Sprawdza, czy komputer nadaje się do uruchomienia sterownika."""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from fuzzy_cpu import sysfs

REQUIRED = {"cpufreq", "writable_limit", "temperature", "performance"}


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def _check(name, func) -> CheckResult:
    """func zwraca opis sukcesu; wyjątek albo None oznacza niepowodzenie."""
    try:
        detail = func()
    except (OSError, sysfs.SensorError) as exc:
        return CheckResult(name, False, str(exc))
    return CheckResult(name, detail is not None, detail or "niedostępne")


def _writable_limit(root: Path) -> str:
    state = sysfs.read_cpufreq_state(root)
    sysfs.restore_state(root, state)
    return "zapis limitu działa"


def run_checks(root: Path) -> list[CheckResult]:
    root = Path(root)
    governors = sysfs.available_governors(root)

    def governor(name):
        return lambda: f"governor {name} dostępny" if name in governors else None

    def energy():
        return "licznik RAPL dostępny" if sysfs.read_energy_uj(root) is not None else None

    return [
        _check("cpufreq", lambda: f"{sysfs.read_cpufreq_state(root).max_khz} kHz maks."),
        _check("writable_limit", lambda: _writable_limit(root)),
        _check("temperature", lambda: f"{sysfs.read_temp_c(root):.1f} C"),
        _check("energy", energy),
        _check("performance", governor("performance")),
        _check("schedutil", governor("schedutil")),
        _check("powersave", governor("powersave")),
        _check("core_times", lambda: f"{len(sysfs.read_core_times(root))} rdzeni"),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/", help="katalog główny (domyślnie /)")
    args = parser.parse_args(argv)
    results = run_checks(Path(args.root))
    for result in results:
        status = "OK" if result.ok else "BRAK"
        print(f"[{status}] {result.name}: {result.detail}")
    return 1 if any(r.name in REQUIRED and not r.ok for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
