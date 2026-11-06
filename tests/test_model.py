import pytest

from fuzzy_cpu.model import RULES, SCENARIOS, fire_rules, infer, trapmf, trimf


def test_trimf_values():
    assert trimf(50, 20, 50, 80) == 1.0
    assert trimf(35, 20, 50, 80) == 0.5
    assert trimf(20, 20, 50, 80) == 0.0
    assert trimf(90, 20, 50, 80) == 0.0


def test_trapmf_values():
    assert trapmf(60, 50, 80, 100, 100) == pytest.approx(1 / 3)
    assert trapmf(90, 50, 80, 100, 100) == 1.0
    assert trapmf(40, 50, 80, 100, 100) == 0.0


def test_trapmf_left_shoulder_is_full_at_edge():
    assert trapmf(0, 0, 0, 20, 50) == 1.0


def test_trapmf_right_shoulder_is_full_at_edge():
    assert trapmf(100, 50, 80, 100, 100) == 1.0


@pytest.mark.parametrize("load,trend,temp,expected", [
    (100, 0, 30, 20.0),      # tylko R2
    (0, 0, 100, -20.0),      # tylko R1
    (35, 0, 30, -5.0),       # R7 i R4 po 0,5
    (100, 0, 77.5, -7.5),    # R1 i R10 po 0,5
    (50, 0, 62.5, 0.0),      # R4 i R13 po 0,5
])
def test_hand_computed(load, trend, temp, expected):
    assert infer(load, trend, temp) == pytest.approx(expected)


def test_has_17_rules():
    assert [rule.id for rule in RULES] == [f"R{i}" for i in range(1, 18)]


def test_fired_rule_strength_is_minimum_of_conditions():
    fired = {rule.id: rule for rule in fire_rules(35, 0, 30)}
    assert set(fired) == {"R4", "R7"}
    assert fired["R7"].strength == pytest.approx(0.5)
    assert fired["R7"].output == -10


def test_all_combinations_are_covered():
    for load in range(0, 101, 5):
        for trend in range(-50, 51, 5):
            for temp in range(30, 101, 5):
                assert fire_rules(load, trend, temp)


def test_output_within_range():
    assert all(
        -20 <= infer(load, trend, temp) <= 20
        for load in range(0, 101, 10)
        for trend in range(-50, 51, 10)
        for temp in range(30, 101, 10)
    )


def test_out_of_range_inputs_are_clipped():
    assert infer(150, 0, 20) == infer(100, 0, 30)


def test_more_heat_never_raises_limit():
    outs = [infer(100, 0, t) for t in range(30, 101)]
    assert all(b <= a + 1e-9 for a, b in zip(outs, outs[1:]))


@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.name)
def test_scenarios(s):
    out = infer(s.load, s.trend, s.temp)
    assert (out > 0.5) - (out < -0.5) == s.expected_sign
