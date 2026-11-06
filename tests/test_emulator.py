import csv

import pytest

from emulator.__main__ import main
from emulator.cpu import CpuEmulator
from emulator.simulate import simulate_run
from experiments.run_experiment import RAW_COLUMNS
from fuzzy_cpu import sysfs
from fuzzy_cpu.controller import Controller
from fuzzy_cpu.preflight import run_checks


@pytest.fixture
def emu(tmp_path):
    return CpuEmulator(tmp_path / "emu", cores=8, seed=1)


def run_for(emulator, seconds, dt=0.5):
    for _ in range(int(seconds / dt)):
        emulator.tick(dt)


def test_preflight_passes_on_emulator(emu):
    assert all(check.ok for check in run_checks(emu.root))


def test_sensors_read_emulated_files(emu):
    assert sysfs.read_temp_c(emu.root) == pytest.approx(emu.ambient_c, abs=2)
    assert sysfs.read_cpufreq_state(emu.root).max_khz == 4000000
    assert len(sysfs.read_core_times(emu.root)) == 8
    assert sysfs.read_energy_uj(emu.root) == 0


def test_full_workload_shows_as_high_load(emu):
    sysfs.set_governor(emu.root, "performance")
    emu.set_workload("full")
    before = sysfs.read_core_times(emu.root)
    run_for(emu, 2)
    assert sysfs.max_core_load(before, sysfs.read_core_times(emu.root)) > 95


def test_single_workload_loads_only_one_core(emu):
    sysfs.set_governor(emu.root, "performance")
    emu.set_workload("single")
    before = sysfs.read_core_times(emu.root)
    run_for(emu, 2)
    after = sysfs.read_core_times(emu.root)
    assert sysfs.max_core_load(before, after) > 95
    busy = [after[c][0] - before[c][0] for c in after]
    assert sum(1 for b in busy if b > 0.5 * max(busy)) == 1


def test_idle_workload_is_low_load(emu):
    sysfs.set_governor(emu.root, "performance")
    before = sysfs.read_core_times(emu.root)
    run_for(emu, 2)
    assert sysfs.max_core_load(before, sysfs.read_core_times(emu.root)) < 15


def test_lower_limit_slows_work_twice(tmp_path):
    times = {}
    for pct in (100, 50):
        emulator = CpuEmulator(tmp_path / str(pct), seed=1)
        sysfs.set_governor(emulator.root, "performance")
        sysfs.set_limit_pct(emulator.root, pct)
        emulator.set_workload("full")
        while not emulator.finished:
            emulator.tick(0.5)
        times[pct] = emulator.finish_time_s
    assert times[50] == pytest.approx(2 * times[100], rel=0.02)


def test_lower_limit_uses_less_energy_for_same_work(tmp_path):
    energy = {}
    for pct in (100, 50):
        emulator = CpuEmulator(tmp_path / str(pct), seed=1)
        sysfs.set_governor(emulator.root, "performance")
        sysfs.set_limit_pct(emulator.root, pct)
        emulator.set_workload("full")
        while not emulator.finished:
            emulator.tick(0.5)
        energy[pct] = sysfs.read_energy_uj(emulator.root)
    assert energy[50] < energy[100]


def test_temperature_rises_under_load_and_falls_after(emu):
    sysfs.set_governor(emu.root, "performance")
    start = sysfs.read_temp_c(emu.root)
    emu.set_workload("full")
    run_for(emu, 50)
    hot = sysfs.read_temp_c(emu.root)
    emu.set_workload("idle")
    run_for(emu, 50)
    assert hot > start + 30
    assert sysfs.read_temp_c(emu.root) < hot - 20


def test_powersave_runs_at_minimum_frequency(emu):
    sysfs.set_governor(emu.root, "powersave")
    emu.set_workload("full")
    run_for(emu, 1)
    assert emu.freq_khz == 800000


def test_schedutil_follows_load(emu):
    sysfs.set_governor(emu.root, "schedutil")
    run_for(emu, 2)
    low = emu.freq_khz
    emu.set_workload("full")
    run_for(emu, 2)
    assert low < 1500000
    assert emu.freq_khz == 4000000


def test_energy_counter_wraps(tmp_path):
    emulator = CpuEmulator(tmp_path / "e", energy_range_uj=1_000_000, seed=1)
    emulator.set_workload("full")
    sysfs.set_governor(emulator.root, "performance")
    run_for(emulator, 2)
    assert 0 <= sysfs.read_energy_uj(emulator.root) < 1_000_000


def test_unknown_workload_is_rejected(emu):
    with pytest.raises(ValueError):
        emu.set_workload("nieznane")


def test_controller_runs_unchanged_and_lowers_limit_when_idle(emu, tmp_path):
    controller = Controller(emu.root, state_path=tmp_path / "s.json", clock=lambda: emu.time_s)
    controller.start()
    for _ in range(20):
        emu.tick(0.5)
        sample = controller.step()
    controller.stop()
    assert sample["limit_pct"] < 50
    assert emu.freq_khz < 4000000


def test_simulation_row_has_experiment_columns():
    row = simulate_run("performance", "full", repeat=2, seed=1)
    assert list(row) == RAW_COLUMNS
    assert row["repeat"] == 2
    assert row["time_s"] == pytest.approx(60, rel=0.05)


def test_simulation_is_deterministic_for_seed():
    assert simulate_run("fuzzy", "bursty", seed=3) == simulate_run("fuzzy", "bursty", seed=3)


def test_simulation_rejects_unknown_mode():
    with pytest.raises(ValueError):
        simulate_run("nieznany", "full")


def test_fuzzy_runs_cooler_than_performance_at_full_load():
    fuzzy = simulate_run("fuzzy", "full", seed=1)
    performance = simulate_run("performance", "full", seed=1)
    assert fuzzy["temp_max_c"] < performance["temp_max_c"]
    assert fuzzy["time_s"] > performance["time_s"]


def test_fuzzy_uses_less_energy_than_performance_when_idle():
    fuzzy = simulate_run("fuzzy", "idle", seed=1)
    performance = simulate_run("performance", "idle", seed=1)
    assert fuzzy["energy_j"] < performance["energy_j"]


def test_compare_cli_writes_results(tmp_path, capsys):
    out = tmp_path / "raw.csv"
    code = main(["compare", "--modes", "fuzzy", "performance", "--workloads", "idle",
                 "--repeats", "2", "--out", str(out)])
    with out.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert code == 0
    assert len(rows) == 4
    assert list(rows[0]) == RAW_COLUMNS
    assert "SYMULACJA" in capsys.readouterr().out


def test_run_cli_writes_controller_log(tmp_path):
    log = tmp_path / "live.csv"
    code = main(["run", "--workload", "single", "--speed", "0", "--log", str(log), "--root", str(tmp_path / "r")])
    with log.open(encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) > 10
    assert code == 0
