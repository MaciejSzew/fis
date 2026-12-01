"""Rozmyty sterownik taktowania CPU na emulowanym procesorze.

Uruchom: python fis_cpu.py            (okno z suwakami)
         python fis_cpu.py --analiza  (scenariusze, wykresy i porównanie zapisane w katalogu wyniki/)

Model Sugeno rzędu zerowego co 0,5 s zmienia maksymalne taktowanie procesora.
Wejścia: wykorzystanie procesora [%], zmiana wykorzystania [p.p. na 0,5 s],
temperatura CPU prognozowana za 5 s [°C].
Wyjście: zmiana maksymalnego taktowania [% z 3800 MHz]. AND = min, wynik = średnia ważona.

Suwakami zmieniasz warunki pracy emulowanego procesora, a okno pokazuje na żywo
przebiegi, stopnie przynależności wejść i siłę każdej reguły.
"""
import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Slider

# ============================== MODEL ROZMYTY ==============================

# Krotka 3-elementowa to trójkąt, 4-elementowa to trapez.
INPUTS = {
    "load": ("Wykorzystanie procesora [%]", (0, 100), {
        "niskie": (0, 0, 20, 50),
        "średnie": (20, 50, 80),
        "wysokie": (50, 80, 100, 100),
    }),
    "trend": ("Zmiana wykorzystania [p.p. na 0,5 s]", (-50, 50), {
        "spada": (-50, -50, -20, 0),
        "stały": (-20, 0, 20),
        "rośnie": (0, 20, 50, 50),
    }),
    "temp": ("Temperatura CPU, prognoza za 5 s [°C]", (30, 100), {
        "niska": (30, 30, 55, 70),
        "średnia": (55, 70, 85),
        "wysoka": (70, 85, 100, 100),
    }),
}

# (temperatura CPU, wykorzystanie, zmiana wykorzystania, zmiana maks. taktowania [%]); None oznacza „dowolne”.
RULES = [
    ("wysoka", None, None, -20),
    ("niska", "wysokie", None, 20),
    ("niska", "średnie", "rośnie", 10),
    ("niska", "średnie", "stały", 0),
    ("niska", "średnie", "spada", -5),
    ("niska", "niskie", "rośnie", 5),
    ("niska", "niskie", "stały", -10),
    ("niska", "niskie", "spada", -20),
    ("średnia", "wysokie", "rośnie", 10),
    ("średnia", "wysokie", "stały", 5),
    ("średnia", "wysokie", "spada", 0),
    ("średnia", "średnie", "rośnie", 5),
    ("średnia", "średnie", "stały", 0),
    ("średnia", "średnie", "spada", -5),
    ("średnia", "niskie", "rośnie", 0),
    ("średnia", "niskie", "stały", -10),
    ("średnia", "niskie", "spada", -20),
]


def membership(x, params):
    """Stopień przynależności do zbioru trójkątnego (a, b, c) albo trapezowego (a, b, c, d)."""
    a, b, c, d = params if len(params) == 4 else (params[0], params[1], params[1], params[2])
    if b <= x <= c:
        return 1.0
    if a < x < b:
        return (x - a) / (b - a)
    if c < x < d:
        return (d - x) / (d - c)
    return 0.0


def degree(name, value, set_name):
    _, (low, high), sets = INPUTS[name]
    return membership(min(max(value, low), high), sets[set_name])


def rule_strengths(load, trend, temp):
    """Siła każdej reguły: minimum stopni przynależności jej przesłanek."""
    strengths = []
    for temp_set, load_set, trend_set, _ in RULES:
        degrees = [degree("temp", temp, temp_set)]
        if load_set:
            degrees.append(degree("load", load, load_set))
        if trend_set:
            degrees.append(degree("trend", trend, trend_set))
        strengths.append(min(degrees))
    return strengths


def infer(load, trend, temp):
    """Wyjście Sugeno: średnia wyjść reguł ważona ich siłą."""
    strengths = rule_strengths(load, trend, temp)
    total = sum(strengths)
    if total == 0:  # przy obecnych regułach niemożliwe: pokrywają całą przestrzeń wejść
        return 0.0
    return sum(s * rule[3] for s, rule in zip(strengths, RULES)) / total


