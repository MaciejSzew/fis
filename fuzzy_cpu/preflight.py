"""Sprawdza, czy komputer nadaje się do uruchomienia sterownika."""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from fuzzy_cpu import sysfs

REQUIRED = {"cpufreq", "writable_limit", "temperature", "performance"}
DYNAMIC_POWERSAVE_DRIVERS = {"intel_pstate", "amd-pstate-epp"}
LIMIT_TOLERANCE = 0.1


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def _check(name, func) -> CheckResult:
    """func zwraca opis sukcesu; wyjątek albo None oznacza niepowodzenie."""
    try:
        detail = func()
    except (OSError, sysfs.SensorError, sysfs.RestoreError) as exc:
        return CheckResult(name, False, str(exc))
    return CheckResult(name, detail is not None, detail or "niedostępne")


def _writable_limit(root: Path) -> str:
    """Próbnie obniża limit i sprawdza, czy system go przyjął. Na końcu przywraca ustawienia."""
    state = sysfs.read_cpufreq_state(root)
    target = (state.min_khz + state.max_khz) / 2
    try:
        sysfs.set_limit_pct(root, 100.0 * target / state.max_khz)
        limits = sysfs.read_cpufreq_state(root).limits.values()
    finally:
        sysfs.restore_state(root, state)
    if any(abs(limit - target) > LIMIT_TOLERANCE * target for limit in limits):
        raise sysfs.SensorError(f"system nie przyjął limitu {target:.0f} kHz: {sorted(limits)}")
    return "zapis limitu działa"


def _driver(root: Path) -> str:
    driver = sysfs.read_driver(root) or "nieznany"
    if driver in DYNAMIC_POWERSAVE_DRIVERS:
        return f"{driver}: powersave działa dynamicznie, a nie na minimalnej częstotliwości"
    return driver


def run_checks(root: Path) -> list[CheckResult]:
    root = Path(root)
    governors = sysfs.available_governors(root)

    def governor(name):
        return lambda: f"governor {name} dostępny" if name in governors else None

    def energy():
        return "licznik RAPL dostępny" if sysfs.read_energy_uj(root) is not None else None

    return [
        _check("cpufreq", lambda: f"{sysfs.read_cpufreq_state(root).max_khz} kHz maks."),
        _check("driver", lambda: _driver(root)),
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
