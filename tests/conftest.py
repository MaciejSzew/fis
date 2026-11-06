"""Sztuczny katalog root naśladujący /proc i /sys, żeby testy działały bez Linuksa."""
import shutil
from pathlib import Path

import pytest

CPUFREQ = Path("sys/devices/system/cpu/cpufreq")
HWMON = Path("sys/class/hwmon")
RAPL = Path("sys/class/powercap/intel-rapl_0")


def write_file(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{value}\n", encoding="utf-8")


def write_stat(root: Path, text: str) -> None:
    write_file(root / "proc/stat", text.rstrip("\n"))


def remove_rapl(root: Path) -> None:
    shutil.rmtree(root / RAPL)


def remove_hwmon(root: Path) -> None:
    shutil.rmtree(root / HWMON)


def set_available_governors(root: Path, names: str) -> None:
    for policy in (root / CPUFREQ).glob("policy*"):
        write_file(policy / "scaling_available_governors", names)


@pytest.fixture
def fake_root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    write_stat(root, "cpu 2 0 2 14 2 0 0 0 0 0\ncpu0 1 0 1 7 1 0 0 0 0 0\ncpu1 1 0 1 7 1 0 0 0 0 0")
    for name in ("policy0", "policy1"):
        policy = root / CPUFREQ / name
        write_file(policy / "cpuinfo_min_freq", 800000)
        write_file(policy / "cpuinfo_max_freq", 4000000)
        write_file(policy / "scaling_max_freq", 4000000)
        write_file(policy / "scaling_governor", "schedutil")
        write_file(policy / "scaling_available_governors", "performance schedutil powersave")
    write_file(root / HWMON / "hwmon0/name", "coretemp")
    write_file(root / HWMON / "hwmon0/temp1_input", 45000)
    write_file(root / HWMON / "hwmon0/temp2_input", 52000)
    write_file(root / RAPL / "energy_uj", 5000)
    write_file(root / RAPL / "max_energy_range_uj", 1000000)
    return root