# ============================ EMULATOR PROCESORA ============================

class Cpu:
    """Prosty model: napięcie rośnie z częstotliwością, moc ~ C·V²·f, temperatura dąży do T_ot + R·P.

    Wzorowany na AMD Ryzen 7 7700: 8 rdzeni, taktowanie bazowe 3,8 GHz, TDP 65 W, Tj,max 95°C.
    Boost (do 5,3 GHz) jest pominięty: przy pełnym obciążeniu 3,8 GHz daje 65 W.

    Parametry są przyjęte, a nie zmierzone: to symulacja, a nie pomiar prawdziwego procesora.
    """
    CORES = 8
    MIN_MHZ, MAX_MHZ = 800, 3800
    V_MIN, V_MAX = 0.7, 1.2
    IDLE_W = 5.0
    CAPACITANCE = 1.37  # W / (V² · GHz) na rdzeń: 5 W + 8 · 1,37 · 1,2² · 3,8 ≈ 65 W
    TAU_S = 20.0
    BACKGROUND = 0.03  # procesy w tle jako ułamek mocy rdzenia przy f_max

    def __init__(self):
        self.limit_pct = 100.0
        self.temp_c = 30.0
        self.load_pct = 0.0
        self.power_w = self.IDLE_W
        # warunki pracy zmieniane suwakami
        self.demand_pct = 0.0  # procent mocy rdzenia przy częstotliwości maksymalnej
        self.busy_cores = 8
        self.ambient_c = 30.0
        self.thermal_r = 0.9  # K/W: im więcej, tym słabsze chłodzenie

    @property
    def freq_mhz(self):
        return max(self.MIN_MHZ, self.MAX_MHZ * self.limit_pct / 100)

    def tick(self, dt):
        speed = self.freq_mhz / self.MAX_MHZ
        # Przy niższej częstotliwości to samo zapotrzebowanie daje większe obciążenie.
        busy = min(max(self.demand_pct / 100, self.BACKGROUND) / speed, 1.0)
        idle = min(self.BACKGROUND / speed, 1.0)
        utils = [busy] * self.busy_cores + [idle] * (self.CORES - self.busy_cores)
        self.load_pct = 100 * max(utils)

        span = (self.freq_mhz - self.MIN_MHZ) / (self.MAX_MHZ - self.MIN_MHZ)
        volt = self.V_MIN + (self.V_MAX - self.V_MIN) * span
        self.power_w = self.IDLE_W + sum(self.CAPACITANCE * volt**2 * self.freq_mhz / 1000 * u for u in utils)
        target = self.ambient_c + self.thermal_r * self.power_w
        self.temp_c += (target - self.temp_c) * dt / self.TAU_S


# ================================ STEROWNIK ================================

PREDICT_S = 5.0  # horyzont prognozy temperatury (wynik strojenia; 0 = wersja przed strojeniem)


class Controller:
    """Co cykl: wygładza obciążenie, liczy trend, prognozuje temperaturę, pyta model o zmianę i przesuwa limit.

    Temperatura reaguje na zmianę taktowania z opóźnieniem (stała czasowa radiatora 20 s), więc sterownik
    patrzący na bieżącą temperaturę przeregulowuje i oscyluje. Dlatego model dostaje temperaturę
    prognozowaną: T + PREDICT_S · dT/dt (ekstrapolacja liniowa z dwóch ostatnich pomiarów).
    """

    def __init__(self, cpu, alpha=0.5, predict_s=PREDICT_S, period_s=0.5):
        self.cpu = cpu
        self.alpha = alpha
        self.predict_s = predict_s
        self.period_s = period_s
        self.load = None
        self.prev_temp = None

    def step(self):
        raw = self.cpu.load_pct
        if self.load is None:
            self.load, trend = raw, 0.0
        else:
            previous = self.load
            self.load = self.alpha * raw + (1 - self.alpha) * previous
            trend = min(max(self.load - previous, -50), 50)
        measured = self.cpu.temp_c
        rate = 0.0 if self.prev_temp is None else (measured - self.prev_temp) / self.period_s
        self.prev_temp = measured
        temp = measured + self.predict_s * rate
        delta = infer(self.load, trend, temp)
        min_pct = 100 * Cpu.MIN_MHZ / Cpu.MAX_MHZ
        self.cpu.limit_pct = min(max(self.cpu.limit_pct + delta, min_pct), 100)
        return {"load": self.load, "trend": trend, "temp": temp, "temp_measured": measured,
                "delta": delta, "limit": self.cpu.limit_pct}


