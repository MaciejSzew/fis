"""Model Sugeno rzędu zerowego: krok limitu częstotliwości z trzech wejść.

Wejścia: obciążenie [%], trend obciążenia [p.p./cykl], temperatura [°C].
Wyjście: zmiana limitu [% częstotliwości maksymalnej].
AND = min, wynik = średnia ważona wyjść reguł.
"""
from dataclasses import dataclass

LOAD_RANGE = (0.0, 100.0)
TREND_RANGE = (-50.0, 50.0)
TEMP_RANGE = (30.0, 100.0)

# Krotka 3-elementowa to trójkąt, 4-elementowa to trapez.
LOAD_SETS = {
    "niskie": (0, 0, 20, 50),
    "srednie": (20, 50, 80),
    "wysokie": (50, 80, 100, 100),
}
TREND_SETS = {
    "spada": (-50, -50, -20, 0),
    "staly": (-20, 0, 20),
    "rosnie": (0, 20, 50, 50),
}
TEMP_SETS = {
    "niska": (30, 30, 55, 70),
    "srednia": (55, 70, 85),
    "wysoka": (70, 85, 100, 100),
}


@dataclass(frozen=True)
class Rule:
    id: str
    temp: str
    load: str | None  # None oznacza „dowolne”
    trend: str | None
    output: float


@dataclass(frozen=True)
class FiredRule:
    id: str
    strength: float
    output: float


@dataclass(frozen=True)
class Scenario:
    name: str
    load: float
    trend: float
    temp: float
    expected_sign: int


RULES = [
    Rule("R1", "wysoka", None, None, -20),
    Rule("R2", "niska", "wysokie", None, 20),
    Rule("R3", "niska", "srednie", "rosnie", 10),
    Rule("R4", "niska", "srednie", "staly", 0),
    Rule("R5", "niska", "srednie", "spada", -5),
    Rule("R6", "niska", "niskie", "rosnie", 5),
    Rule("R7", "niska", "niskie", "staly", -10),
    Rule("R8", "niska", "niskie", "spada", -20),
    Rule("R9", "srednia", "wysokie", "rosnie", 10),
    Rule("R10", "srednia", "wysokie", "staly", 5),
    Rule("R11", "srednia", "wysokie", "spada", 0),
    Rule("R12", "srednia", "srednie", "rosnie", 5),
    Rule("R13", "srednia", "srednie", "staly", 0),
    Rule("R14", "srednia", "srednie", "spada", -5),
    Rule("R15", "srednia", "niskie", "rosnie", 0),
    Rule("R16", "srednia", "niskie", "staly", -10),
    Rule("R17", "srednia", "niskie", "spada", -20),
]

SCENARIOS = [
    Scenario("bezczynność", 5, 0, 40, -1),
    Scenario("start zadania", 40, 30, 45, 1),
    Scenario("pełne obciążenie, chłodno", 100, 0, 45, 1),
    Scenario("pełne obciążenie, gorąco", 100, 0, 95, -1),
    Scenario("praca stabilna", 50, 0, 60, 0),
    Scenario("koniec zadania", 20, -30, 60, -1),
]


def trimf(x: float, a: float, b: float, c: float) -> float:
    return trapmf(x, a, b, b, c)


def trapmf(x: float, a: float, b: float, c: float, d: float) -> float:
    if b <= x <= c:
        return 1.0
    if a < x < b:
        return (x - a) / (b - a)
    if c < x < d:
        return (d - x) / (d - c)
    return 0.0


def membership(value: float, params: tuple) -> float:
    return trimf(value, *params) if len(params) == 3 else trapmf(value, *params)


def _clip(value: float, bounds: tuple[float, float]) -> float:
    return min(max(value, bounds[0]), bounds[1])


def fire_rules(load: float, trend: float, temp: float) -> list[FiredRule]:
    load = _clip(load, LOAD_RANGE)
    trend = _clip(trend, TREND_RANGE)
    temp = _clip(temp, TEMP_RANGE)
    fired = []
    for rule in RULES:
        degrees = [membership(temp, TEMP_SETS[rule.temp])]
        if rule.load is not None:
            degrees.append(membership(load, LOAD_SETS[rule.load]))
        if rule.trend is not None:
            degrees.append(membership(trend, TREND_SETS[rule.trend]))
        strength = min(degrees)
        if strength > 0:
            fired.append(FiredRule(rule.id, strength, rule.output))
    return fired


def infer(load: float, trend: float, temp: float) -> float:
    fired = fire_rules(load, trend, temp)
    total = sum(rule.strength for rule in fired)
    return sum(rule.strength * rule.output for rule in fired) / total
