import sys

import pytest

from conftest import HWMON, write_file, write_stat
from fuzzy_cpu.sysfs import (
    SensorError,
    available_governors,
    energy_delta_uj,
    max_core_load,
    read_core_times,
    read_cpufreq_state,
    read_energy_range_uj,
    read_energy_uj,
    read_temp_c,
    restore_state,
    set_governor,
    set_limit_pct,
)


def test_parses_core_line(fake_root):
    write_stat(fake_root, "cpu 1 1 1 1 1 0 0 0 0 0\ncpu0 100 0 100 700 100 0 0 0 0 0\n")
    assert read_core_times(fake_root) == {"cpu0": (200, 1000)}


def test_missing_stat_raises(tmp_path):
    with pytest.raises(SensorError):
        read_core_times(tmp_path)


def test_single_thread_is_high_load():
    prev = {f"cpu{i}": (0, 1000) for i in range(8)}
    cur = {f"cpu{i}": (0, 2000) for i in range(8)}
    cur["cpu3"] = (1000, 2000)
    assert max_core_load(prev, cur) == 100.0


def test_load_uses_busiest_core():
    prev = {"cpu0": (100, 1000), "cpu1": (100, 1000)}
    cur = {"cpu0": (600, 2000), "cpu1": (350, 2000)}
    assert max_core_load(prev, cur) == 50.0


def test_load_without_elapsed_time_is_zero():
    assert max_core_load({"cpu0": (5, 10)}, {"cpu0": (5, 10)}) == 0.0


def test_temp_is_hottest_sensor(fake_root):
    assert read_temp_c(fake_root) == 52.0


def test_temp_ignores_other_hwmon_chips(fake_root):
    write_file(fake_root / HWMON / "hwmon1/name", "nvme")
    write_file(fake_root / HWMON / "hwmon1/temp1_input", 90000)
    assert read_temp_c(fake_root) == 52.0


def test_missing_temp_raises(tmp_path):
    with pytest.raises(SensorError):
        read_temp_c(tmp_path)


def test_garbage_temp_raises(fake_root):
    write_file(fake_root / HWMON / "hwmon0/temp1_input", "abc")
    with pytest.raises(SensorError):
        read_temp_c(fake_root)


def test_energy_values_are_read(fake_root):
    assert read_energy_uj(fake_root) == 5000
    assert read_energy_range_uj(fake_root) == 1000000


@pytest.mark.skipif(sys.platform == "win32", reason="Windows nie dopuszcza dwukropka w nazwie")
def test_energy_uses_linux_directory_name(tmp_path):
    write_file(tmp_path / "sys/class/powercap/intel-rapl:0/energy_uj", 7)
    assert read_energy_uj(tmp_path) == 7


def test_missing_energy_is_none(tmp_path):
    assert read_energy_uj(tmp_path) is None
    assert read_energy_range_uj(tmp_path) is None


def test_energy_normal_delta():
    assert energy_delta_uj(100, 900, 1000) == 800


def test_energy_counter_wrap():
    assert energy_delta_uj(900, 100, 1000) == 200


def test_state_reads_limits_and_governors(fake_root):
    state = read_cpufreq_state(fake_root)
    assert (state.min_khz, state.max_khz) == (800000, 4000000)
    assert state.limits == {"policy0": 4000000, "policy1": 4000000}
    assert state.governors == {"policy0": "schedutil", "policy1": "schedutil"}


def test_state_without_cpufreq_raises(tmp_path):
    with pytest.raises(SensorError):
        read_cpufreq_state(tmp_path)


def test_available_governors(fake_root):
    assert available_governors(fake_root) == {"performance", "schedutil", "powersave"}


def test_set_limit_writes_khz_to_all_policies(fake_root):
    set_limit_pct(fake_root, 50)
    state = read_cpufreq_state(fake_root)
    assert set(state.limits.values()) == {2000000}


def test_set_governor_on_all_policies(fake_root):
    set_governor(fake_root, "performance")
    assert set(read_cpufreq_state(fake_root).governors.values()) == {"performance"}


def test_restore_returns_to_original(fake_root):
    state = read_cpufreq_state(fake_root)
    set_limit_pct(fake_root, 50)
    set_governor(fake_root, "performance")
    restore_state(fake_root, state)
    assert read_cpufreq_state(fake_root) == state