# ================================== OKNO ==================================

PERIOD_S = 0.5
WINDOW_S = 90
COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]
SLIDERS = [  # pole emulatora, etykieta, min, max, start, krok
    ("demand_pct", "Zapotrzebowanie na moc [%]", 0, 100, 0, 1),
    ("busy_cores", "Zajęte rdzenie", 1, 8, 8, 1),
    ("ambient_c", "Temperatura otoczenia [°C]", 10, 50, 30, 1),
    ("thermal_r", "Słabość chłodzenia [K/W]", 0.3, 1.5, 0.9, 0.05),
]


def rule_label(rule):
    temp_set, load_set, trend_set, output = rule
    parts = [f"temp. CPU {temp_set}"]
    if load_set:
        parts.append(f"wykorzystanie {load_set}")
    if trend_set:
        parts.append(trend_set)
    return ", ".join(parts) + f"  →  {output:+d}%"


def main():
    cpu = Cpu()
    controller = Controller(cpu)
    history = {"t": [], "load": [], "limit": [], "temp": []}

    fig = plt.figure(figsize=(15, 9))
    fig.suptitle("Rozmyty sterownik taktowania CPU (Sugeno), symulacja w emulatorze")
    grid = fig.add_gridspec(3, 3, left=0.05, right=0.98, top=0.88, bottom=0.30,
                            hspace=0.8, wspace=0.18, width_ratios=[1.2, 1, 1.3])

    # Lewa kolumna: przebiegi w czasie.
    series_axes = {}
    series_lines = {}
    for row, (key, title, ylim) in enumerate([("load", "Wykorzystanie procesora [%]", (0, 105)),
                                              ("limit", "Maksymalne taktowanie [MHz]", (0, 4000)),
                                              ("temp", "Temperatura CPU [°C]", (10, 110))]):
        ax = fig.add_subplot(grid[row, 0])
        series_lines[key] = ax.plot([], [], color=COLORS[0], lw=2)[0]
        ax.set(title=title, ylim=ylim, xlim=(0, WINDOW_S))
        ax.grid(alpha=0.3)
        series_axes[key] = ax
    series_axes["temp"].set_xlabel("Czas [s]")

    # Środkowa kolumna: funkcje przynależności z bieżącą wartością wejścia.
    markers = {}
    for row, (name, (title, bounds, sets)) in enumerate(INPUTS.items()):
        ax = fig.add_subplot(grid[row, 1])
        xs = np.linspace(*bounds, 300)
        for (set_name, params), color in zip(sets.items(), COLORS):
            ax.plot(xs, [membership(x, params) for x in xs], color=color, label=set_name)
        legend = ax.legend(fontsize=9, ncols=3, loc="lower center", bbox_to_anchor=(0.5, 1.0),
                           frameon=False, handlelength=1.2)
        markers[name] = (ax.axvline(bounds[0], color="black", lw=1.5, ls="--"),
                         ax.set_title(title, pad=22), legend)
        ax.set(xlim=bounds, ylim=(0, 1.08))
        ax.grid(alpha=0.3)

    # Prawa kolumna: siła reguł.
    rules_ax = fig.add_subplot(grid[:, 2])
    outputs = [rule[3] for rule in RULES]
    bar_colors = ["#2a78d6" if o < 0 else "#eb6834" if o > 0 else "#999999" for o in outputs]
    bars = rules_ax.barh(range(len(RULES)), [0] * len(RULES), color=bar_colors, alpha=0.45)
    rules_ax.set_yticks(range(len(RULES)), [f"R{i + 1}" for i in range(len(RULES))], fontsize=9)
    for i, rule in enumerate(RULES):
        rules_ax.text(0.01, i, rule_label(rule), va="center", fontsize=8.5)
    rules_ax.set_ylim(len(RULES) - 0.5, -0.5)
    rules_ax.set(xlim=(0, 1), xlabel="Siła reguły (min przesłanek)")
    rules_ax.grid(axis="x", alpha=0.3)
    result_text = rules_ax.set_title("")

    status = fig.text(0.06, 0.235, "", fontsize=11)

    sliders = []
    for row, (field, label, low, high, start, step) in enumerate(SLIDERS):
        ax = fig.add_axes([0.25, 0.17 - row * 0.045, 0.5, 0.025])
        slider = Slider(ax, label, low, high, valinit=start, valstep=step, color=COLORS[0])
        slider.on_changed(lambda value, field=field: setattr(cpu, field, int(value) if field == "busy_cores" else value))
        sliders.append(slider)  # referencje muszą żyć, inaczej suwaki przestają działać

    def update(_frame):
        cpu.tick(PERIOD_S)
        sample = controller.step()
        t = len(history["t"]) * PERIOD_S
        history["t"].append(t)
        for key in ("load", "limit", "temp"):
            value = {"limit": cpu.freq_mhz, "temp": sample["temp_measured"]}.get(key, sample[key])
            history[key].append(value)
            series_lines[key].set_data(history["t"], history[key])
            series_axes[key].set_xlim(max(0, t - WINDOW_S), max(WINDOW_S, t))

        for name, (line, title, legend) in markers.items():
            value = sample[name]
            line.set_xdata([value, value])
            title.set_text(f"{INPUTS[name][0]} = {value:.1f}")
            for text, set_name in zip(legend.get_texts(), INPUTS[name][2]):
                text.set_text(f"{set_name} {degree(name, value, set_name):.2f}")

        for bar, strength in zip(bars, rule_strengths(sample["load"], sample["trend"], sample["temp"])):
            bar.set_width(strength)
        delta = round(sample["delta"], 1) + 0.0  # + 0.0 zamienia −0.0 na 0.0
        result_text.set_text(f"Wyjście: maksymalne taktowanie {delta:+.1f}% "
                             f"({round(delta * Cpu.MAX_MHZ / 100) + 0:+d} MHz)\n"
                             f"(średnia wyjść reguł ważona ich siłą)")
        status.set_text(f"Taktowanie {cpu.freq_mhz:.0f} z maks. {Cpu.MAX_MHZ} MHz   |   "
                        f"moc {cpu.power_w:.0f} W")

    _animation = FuncAnimation(fig, update, interval=PERIOD_S * 1000, cache_frame_data=False)
    plt.show()


