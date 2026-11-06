"""Testy odtwarzające problemy znalezione w niezależnym przeglądzie."""
import csv
import json
import shutil
import signal
import subprocess
import sys
from dataclasses import asdict

import pytest

from conftest import CPUFREQ, HWMON, write_file
from emulator.cpu import CpuEmulator
from emulator.simulate import simulate_run
from experiments import run_experiment
from experiments.analyze import summarize
from experiments.run_experiment import RAW_COLUMNS, build_workloads, run_one
from fuzzy_cpu import controller as controller_module
from fuzzy_cpu import preflight, sysfs
from fuzzy_cpu.controller import LOG_COLUMNS, Controller
from fuzzy_cpu.sysfs import RestoreError, SensorError, read_cpufreq_state, set_governor, set_limit_pct

QUICK = [sys.executable, "-c", "pass"]


@pytest.fixture
def keep_signal_handlers():
    saved = signal.getsignal(signal.SIGTERM)
    yield
    signal.signal(signal.SIGTERM, saved)


def dirty(root):
    set_governor(root, "performance")
    set_limit_pct(root, 40)


# I1: po twardym zabiciu serii musi działać przywracanie


@pytest.mark.parametrize("mode", ["performance", "fuzzy"])
def test_state_file_exists_while_workload_runs(fake_root, tmp_path, monkeypatch, mode):
    state = tmp_path / "s.json"
    seen = []
    real_popen = subprocess.Popen

    def spy(*args, **kwargs):
        seen.append(state.exists())
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(run_experiment.subprocess, "Popen", spy)
    run_one(fake_root, mode, "w", 0, QUICK, state_path=state, period_s=0.01)
    assert seen == [True]
    assert not state.exists()


# I2: stary plik stanu nie może zniszczyć prawdziwych ustawień


@pytest.mark.parametrize("mode", ["performance", "fuzzy"])
def test_stale_state_file_keeps_true_original(fake_root, tmp_path, mode):
    original = read_cpufreq_state(fake_root)
    state = tmp_path / "s.json"
    state.write_text(json.dumps(asdict(original)), encoding="utf-8")
    dirty(fake_root)
    run_one(fake_root, mode, "w", 0, QUICK, state_path=state, period_s=0.01)
    assert read_cpufreq_state(fake_root) == original
    assert not state.exists()


# I3: awaria w start() też musi przywracać


