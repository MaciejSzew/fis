import csv

from experiments.run_experiment import RAW_COLUMNS
from fuzzy_cpu.controller import LOG_COLUMNS
from plots import plot_model, plot_results


def names(path):
    return {p.name for p in path.iterdir()}


def write_raw(path, energy):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, RAW_COLUMNS)
        writer.writeheader()
        for mode in ("fuzzy", "performance"):
            for repeat in range(3):
                writer.writerow({"mode": mode, "workload": "full", "repeat": repeat, "time_s": 60 + repeat,
                                 "energy_j": energy, "temp_max_c": 70, "temp_mean_c": 60})


def write_timeline(path):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(LOG_COLUMNS)
        for t in range(5):
            writer.writerow([t * 0.5, 50, 0, 60, 0, 100 - t, "", ""])


def test_model_plots_created(tmp_path):
    plot_model.main(["--out", str(tmp_path)])
    assert {"mf_load.png", "mf_trend.png", "mf_temp.png", "surface_load_temp.png",
            "surface_load_trend.png", "rules.csv", "mf_params.csv"} <= names(tmp_path)


def test_rules_table_has_all_rules(tmp_path):
    plot_model.main(["--out", str(tmp_path)])
    with (tmp_path / "rules.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 17
    assert rows[0]["load"] == "dowolne"


def test_mf_params_list_every_set(tmp_path):
    plot_model.main(["--out", str(tmp_path)])
    with (tmp_path / "mf_params.csv").open(encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 9


def test_results_plots_created(tmp_path):
    raw = tmp_path / "raw.csv"
    write_raw(raw, 500)
    out = tmp_path / "figures"
    assert plot_results.main([str(raw), "--out", str(out)]) == 0
    assert {"bars_time.png", "bars_energy.png", "bars_temp.png"} <= names(out)


def test_no_energy_plot_without_rapl(tmp_path):
    raw = tmp_path / "raw.csv"
    write_raw(raw, "")
    out = tmp_path / "figures"
    assert plot_results.main([str(raw), "--out", str(out)]) == 0
    assert "bars_time.png" in names(out)
    assert "bars_energy.png" not in names(out)


def test_timeline_plot_created(tmp_path):
    raw = tmp_path / "raw.csv"
    write_raw(raw, 500)
    log = tmp_path / "run.csv"
    write_timeline(log)
    out = tmp_path / "figures"
    plot_results.main([str(raw), "--timeline", str(log), "--out", str(out)])
    assert "timeline_bursty.png" in names(out)
