import pytest

from demo.interactive import InteractiveSession, build_window
from emulator.cpu import CpuEmulator
from fuzzy_cpu import sysfs
from plots.style import apply_style


def measured_load(emulator, seconds=2.0):
    before = sysfs.read_core_times(emulator.root)
    for _ in range(int(seconds / 0.5)):
        emulator.tick(0.5)
    return sysfs.max_core_load(before, sysfs.read_core_times(emulator.root))


@pytest.fixture
def emu(tmp_path):
    emulator = CpuEmulator(tmp_path / "emu", seed=1)
    sysfs.set_governor(emulator.root, "performance")
    return emulator


@pytest.fixture
def session(tmp_path):
    created = InteractiveSession(tmp_path / "s", seed=1)
    yield created
    created.close()


def run(session, seconds):
    sample = None
    for _ in range(int(seconds / session.period_s)):
        sample = session.step()
    return sample


def test_manual_demand_sets_load_at_full_frequency(emu):
    emu.set_manual(demand_pct=50, cores=2)
    assert measured_load(emu) == pytest.approx(50, abs=2)


def test_manual_demand_loads_more_when_frequency_is_limited(emu):
    sysfs.set_limit_pct(emu.root, 50)
    emu.set_manual(demand_pct=40, cores=2)
    assert measured_load(emu) == pytest.approx(80, abs=2)


def test_manual_demand_cannot_exceed_full_load(emu):
    sysfs.set_limit_pct(emu.root, 25)
    emu.set_manual(demand_pct=90, cores=8)
    assert measured_load(emu) == pytest.approx(100, abs=1)


def test_manual_values_are_clipped(emu):
    emu.set_manual(demand_pct=500, cores=99)
    assert emu.manual_demand_pct == 100
    assert emu.manual_cores == emu.cores


def test_more_busy_cores_use_more_power(tmp_path):
    temps = {}
    for cores in (1, 8):
        emulator = CpuEmulator(tmp_path / str(cores), seed=1)
        sysfs.set_governor(emulator.root, "performance")
        emulator.set_manual(demand_pct=100, cores=cores)
        for _ in range(60):
            emulator.tick(0.5)
        temps[cores] = sysfs.read_temp_c(emulator.root)
    assert temps[8] > temps[1] + 20


def test_manual_workload_never_finishes(emu):
    emu.set_manual(demand_pct=50, cores=1)
    for _ in range(300):
        emu.tick(0.5)
    assert not emu.finished


def test_high_demand_raises_limit(session):
    run(session, 20)
    low = session.history[-1]["limit_pct"]
    session.set_inputs(demand_pct=100, cores=1)
    assert low == pytest.approx(20)
    assert run(session, 10)["limit_pct"] == 100


def test_low_demand_lowers_limit(session):
    session.set_inputs(demand_pct=100, cores=1)
    run(session, 10)
    session.set_inputs(demand_pct=0)
    assert run(session, 15)["limit_pct"] == pytest.approx(20)


def test_hot_room_makes_controller_lower_limit(session):
    session.set_inputs(demand_pct=100, cores=8)
    cool = run(session, 90)
    session.set_inputs(ambient_c=50)
    hot = run(session, 90)
    assert hot["temp_c"] > cool["temp_c"]
    assert hot["limit_pct"] < cool["limit_pct"]


def test_weak_cooling_makes_controller_lower_limit(tmp_path):
    limits = {}
    for thermal_r in (0.3, 1.5):
        created = InteractiveSession(tmp_path / str(thermal_r), seed=1)
        created.set_inputs(demand_pct=100, cores=8, thermal_r=thermal_r)
        limits[thermal_r] = run(created, 120)["limit_pct"]
        created.close()
    assert limits[1.5] < limits[0.3]


def test_close_restores_settings(tmp_path):
    created = InteractiveSession(tmp_path / "s", seed=1)
    root = created.emulator.root
    run(created, 1)
    created.close()
    assert set(sysfs.read_cpufreq_state(root).governors.values()) == {"schedutil"}


def test_close_can_be_called_twice(tmp_path):
    created = InteractiveSession(tmp_path / "s", seed=1)
    created.close()
    created.close()


def test_sliders_change_emulator_inputs(session):
    apply_style()
    window = build_window(session)
    window.sliders["demand_pct"].set_val(70)
    window.sliders["cores"].set_val(3)
    window.sliders["ambient_c"].set_val(40)
    window.sliders["thermal_r"].set_val(1.2)
    emulator = session.emulator
    assert emulator.manual_demand_pct == 70
    assert emulator.manual_cores == 3
    assert emulator.ambient_c == 40
    assert emulator.thermal_r == 1.2


def test_window_update_adds_sample_and_describes_rules(session):
    apply_style()
    window = build_window(session)
    window.update(0)
    assert len(session.history) == 1
    assert "R" in window.rules_text.get_text()
    assert "MHz" in window.status_text.get_text()