# ================================= ANALIZA =================================

OUT_DIR = Path("wyniki")

# nazwa, wykorzystanie [%], zmiana wykorzystania [p.p.], temperatura [°C], oczekiwany kierunek zmiany
SCENARIOS = [
    ("Bezczynność", 5, 0, 40, -1),
    ("Start zadania", 40, 30, 45, 1),
    ("Koniec zadania", 40, -30, 45, -1),
    ("Średnie, stałe wykorzystanie", 50, 0, 50, 0),
    ("Pełne wykorzystanie, chłodno", 100, 0, 45, 1),
    ("Pełne wykorzystanie, ciepło", 100, 0, 75, -1),
    ("Pełne wykorzystanie, gorąco", 100, 0, 95, -1),
]
DIRECTION = {-1: "spadek", 0: "bez zmian", 1: "wzrost"}

# Profil zapotrzebowania do symulacji w czasie: (czas trwania [s], zapotrzebowanie na moc [%]).
PROFILE = [(30, 0), (120, 100), (60, 40), (30, 0), (60, 100)]


def save_table(name, header, rows):
    with open(OUT_DIR / name, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(header)
        writer.writerows(rows)


def analyze_scenarios():
    print("\nSCENARIUSZE WNIOSKOWANIA")
    print(f"{'Scenariusz':32}{'wyk.':>6}{'zmiana':>8}{'temp.':>7}{'wynik':>9}  oczekiwane   reguły (siła)")
    rows = []
    for name, load, trend, temp, expected in SCENARIOS:
        delta = infer(load, trend, temp)
        fired = ", ".join(f"R{i + 1} ({s:.2f})" for i, s in enumerate(rule_strengths(load, trend, temp)) if s > 0)
        sign = 0 if abs(delta) < 0.5 else int(np.sign(delta))
        ok = "OK" if sign == expected else "NIEZGODNE"
        print(f"{name:32}{load:>6}{trend:>+8}{temp:>7}{delta:>+8.1f}%  {DIRECTION[expected]:10} {ok:3}  {fired}")
        rows.append([name, load, trend, temp, f"{delta:.2f}", DIRECTION[expected], ok, fired])
    save_table("scenariusze.csv", ["scenariusz", "wykorzystanie [%]", "zmiana wykorzystania [p.p.]",
                                   "temperatura [°C]", "zmiana maks. taktowania [%]", "oczekiwane",
                                   "zgodność", "aktywne reguły (siła)"], rows)


def plot_membership():
    fig, axes = plt.subplots(1, 3, figsize=(15, 3.8))
    rows = []
    for ax, (name, (title, bounds, sets)) in zip(axes, INPUTS.items()):
        xs = np.linspace(*bounds, 400)
        for (set_name, params), color in zip(sets.items(), COLORS):
            ax.plot(xs, [membership(x, params) for x in xs], color=color, lw=2, label=set_name)
            kind = "trapezowa" if len(params) == 4 else "trójkątna"
            rows.append([title, set_name, kind, ", ".join(str(p) for p in params)])
        ax.set(title=title, xlim=bounds, ylim=(0, 1.08), ylabel="stopień przynależności")
        ax.grid(alpha=0.3)
        ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "funkcje_przynaleznosci.png", dpi=150)
    save_table("parametry_zbiorow.csv", ["zmienna", "zbiór", "typ", "parametry"], rows)
    save_table("reguly.csv", ["reguła", "temperatura CPU", "wykorzystanie", "zmiana wykorzystania",
                              "zmiana maks. taktowania [%]"],
               [[f"R{i + 1}", t, l or "dowolne", tr or "dowolna", out] for i, (t, l, tr, out) in enumerate(RULES)])


