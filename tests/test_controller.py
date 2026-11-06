import csv

import pytest

from conftest import remove_hwmon, write_stat
from fuzzy_cpu import restore
from fuzzy_cpu.controller import LOG_COLUMNS, Controller, next_limit, update_signals
from fuzzy_cpu.sysfs import SensorError, read_cpufreq_state, set_limit_pct


def test_signals_first_cycle():
    assert update_signals(None, 70) == (70, 0)


def test_signals_smooth():
    assert update_signals(40, 80) == (60, 20)


def test_signals_trend_clipped():
    assert update_signals(0, 100, alpha=1.0) == (100, 50)


def test_limit_clamped_top():
    assert next_limit(95, 20, 30) == 100


def test_limit_clamped_bottom():
    assert next_limit(35, -20, 30) == 30


def test_limit_normal():
    assert next_limit(60, -5, 30) == 55


def make(fake_root, tmp_path, **kwargs):
    return Controller(fake_root, state_path=tmp_path / "s.json", **kwargs)


def test_start_sets_performance_and_stop_restores(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    c = make(fake_root, tmp_path)
    c.start()
    assert set(read_cpufreq_state(fake_root).governors.values()) == {"performance"}
    c.stop()
    assert read_cpufreq_state(fake_root) == original


def test_step_logs_row_and_applies_limit(fake_root, tmp_path):
    log = tmp_path / "logs" / "run.csv"
    c = make(fake_root, tmp_path, log_path=log)
    c.start()
    sample = c.step()  # obciążenie 0, trend 0, temperatura 52: tylko R7, czyli -10
    c.stop()
    rows = list(csv.DictReader(log.open(encoding="utf-8")))
    assert list(rows[0]) == LOG_COLUMNS
    assert float(rows[0]["delta_pct"]) == -10
    assert float(rows[0]["limit_pct"]) == 90
    assert sample["limit_pct"] == 90


def test_step_writes_limit_to_system(fake_root, tmp_path):
    c = make(fake_root, tmp_path)
    c.start()
    c.step()
    assert set(read_cpufreq_state(fake_root).limits.values()) == {3600000}
    c.stop()


def test_step_reacts_to_load(fake_root, tmp_path):
    c = make(fake_root, tmp_path)
    c.start()
    write_stat(fake_root, "cpu0 1001 0 1 7 1 0 0 0 0 0\ncpu1 1 0 1 7 1 0 0 0 0 0")
    assert c.step()["load_pct"] == 100
    c.stop()


def test_limit_never_below_hardware_minimum(fake_root, tmp_path):
    c = make(fake_root, tmp_path)
    c.start()
    for _ in range(30):
        sample = c.step()
    c.stop()
    assert sample["limit_pct"] == 20  # 800 MHz z 4000 MHz


def test_sensor_failure_restores_and_raises(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    c = make(fake_root, tmp_path, period_s=0)
    c.start()
    remove_hwmon(fake_root)
    with pytest.raises(SensorError):
        c.run(duration_s=1)
    assert read_cpufreq_state(fake_root) == original


def test_ctrl_c_restores(fake_root, tmp_path, monkeypatch):
    original = read_cpufreq_state(fake_root)
    c = make(fake_root, tmp_path, period_s=0)

    def interrupted():
        raise KeyboardInterrupt

    monkeypatch.setattr(c, "step", interrupted)
    c.run(duration_s=1)
    assert read_cpufreq_state(fake_root) == original


def test_run_stops_after_duration(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    make(fake_root, tmp_path, period_s=0.01).run(duration_s=0.05)
    assert read_cpufreq_state(fake_root) == original


def test_stop_removes_state_file(fake_root, tmp_path):
    c = make(fake_root, tmp_path)
    c.start()
    assert (tmp_path / "s.json").exists()
    c.stop()
    assert not (tmp_path / "s.json").exists()


def test_restore_cli_after_hard_kill(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    state = tmp_path / "s.json"
    Controller(fake_root, state_path=state).start()  # bez stop(), jak po kill -9
    assert restore.main(["--root", str(fake_root), "--state", str(state)]) == 0
    assert read_cpufreq_state(fake_root) == original
    assert not state.exists()


def test_restore_cli_without_state_file(fake_root, tmp_path):
    assert restore.main(["--root", str(fake_root), "--state", str(tmp_path / "brak.json")]) == 1


def test_restart_after_hard_kill_keeps_true_original(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    state = tmp_path / "s.json"
    first = Controller(fake_root, state_path=state)
    first.start()
    set_limit_pct(fake_root, 40)  # stan po awarii pierwszego uruchomienia
    second = Controller(fake_root, state_path=state)
    second.start()
    second.stop()
    assert read_cpufreq_state(fake_root) == original
