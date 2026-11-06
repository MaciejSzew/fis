from conftest import remove_rapl, set_available_governors
from fuzzy_cpu.preflight import main, run_checks


def failed(root):
    return [c.name for c in run_checks(root) if not c.ok]


def test_preflight_passes_on_complete_machine(fake_root):
    assert all(c.ok for c in run_checks(fake_root))


def test_preflight_reports_missing_rapl(fake_root):
    remove_rapl(fake_root)
    assert failed(fake_root) == ["energy"]


def test_preflight_reports_missing_schedutil(fake_root):
    set_available_governors(fake_root, "performance powersave")
    assert failed(fake_root) == ["schedutil"]


def test_preflight_fails_without_cpufreq(tmp_path):
    assert "cpufreq" in failed(tmp_path)


def test_cli_exit_code_ignores_optional_checks(fake_root, capsys):
    remove_rapl(fake_root)
    assert main(["--root", str(fake_root)]) == 0
    assert "energy" in capsys.readouterr().out


def test_cli_exit_code_fails_on_required_check(tmp_path, capsys):
    assert main(["--root", str(tmp_path)]) == 1
