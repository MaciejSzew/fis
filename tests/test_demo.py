from demo.live import read_new_rows, top_rules
from fuzzy_cpu.controller import LOG_COLUMNS


def write_log(path, rows):
    lines = [",".join(LOG_COLUMNS)] + [f"{i},50,0,45,5,60,100,3000000" for i in range(rows)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def append_log(path, rows):
    with path.open("a", encoding="utf-8") as handle:
        for i in range(rows):
            handle.write(f"{i + 10},50,0,45,5,60,100,3000000\n")


def append_raw(path, text):
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(text)


def test_reads_only_new_rows(tmp_path):
    f = tmp_path / "l.csv"
    write_log(f, rows=2)
    rows, off = read_new_rows(f, 0)
    assert len(rows) == 2
    append_log(f, rows=1)
    rows, _ = read_new_rows(f, off)
    assert len(rows) == 1
    assert rows[0]["t_s"] == 10.0


def test_ignores_partial_last_line(tmp_path):
    f = tmp_path / "l.csv"
    write_log(f, rows=1)
    append_raw(f, "12.5,50")
    rows, off = read_new_rows(f, 0)
    assert len(rows) == 1
    append_raw(f, ",0,45,5,60,100,3000000\n")
    rows, _ = read_new_rows(f, off)
    assert len(rows) == 1
    assert rows[0]["t_s"] == 12.5


def test_missing_file_gives_no_rows(tmp_path):
    assert read_new_rows(tmp_path / "brak.csv", 0) == ([], 0)


def test_empty_energy_field_is_accepted(tmp_path):
    f = tmp_path / "l.csv"
    f.write_text(",".join(LOG_COLUMNS) + "\n1,50,0,45,5,60,,\n", encoding="utf-8")
    rows, _ = read_new_rows(f, 0)
    assert rows[0]["energy_uj"] is None


def test_top_rules_names_active_rule():
    assert top_rules(100, 0, 30)[0].startswith("R2")


def test_top_rules_strongest_first():
    described = top_rules(100, 0, 75)  # temp. 75: średnia 2/3, wysoka 1/3
    assert described[0].startswith("R10")
    assert described[1].startswith("R1 ")