def plot_surfaces():
    loads = np.linspace(0, 100, 51)
    temps = np.linspace(30, 100, 36)
    load_grid, temp_grid = np.meshgrid(loads, temps)
    fig = plt.figure(figsize=(16, 5))
    for i, trend in enumerate((-30, 0, 30)):
        out = np.vectorize(lambda l, t: infer(l, trend, t))(load_grid, temp_grid)
        ax = fig.add_subplot(1, 3, i + 1, projection="3d")
        ax.plot_surface(load_grid, temp_grid, out, cmap="coolwarm", vmin=-20, vmax=20, edgecolor="none")
        ax.set(title=f"Zmiana wykorzystania = {trend:+d} p.p.", xlabel="wykorzystanie [%]",
               ylabel="temperatura [°C]", zlabel="zmiana taktowania [%]", zlim=(-20, 20))
        ax.view_init(elev=28, azim=50)  # szczyt (chłodno, duże wykorzystanie) z tyłu, żeby nie zasłaniał reszty
    fig.suptitle("Powierzchnie wnioskowania: zmiana maksymalnego taktowania")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "powierzchnie.png", dpi=150)


def plot_trends():
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(16, 4.2), sharey=True)
    xs = np.linspace(0, 100, 201)
    for temp in (40, 65, 75, 90):
        ax1.plot(xs, [infer(x, 0, temp) for x in xs], lw=2, label=f"{temp}°C")
    ax1.set(title="Od wykorzystania (zmiana = 0)", xlabel="wykorzystanie [%]", ylabel="zmiana taktowania [%]")
    xs = np.linspace(30, 100, 141)
    for load in (10, 50, 100):
        ax2.plot(xs, [infer(load, 0, x) for x in xs], lw=2, label=f"wykorzystanie {load}%")
    ax2.set(title="Od temperatury (zmiana = 0)", xlabel="temperatura [°C]")
    xs = np.linspace(-50, 50, 201)
    for load in (10, 50, 100):
        ax3.plot(xs, [infer(load, x, 45) for x in xs], lw=2, label=f"wykorzystanie {load}%")
    ax3.set(title="Od zmiany wykorzystania (45°C)", xlabel="zmiana wykorzystania [p.p. na 0,5 s]")
    for ax in (ax1, ax2, ax3):
        ax.axhline(0, color="black", lw=0.8)
        ax.grid(alpha=0.3)
        ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "trendy_2d.png", dpi=150)


