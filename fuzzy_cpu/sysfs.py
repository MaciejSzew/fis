"""Odczyt stanu procesora z /proc i /sys oraz zapis limitu częstotliwości.

Każda funkcja dostaje katalog `root`, dzięki czemu ten sam kod działa
na prawdziwym systemie (root="/"), w testach i z emulatorem.
"""
from dataclasses import dataclass
from pathlib import Path

CPUFREQ_DIR = Path("sys/devices/system/cpu/cpufreq")
HWMON_DIR = Path("sys/class/hwmon")
# Linux używa intel-rapl:0; Windows nie dopuszcza ":" w nazwie, więc testy i emulator mają intel-rapl_0.
RAPL_DIRS = (Path("sys/class/powercap/intel-rapl:0"), Path("sys/class/powercap/intel-rapl_0"))
CPU_TEMP_CHIPS = {"coretemp", "k10temp", "zenpower"}


class SensorError(Exception):
    """Nie udało się odczytać wymaganego pomiaru."""


@dataclass
class CpufreqState:
    min_khz: int
    max_khz: int
    limits: dict[str, int]
    governors: dict[str, str]


def _read_int(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError) as exc:
        raise SensorError(f"nie można odczytać {path}: {exc}") from exc


def read_core_times(root: Path) -> dict[str, tuple[int, int]]:
    """Zwraca (busy, total) dla każdego rdzenia; busy nie obejmuje idle i iowait."""
    stat = Path(root) / "proc/stat"
    try:
        lines = stat.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SensorError(f"nie można odczytać {stat}: {exc}") from exc
    times = {}
    for line in lines:
        name, _, rest = line.partition(" ")
        if not (name.startswith("cpu") and name[3:].isdigit()):
            continue
        try:
            fields = [int(value) for value in rest.split()[:8]]
            total = sum(fields)
            times[name] = (total - fields[3] - fields[4], total)
        except (ValueError, IndexError) as exc:
            raise SensorError(f"błędny wiersz w {stat}: {line!r}") from exc
    if not times:
        raise SensorError(f"brak rdzeni w {stat}")
    return times


def max_core_load(prev: dict, cur: dict) -> float:
    """Obciążenie najbardziej zajętego rdzenia w procentach."""
    loads = [0.0]
    for core, (busy, total) in cur.items():
        if core not in prev:
            continue
        elapsed = total - prev[core][1]
        if elapsed > 0:
            loads.append(100.0 * (busy - prev[core][0]) / elapsed)
    return min(max(loads), 100.0)


def read_temp_c(root: Path) -> float:
    """Temperatura najgorętszego czujnika procesora w stopniach Celsjusza."""
    temps = []
    for chip in sorted((Path(root) / HWMON_DIR).glob("hwmon*")):
        try:
            name = (chip / "name").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if name in CPU_TEMP_CHIPS:
            temps += [_read_int(path) / 1000.0 for path in sorted(chip.glob("temp*_input"))]
    if not temps:
        raise SensorError("brak czujnika temperatury procesora")
    return max(temps)


def _read_optional_int(path: Path) -> int | None:
    try:
        return _read_int(path)
    except SensorError:
        return None


def _read_rapl(root: Path, filename: str) -> int | None:
    for rapl_dir in RAPL_DIRS:
        value = _read_optional_int(Path(root) / rapl_dir / filename)
        if value is not None:
            return value
    return None


def read_energy_uj(root: Path) -> int | None:
    return _read_rapl(root, "energy_uj")


def read_energy_range_uj(root: Path) -> int | None:
    return _read_rapl(root, "max_energy_range_uj")


def energy_delta_uj(prev: int, cur: int, max_range: int) -> int:
    """Przyrost energii z uwzględnieniem przepełnienia licznika."""
    return cur - prev if cur >= prev else max_range - prev + cur


def _policies(root: Path) -> list[Path]:
    return sorted((Path(root) / CPUFREQ_DIR).glob("policy*"))


def read_cpufreq_state(root: Path) -> CpufreqState:
    policies = _policies(root)
    if not policies:
        raise SensorError("brak cpufreq (maszyna wirtualna albo brak sterownika)")
    try:
        governors = {
            p.name: (p / "scaling_governor").read_text(encoding="utf-8").strip() for p in policies
        }
    except OSError as exc:
        raise SensorError(f"nie można odczytać governora: {exc}") from exc
    return CpufreqState(
        min_khz=_read_int(policies[0] / "cpuinfo_min_freq"),
        max_khz=_read_int(policies[0] / "cpuinfo_max_freq"),
        limits={p.name: _read_int(p / "scaling_max_freq") for p in policies},
        governors=governors,
    )


def available_governors(root: Path) -> set[str]:
    policies = _policies(root)
    if not policies:
        return set()
    try:
        return set((policies[0] / "scaling_available_governors").read_text(encoding="utf-8").split())
    except OSError:
        return set()


def set_limit_pct(root: Path, pct: float) -> None:
    max_khz = read_cpufreq_state(root).max_khz
    for policy in _policies(root):
        (policy / "scaling_max_freq").write_text(str(round(max_khz * pct / 100.0)), encoding="utf-8")


def set_governor(root: Path, name: str) -> None:
    for policy in _policies(root):
        (policy / "scaling_governor").write_text(name, encoding="utf-8")


def restore_state(root: Path, state: CpufreqState) -> None:
    for policy in _policies(root):
        (policy / "scaling_governor").write_text(state.governors[policy.name], encoding="utf-8")
        (policy / "scaling_max_freq").write_text(str(state.limits[policy.name]), encoding="utf-8")
