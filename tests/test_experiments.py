import csv
import sys

import pytest

from conftest import remove_rapl
from experiments.analyze import summarize
from experiments.run_experiment import RAW_COLUMNS, WORKLOADS, main, plan_runs, run_one, wait_until_cool
from fuzzy_cpu.sysfs import read_cpufreq_state

QUICK = [sys.executable, "-c", "pass"]


def row(mode, workload, **values):
    base = {"mode": mode, "workload": workload, "repeat": 0, "time_s": 1,
            "energy_j": 1, "temp_max_c": 50, "temp_mean_c": 45}
    return {**base, **values}


def test_workloads_are_the_four_planned():
    assert set(WORKLOADS) == {"full", "single", "bursty", "idle"}


def test_plan_is_full_product():
    runs = plan_runs(["fuzzy", "schedutil"], ["full", "idle"], 5, {"performance", "schedutil"})
    assert len(runs) == 20 and len(set(runs)) == 20


def test_plan_skips_missing_governor(capsys):
    runs = plan_runs(["fuzzy", "schedutil"], ["full"], 1, {"performance", "powersave"})
    assert {r[0] for r in runs} == {"fuzzy"}
    assert "schedutil" in capsys.readouterr().out


def test_fuzzy_needs_performance_governor():
    assert plan_runs(["fuzzy"], ["full"], 1, {"powersave"}) == []


def test_plan_is_shuffled_and_reproducible():
    available = {"performance", "powersave"}
    a = plan_runs(["fuzzy", "powersave"], ["full", "idle"], 5, available)
    assert a == plan_runs(["fuzzy", "powersave"], ["full", "idle"], 5, available)
    assert a != sorted(a)


def test_summary_median_and_iqr():
    rows = [row("fuzzy", "full", time_s=t, energy_j="") for t in [1, 2, 3, 4, 5]]
    s = summarize(rows)[0]
    assert s["time_s_median"] == 3 and s["time_s_iqr"] == 2
    assert s["energy_j_median"] is None


def test_summary_groups_by_mode_and_workload():
    rows = [row("fuzzy", "full"), row("fuzzy", "idle"), row("powersave", "full")]
    assert len(summarize(rows)) == 3


@pytest.mark.parametrize("mode", ["fuzzy", "performance"])
def test_run_one_returns_row_and_restores_system(fake_root, tmp_path, mode):
    original = read_cpufreq_state(fake_root)
    result = run_one(fake_root, mode, "w", 0, QUICK, state_path=tmp_path / "s.json", period_s=0.01)
    assert set(result) == set(RAW_COLUMNS)
    assert result["temp_max_c"] == 52.0
    assert result["energy_j"] == 0
    assert read_cpufreq_state(fake_root) == original


def test_run_one_without_rapl_leaves_energy_empty(fake_root, tmp_path):
    remove_rapl(fake_root)
    result = run_one(fake_root, "performance", "w", 0, QUICK, state_path=tmp_path / "s.json", period_s=0.01)
    assert result["energy_j"] == ""


def test_run_one_restores_when_workload_fails_to_start(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    with pytest.raises(OSError):
        run_one(fake_root, "fuzzy", "w", 0, ["brak-takiego-programu-xyz"], state_path=tmp_path / "s.json")
    assert read_cpufreq_state(fake_root) == original


def test_wait_until_cool_returns_at_once_when_cool(fake_root):
    assert wait_until_cool(fake_root, idle_temp_c=60, timeout_s=0) is True


def test_wait_until_cool_gives_up_after_timeout(fake_root):
    assert wait_until_cool(fake_root, idle_temp_c=30, timeout_s=0) is False


def test_series_writes_each_result_immediately(fake_root, tmp_path, monkeypatch):
    monkeypatch.setitem(WORKLOADS, "idle", QUICK)
    out = tmp_path / "raw.csv"
    code = main(["--root", str(fake_root), "--modes", "performance", "powersave", "--workloads", "idle",
                 "--repeats", "2", "--out", str(out), "--state", str(tmp_path / "s.json"),
                 "--period", "0.01", "--cool-timeout", "0", "--soak", "0"])
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert code == 0
    assert len(rows) == 4
    assert list(rows[0]) == RAW_COLUMNS