def simulate(use_fuzzy, thermal_r=0.9, ambient_c=30.0, predict_s=PREDICT_S):
    """Przebieg profilu PROFILE: ze sterownikiem rozmytym albo przy stałym maksymalnym taktowaniu."""
    cpu = Cpu()
    cpu.thermal_r, cpu.ambient_c, cpu.temp_c = thermal_r, ambient_c, ambient_c
    controller = Controller(cpu, predict_s=predict_s, period_s=PERIOD_S) if use_fuzzy else None
    demands = [d for duration, d in PROFILE for _ in range(int(duration / PERIOD_S))]
    log = {"t": [], "demand": [], "freq": [], "temp": [], "power": []}
    energy = requested = served = 0.0
    for k, demand in enumerate(demands):
        cpu.demand_pct = demand
        speed = cpu.freq_mhz / Cpu.MAX_MHZ
        cpu.tick(PERIOD_S)
        energy += cpu.power_w * PERIOD_S
        requested += demand / 100 * PERIOD_S
        served += min(demand / 100, speed) * PERIOD_S  # rdzeń nie wykona więcej, niż pozwala taktowanie
        if controller:
            controller.step()
        for key, value in zip(log, (k * PERIOD_S, demand, cpu.freq_mhz, cpu.temp_c, cpu.power_w)):
            log[key].append(value)
    freq = np.array(log["freq"])
    settled = freq[int(100 / PERIOD_S):int(150 / PERIOD_S)]  # druga połowa pierwszego pełnego obciążenia
    summary = {"energia [J]": energy, "temp. maks. [°C]": max(log["temp"]),
               "wykonana praca [%]": 100 * served / requested,
               "suma zmian taktowania [GHz]": np.abs(np.diff(freq)).sum() / 1000,
               "wahania 100-150 s [MHz]": settled.max() - settled.min()}
    return log, summary


def with_rules(rules, fn):
    """Uruchamia fn() z tymczasowo podmienioną bazą reguł (do porównania wariantów strojenia)."""
    saved = RULES[:]
    RULES[:] = rules
    try:
        return fn()
    finally:
        RULES[:] = saved


TUNING_VARIANTS = [  # nazwa, baza reguł, horyzont prognozy temperatury [s]
    ("przed strojeniem", RULES, 0),
    ("R1: −20% → −10%", [(t, l, tr, -10 if i == 0 else o) for i, (t, l, tr, o) in enumerate(RULES)], 0),
    ("wszystkie wyjścia ×0,5", [(t, l, tr, o / 2) for t, l, tr, o in RULES], 0),
    ("prognoza temperatury 5 s (wybrany)", RULES, PREDICT_S),
]