def test_failed_start_restores_and_removes_state(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    (fake_root / "proc/stat").unlink()
    state = tmp_path / "s.json"
    with pytest.raises(SensorError):
        Controller(fake_root, state_path=state).run(duration_s=1)
    assert read_cpufreq_state(fake_root) == original
    assert not state.exists()


def test_unusable_log_path_restores(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    code = controller_module.main(["--root", str(fake_root), "--duration", "1", "--log", str(tmp_path),
                                   "--state", str(tmp_path / "s.json")])
    assert code == 1
    assert read_cpufreq_state(fake_root) == original


# I4: przywracanie nie może zatrzymać się na pierwszym błędzie


def failing_write(real, name):
    def write(path, value):
        if path.parent.name == "policy0" and path.name == name:
            raise OSError("odrzucony zapis")
        real(path, value)
    return write


def test_restore_continues_after_rejected_write(fake_root, monkeypatch):
    state = read_cpufreq_state(fake_root)
    dirty(fake_root)
    monkeypatch.setattr(sysfs, "_write_value", failing_write(sysfs._write_value, "scaling_max_freq"))
    with pytest.raises(RestoreError):
        sysfs.restore_state(fake_root, state)
    current = read_cpufreq_state(fake_root)
    assert current.limits["policy1"] == 4000000
    assert current.governors == {"policy0": "schedutil", "policy1": "schedutil"}


def test_restore_failure_is_reported_and_keeps_state_file(fake_root, tmp_path, monkeypatch, capsys):
    state = tmp_path / "s.json"
    write = failing_write(sysfs._write_value, "scaling_governor")
    real_stop = Controller.stop

    def stop_with_rejected_write(self):
        monkeypatch.setattr(sysfs, "_write_value", write)
        real_stop(self)

    monkeypatch.setattr(Controller, "stop", stop_with_rejected_write)
    code = controller_module.main(["--root", str(fake_root), "--duration", "0", "--state", str(state)])
    assert code == 2
    assert state.exists()
    assert "NIE" in capsys.readouterr().err


def test_restore_ignores_signals_while_writing(fake_root, monkeypatch):
    state = read_cpufreq_state(fake_root)
    dirty(fake_root)
    real = sysfs._write_value
    seen = []

    def spy(path, value):
        seen.append(signal.getsignal(signal.SIGINT))
        real(path, value)

    before = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(sysfs, "_write_value", spy)
    sysfs.restore_state(fake_root, state)
    assert set(seen) == {signal.SIG_IGN}
    assert signal.getsignal(signal.SIGINT) == before


def test_restore_without_permission_succeeds_when_nothing_changed(fake_root, monkeypatch):
    state = read_cpufreq_state(fake_root)

    def denied(_path, _value):
        raise PermissionError("brak roota")

    monkeypatch.setattr(sysfs, "_write_value", denied)
    sysfs.restore_state(fake_root, state)


def test_run_without_permission_leaves_no_state_file(fake_root, tmp_path, monkeypatch):
    def denied(_path, _value):
        raise PermissionError("brak roota")

    monkeypatch.setattr(sysfs, "_write_value", denied)
    state = tmp_path / "s.json"
    with pytest.raises(PermissionError):
        Controller(fake_root, state_path=state).run(duration_s=1)
    assert not state.exists()


# I6: pomiary o niewiarygodnych wartościach


@pytest.mark.parametrize("value", [0, -40000, 999999999])
def test_implausible_temperature_raises(fake_root, value):
    write_file(fake_root / HWMON / "hwmon0/temp1_input", value)
    write_file(fake_root / HWMON / "hwmon0/temp2_input", value)
    with pytest.raises(SensorError):
        sysfs.read_temp_c(fake_root)


def test_counters_going_backwards_raise():
    with pytest.raises(SensorError):
        sysfs.max_core_load({"cpu0": (500, 1000)}, {"cpu0": (100, 2000)})


def test_binary_garbage_in_stat_raises_sensor_error(fake_root):
    (fake_root / "proc/stat").write_bytes(b"\xff\xfe\x00cpu0")
    with pytest.raises(SensorError):
        sysfs.read_core_times(fake_root)


# I7: nieudane obciążenie nie może udawać pomiaru


def test_bursty_script_stops_on_failure():
    script = build_workloads()["bursty"][2]
    assert "|| exit 1" in script


def test_failing_workload_raises_and_restores(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    with pytest.raises(subprocess.CalledProcessError):
        run_one(fake_root, "performance", "w", 0, [sys.executable, "-c", "raise SystemExit(3)"],
                state_path=tmp_path / "s.json", period_s=0.01)
    assert read_cpufreq_state(fake_root) == original


def series_args(fake_root, tmp_path, *extra):
    return ["--root", str(fake_root), "--modes", "performance", "--workloads", "idle", "--repeats", "1",
            "--out", str(tmp_path / "raw.csv"), "--state", str(tmp_path / "s.json"),
            "--period", "0.01", "--cool-timeout", "0", "--soak", "0", *extra]


def test_series_reports_missing_program(fake_root, tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(run_experiment.WORKLOADS, "idle", ["brak-takiego-programu-xyz"])
    assert run_experiment.main(series_args(fake_root, tmp_path)) == 1
    assert "brak-takiego-programu-xyz" in capsys.readouterr().err


def test_series_reports_stress_ng_missing_from_script(monkeypatch):
    assert "stress-ng" in run_experiment.required_programs(build_workloads()["bursty"])


def test_series_reports_sensor_error_without_traceback(fake_root, tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(run_experiment.WORKLOADS, "idle", QUICK)
    shutil.rmtree(fake_root / HWMON)
    assert run_experiment.main(series_args(fake_root, tmp_path)) == 1
    assert "Błąd" in capsys.readouterr().err


# I8: równa praca w przebiegu bursty


def test_bursty_has_fixed_work_per_burst():
    assert "--cpu-ops 500" in build_workloads(full_ops=3000)["bursty"][2]


def test_emulated_bursty_takes_longer_when_limited(tmp_path):
    times = {}
    for pct in (100, 50):
        emulator = CpuEmulator(tmp_path / str(pct), seed=1)
        set_governor(emulator.root, "performance")
        set_limit_pct(emulator.root, pct)
        emulator.set_workload("bursty")
        while not emulator.finished:
            emulator.tick(0.5)
        times[pct] = emulator.finish_time_s
    assert times[100] == pytest.approx(120, abs=2)
    assert times[50] == pytest.approx(180, abs=2)


# I9: start po bezczynności pokazuje, jak szybko sterownik reaguje


def test_soak_runs_before_workload_and_is_not_measured(fake_root, tmp_path, monkeypatch):
    result = run_one(fake_root, "fuzzy", "w", 0, QUICK, state_path=tmp_path / "s.json",
                     period_s=0.01, soak_s=0.5)
    assert result["time_s"] < 0.45


def test_controller_steps_during_soak(fake_root, tmp_path, monkeypatch):
    steps = []
    real = Controller.step

    def spy(self):
        steps.append(1)
        return real(self)

    monkeypatch.setattr(Controller, "step", spy)
    run_one(fake_root, "fuzzy", "w", 0, QUICK, state_path=tmp_path / "s.json", period_s=0.01, soak_s=0.1)
    assert len(steps) >= 3


def test_simulated_fuzzy_needs_time_to_ramp_up_after_idle():
    fuzzy = simulate_run("fuzzy", "single", seed=1, soak_s=30)
    performance = simulate_run("performance", "single", seed=1, soak_s=30)
    assert fuzzy["time_s"] > performance["time_s"]


def test_simulation_energy_excludes_soak():
    short = simulate_run("performance", "single", seed=1, soak_s=0)
    long = simulate_run("performance", "single", seed=1, soak_s=30)
    assert long["energy_j"] == pytest.approx(short["energy_j"], rel=0.02)


# I10: czy częstotliwość naprawdę podąża za limitem


def test_preflight_detects_ignored_limit_write(fake_root, monkeypatch):
    monkeypatch.setattr(sysfs, "set_limit_pct", lambda _root, _pct: None)
    failed = [c.name for c in preflight.run_checks(fake_root) if not c.ok]
    assert failed == ["writable_limit"]


def test_preflight_leaves_settings_unchanged(fake_root):
    original = read_cpufreq_state(fake_root)
    preflight.run_checks(fake_root)
    assert read_cpufreq_state(fake_root) == original


def test_log_contains_real_frequency(fake_root, tmp_path):
    write_file(fake_root / CPUFREQ / "policy0/scaling_cur_freq", 1234000)
    log = tmp_path / "run.csv"
    c = Controller(fake_root, log_path=log, state_path=tmp_path / "s.json")
    c.start()
    c.step()
    c.stop()
    rows = list(csv.DictReader(log.open(encoding="utf-8")))
    assert "cur_khz" in LOG_COLUMNS
    assert float(rows[0]["cur_khz"]) == 1234000


def test_log_accepts_missing_real_frequency(fake_root, tmp_path):
    c = Controller(fake_root, state_path=tmp_path / "s.json")
    c.start()
    assert c.step()["cur_khz"] is None
    c.stop()


def test_emulator_log_frequency_follows_limit(tmp_path):
    log = tmp_path / "run.csv"
    simulate_run("fuzzy", "idle", seed=1, log_path=log)
    rows = list(csv.DictReader(log.open(encoding="utf-8")))
    assert float(rows[-1]["cur_khz"]) == pytest.approx(800000)


# I11: znaczenie powersave zależy od sterownika jądra


def test_preflight_reports_driver(fake_root):
    write_file(fake_root / CPUFREQ / "policy0/scaling_driver", "acpi-cpufreq")
    check = next(c for c in preflight.run_checks(fake_root) if c.name == "driver")
    assert check.ok and "acpi-cpufreq" in check.detail


def test_preflight_warns_that_powersave_is_dynamic(fake_root):
    write_file(fake_root / CPUFREQ / "policy0/scaling_driver", "intel_pstate")
    check = next(c for c in preflight.run_checks(fake_root) if c.name == "driver")
    assert check.ok and "powersave" in check.detail


# I13: luki w testach


def test_run_one_handles_energy_counter_wrap(fake_root, tmp_path, monkeypatch):
    values = iter([900])
    monkeypatch.setattr(run_experiment.sysfs, "read_energy_range_uj", lambda _root: 1000)
    monkeypatch.setattr(run_experiment.sysfs, "read_energy_uj", lambda _root: next(values, 100))
    result = run_one(fake_root, "performance", "w", 0, QUICK, state_path=tmp_path / "s.json", period_s=0.01)
    assert result["energy_j"] == pytest.approx(200 / 1e6)


def test_run_one_reports_mean_temperature(fake_root, tmp_path, monkeypatch):
    temps = iter([40.0])
    monkeypatch.setattr(run_experiment.sysfs, "read_temp_c", lambda _root: next(temps, 60.0))
    slow = [sys.executable, "-c", "import time; time.sleep(0.5)"]
    result = run_one(fake_root, "performance", "w", 0, slow, state_path=tmp_path / "s.json", period_s=0.1)
    assert result["temp_max_c"] == 60.0
    assert 40.0 < result["temp_mean_c"] < 60.0


def test_summary_uses_median_not_mean():
    rows = [{"mode": "a", "workload": "b", "time_s": t, "energy_j": 1, "temp_max_c": 1, "temp_mean_c": 1}
            for t in [1, 2, 3, 4, 100]]
    assert summarize(rows)[0]["time_s_median"] == 3


def test_sigterm_stops_controller_and_restores(fake_root, tmp_path, monkeypatch, keep_signal_handlers):
    original = read_cpufreq_state(fake_root)

    def raise_sigterm(self):
        signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(Controller, "step", raise_sigterm)
    code = controller_module.main(["--root", str(fake_root), "--duration", "5", "--period", "0",
                                   "--state", str(tmp_path / "s.json")])
    assert code == 0
    assert read_cpufreq_state(fake_root) == original


def test_sigterm_stops_series(fake_root, tmp_path, monkeypatch, keep_signal_handlers):
    monkeypatch.setitem(run_experiment.WORKLOADS, "idle", QUICK)

    def raise_sigterm(*_args, **_kwargs):
        signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(run_experiment, "run_one", raise_sigterm)
    assert run_experiment.main(series_args(fake_root, tmp_path)) == 130


def test_series_flushes_each_result(fake_root, tmp_path, monkeypatch, keep_signal_handlers):
    monkeypatch.setitem(run_experiment.WORKLOADS, "idle", QUICK)
    out = tmp_path / "raw.csv"
    sizes = []
    row = dict.fromkeys(RAW_COLUMNS, 1)

    def fake_run(*_args, **_kwargs):
        sizes.append(out.stat().st_size)
        return row

    monkeypatch.setattr(run_experiment, "run_one", fake_run)
    args = series_args(fake_root, tmp_path)
    args[args.index("--repeats") + 1] = "2"
    assert run_experiment.main(args) == 0
    assert sizes[1] > sizes[0]


def test_series_waits_for_cooling_and_passes_custom_ops(fake_root, tmp_path, monkeypatch, keep_signal_handlers):
    waits = []
    commands = []
    monkeypatch.setattr(run_experiment, "wait_until_cool", lambda *a, **k: waits.append(1))
    monkeypatch.setattr(run_experiment.shutil, "which", lambda _name: "x")

    def fake_run(_root, _mode, _workload, _repeat, command, *_args, **_kwargs):
        commands.append(command)
        return dict.fromkeys(RAW_COLUMNS, 1)

    monkeypatch.setattr(run_experiment, "run_one", fake_run)
    args = series_args(fake_root, tmp_path, "--full-ops", "777")
    args[args.index("--workloads") + 1] = "full"
    assert run_experiment.main(args) == 0
    assert waits == [1]
    assert "777" in commands[0]