def analyze_tuning():
    print("\nSTROJENIE: warianty sterownika na profilu z symulacji")
    header = ["chłodzenie", "wariant", "energia [J]", "temp. maks. [°C]", "wykonana praca [%]",
              "suma zmian taktowania [GHz]", "wahania 100-150 s [MHz]"]
    rows = []
    for thermal_r in (0.9, 1.5):
        for name, rules, predict_s in TUNING_VARIANTS:
            _, summary = with_rules(rules, lambda: simulate(True, thermal_r, predict_s=predict_s))
            rows.append([f"{thermal_r} K/W", name] + [f"{v:.1f}" for v in summary.values()])
    print(f"{'chłodz.':9}{'wariant':38}{'energia':>9}{'T maks':>8}{'praca':>8}{'Σ|Δf| GHz':>11}{'wahania':>9}")
    for row in rows:
        print(f"{row[0]:9}{row[1]:38}{row[2]:>9}{row[3]:>8}{row[4]:>8}{row[5]:>11}{row[6]:>9}")
    save_table("strojenie.csv", header, rows)

    fig, axes = plt.subplots(2, 2, figsize=(15, 6.5), sharex=True)
    for col, thermal_r in enumerate((0.9, 1.5)):
        for predict_s, name, color in [(0, "przed strojeniem", COLORS[1]),
                                       (PREDICT_S, f"po strojeniu (prognoza {PREDICT_S:.0f} s)", COLORS[0])]:
            log, _ = simulate(True, thermal_r, predict_s=predict_s)
            axes[0, col].plot(log["t"], log["freq"], color=color, lw=2, label=name)
            axes[1, col].plot(log["t"], log["temp"], color=color, lw=2)
        axes[0, col].set_title(f"chłodzenie {thermal_r} K/W".replace(".", ","))
        axes[0, col].legend(frameon=False)
        axes[0, col].set_ylabel("taktowanie [MHz]")
        axes[1, col].set_ylabel("temperatura CPU [°C]")
        axes[1, col].set_xlabel("czas [s]")
    for ax in axes.flat:
        ax.grid(alpha=0.3)
    fig.suptitle("Strojenie: prognoza temperatury usuwa oscylacje wywołane opóźnieniem cieplnym")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "strojenie.png", dpi=150)


def analyze_simulation():
    print("\nSYMULACJA W CZASIE (profil: " + ", ".join(f"{d}% przez {t} s" for t, d in PROFILE) + ")")
    rows = []
    fig, axes = plt.subplots(3, 2, figsize=(15, 8), sharex=True)
    for col, (thermal_r, label) in enumerate([(0.9, "chłodzenie 0,9 K/W"), (1.5, "słabe chłodzenie 1,5 K/W")]):
        for use_fuzzy, name, color in [(False, "stałe 3800 MHz", COLORS[1]), (True, "sterownik rozmyty", COLORS[0])]:
            log, summary = simulate(use_fuzzy, thermal_r)
            rows.append([label, name] + [f"{v:.1f}" for v in list(summary.values())[:3]])
            axes[0, col].plot(log["t"], log["freq"], color=color, lw=2, label=name)
            axes[1, col].plot(log["t"], log["temp"], color=color, lw=2)
            axes[2, col].plot(log["t"], log["power"], color=color, lw=2)
        axes[0, col].set_title(label)
        axes[0, col].legend(frameon=False)
    for row, ylabel in enumerate(["taktowanie [MHz]", "temperatura CPU [°C]", "moc [W]"]):
        axes[row, 0].set_ylabel(ylabel)
        for ax in axes[row]:
            ax.grid(alpha=0.3)
            for start in np.cumsum([0] + [t for t, _ in PROFILE[:-1]]):
                ax.axvline(start, color="gray", lw=0.6, ls=":")
    for ax in axes[2]:
        ax.set_xlabel("czas [s]")
    fig.suptitle("Ten sam profil zapotrzebowania: sterownik rozmyty a stałe maksymalne taktowanie (emulator)")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "symulacja.png", dpi=150)

    header = ["chłodzenie", "sterowanie", "energia [J]", "temp. maks. [°C]", "wykonana praca [%]"]
    print(f"{header[0]:26}{header[1]:20}{header[2]:>13}{header[3]:>18}{header[4]:>20}")
    for row in rows:
        print(f"{row[0]:26}{row[1]:20}{row[2]:>13}{row[3]:>18}{row[4]:>20}")
    save_table("symulacja.csv", header, rows)


def analyze():
    plt.switch_backend("Agg")
    OUT_DIR.mkdir(exist_ok=True)
    analyze_scenarios()
    plot_membership()
    plot_surfaces()
    plot_trends()
    analyze_simulation()
    analyze_tuning()
    print(f"\nWykresy i tabele zapisano w katalogu {OUT_DIR.resolve()}")


if __name__ == "__main__":
    if "--analiza" in sys.argv[1:]:
        analyze()
    else:
        main()
