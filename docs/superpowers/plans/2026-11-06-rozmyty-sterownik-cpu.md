# Rozmyty sterownik taktowania CPU — plan realizacji

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Działający w Linuksie sterownik rozmyty, który co 0,5 s ustawia limit częstotliwości CPU, oraz komplet wyników, wykresów i demo wymaganych do obrony projektu FIS.

**Architecture:** Cienka warstwa `sysfs` czyta `/proc` i `/sys` oraz zapisuje limit. Czysty model `model` liczy wynik z trzech wejść (bez I/O, testowany ręcznymi rachunkami). `controller` łączy je w pętlę i przywraca ustawienia systemu przy wyjściu. Skrypty eksperymentów, wykresów i demo korzystają wyłącznie z tych modułów i z logów CSV.

**Tech Stack:** Python 3.10+, numpy, matplotlib, pytest; na komputerze testowym `stress-ng`. Silnik Sugeno napisany samodzielnie, żeby zespół mógł wyjaśnić każdy krok.

**Spec:** `Wytyczne_projekt_FIS_2026-2027.pdf` (wymagania) oraz decyzje projektowe poniżej.

## Global Constraints

- Zespół 3-osobowy; oddawane: PPTX, kod, dane lub ich źródło, README; bez sprawozdania.
- Prezentacja: maks. 10 minut, zalecane 9–15 slajdów, demo obowiązkowe, mówi każda osoba.
- Komputer docelowy: Linux bezpośrednio na sprzęcie, nie maszyna wirtualna. Testy jednostkowe działają też na Windows, bo używają sztucznego katalogu `root`.
- Uruchomienie na sprzęcie wymaga roota.
- Wszystkie parametry poniżej to wartości startowe; zmiany przy strojeniu trzeba zapisać i uzasadnić.

## Decyzje projektowe

**Model:** Sugeno rzędu zerowego, AND = min, wynik = średnia ważona. Uzasadnienie: wyjście to liczba (krok limitu), a obliczenia są lekkie przy cyklu 0,5 s.

**Sterowanie:** pod kontrolerem governor `performance`, więc częstotliwość podąża za `scaling_max_freq`. Napięcie dostosowuje się samo przez DVFS. Limit w % wartości `cpuinfo_max_freq`, dolna granica z `cpuinfo_min_freq`.

**Pomiar obciążenia:** maksimum z rdzeni, a nie średnia, żeby zadanie jednowątkowe nie wyglądało jak niskie obciążenie. Wygładzanie: `s = 0.5*surowe + 0.5*poprzednie`; trend to `s - poprzednie` na cykl, przycięty do ±50.

| Zmienna | Zakres | Zbiór: typ (parametry) |
|---|---|---|
| Obciążenie [%] | 0–100 | niskie: trap(0,0,20,50); średnie: tri(20,50,80); wysokie: trap(50,80,100,100) |
| Trend [p.p./cykl] | −50…50 | spada: trap(−50,−50,−20,0); stały: tri(−20,0,20); rośnie: trap(0,20,50,50) |
| Temperatura [°C] | 30–100 | niska: trap(30,30,55,70); średnia: tri(55,70,85); wysoka: trap(70,85,100,100) |
| Zmiana limitu [% max] | −20…+20 | stałe w regułach poniżej |

**Reguły (17, pokrywają wszystkie 27 kombinacji; „*” = dowolny):**

| Nr | Temp. | Obc. | Trend | Zmiana |
|---|---|---|---|---|
| R1 | wysoka | * | * | −20 |
| R2 | niska | wysokie | * | +20 |
| R3 | niska | średnie | rośnie | +10 |
| R4 | niska | średnie | stały | 0 |
| R5 | niska | średnie | spada | −5 |
| R6 | niska | niskie | rośnie | +5 |
| R7 | niska | niskie | stały | −10 |
| R8 | niska | niskie | spada | −20 |
| R9 | średnia | wysokie | rośnie | +10 |
| R10 | średnia | wysokie | stały | +5 |
| R11 | średnia | wysokie | spada | 0 |
| R12 | średnia | średnie | rośnie | +5 |
| R13 | średnia | średnie | stały | 0 |
| R14 | średnia | średnie | spada | −5 |
| R15 | średnia | niskie | rośnie | 0 |
| R16 | średnia | niskie | stały | −10 |
| R17 | średnia | niskie | spada | −20 |

**Źródło wiedzy:** zależność mocy P ≈ C·V²·f, działanie polityk Linuksa, własne pomiary na komputerze testowym.

## Struktura plików

```
fuzzy_cpu/sysfs.py        odczyty /proc i /sys, zapis limitu, przywracanie
fuzzy_cpu/preflight.py    sprawdzenie komputera (CLI)
fuzzy_cpu/model.py        zbiory, reguły, wnioskowanie (bez I/O)
fuzzy_cpu/controller.py   pętla sterowania, log CSV, bezpieczne wyjście
fuzzy_cpu/restore.py      ręczne przywrócenie ustawień (CLI)
experiments/run_experiment.py   pomiary: tryb × obciążenie × powtórzenia
experiments/analyze.py    mediany, rozstępy, tabela wyników
plots/plot_model.py       funkcje przynależności i powierzchnie 3D
plots/plot_results.py     wykresy porównawcze i przebiegi w czasie
demo/live.py              wykres na żywo z logu kontrolera
tests/                    testy; conftest.py buduje sztuczny katalog root
README.md, requirements.txt
```

## Review Focus

1. Zadanie jednowątkowe na wielu rdzeniach: sterownik nie może uznać go za niskie obciążenie (test w Task 1).
2. Kontroler zatrzymany błędem, Ctrl+C lub SIGTERM: limit i governor wracają do stanu początkowego; po `kill -9` działa `restore` (testy w Task 3).
3. Czujnik znika lub zwraca śmieci w trakcie pracy: kontroler kończy się z komunikatem i przywraca ustawienia, a nie działa na starych danych (test w Task 3).
4. Przepełnienie licznika energii w trakcie pomiaru: energia nie może wyjść ujemna (test w Task 1).
5. Brak `schedutil` (np. `intel_pstate` w trybie aktywnym) lub brak RAPL: preflight mówi o tym wyraźnie, a eksperyment pomija tryb lub miarę zamiast się wywracać (testy w Task 1 i Task 4).

---

## Harmonogram (założenie: 6 tygodni; przelicz po poznaniu terminu)

| Tydzień | Zadania | Warunek przejścia |
|---|---|---|
| 0 | Zgoda prowadzącej na temat, wybór komputera | temat zaakceptowany |
| 1 | Task 1, pierwszy pomiar ręczny | **preflight przechodzi; jeśli nie, patrz „Plan awaryjny”** |
| 2 | Task 2, Task 3 | kontroler działa i przywraca ustawienia |
| 3 | Task 4, pierwsza seria pomiarów | są wyniki wszystkich dostępnych trybów |
| 4 | Task 5, strojenie (Task 7, krok 1) | zmiany mają zapisany efekt |
| 5 | Task 6, seria końcowa | demo działa na komputerze pokazowym |
| 6 | Task 7, prezentacja, próby | prezentacja mieści się w 10 minutach |

**Podział ról:** A: `sysfs`, preflight, kontroler. B: model, reguły, strojenie, wykresy modelu. C: eksperymenty, analiza, demo, README. Raz w tygodniu każda osoba tłumaczy swoją część pozostałym, bo pytania na obronie mogą dotyczyć całości.

**Plan awaryjny:**
- Brak komputera z Linuksem na sprzęcie lub zablokowany `scaling_max_freq`: zmień temat na „dyski bez ANFIS” (3 wejścia, ręczne reguły Mamdani, dane Backblaze).
- Brak RAPL: oceniaj czas i temperaturę, a energię pomiń lub zmierz watomierzem gniazdkowym; napisz o tym w ograniczeniach.
- Sterownik przegrywa z `schedutil` pod względem czasu: to dopuszczalny wynik. Oceń kompromis temperatura/energia/czas i wyjaśnij go, bo `schedutil` reaguje znacznie częściej niż co 0,5 s.

---

### Task 1: Warstwa sysfs i preflight

**Files:**
- Create: `fuzzy_cpu/__init__.py`, `fuzzy_cpu/sysfs.py`, `fuzzy_cpu/preflight.py`, `requirements.txt`, `.gitignore`
- Test: `tests/conftest.py`, `tests/test_sysfs.py`, `tests/test_preflight.py`

**Interfaces:**
- Produces:
  - `class SensorError(Exception)`
  - `read_core_times(root: Path) -> dict[str, tuple[int, int]]`: (busy, total) dla każdego `cpuN`; busy = suma 8 pierwszych pól minus idle i iowait
  - `max_core_load(prev: dict, cur: dict) -> float`: procent
  - `read_temp_c(root: Path) -> float`: maksimum `temp*_input` z hwmon o nazwie `coretemp`, `k10temp` lub `zenpower`; w razie braku `SensorError`
  - `read_energy_uj(root: Path) -> int | None`, `read_energy_range_uj(root: Path) -> int | None`: `sys/class/powercap/intel-rapl:0`
  - `energy_delta_uj(prev: int, cur: int, max_range: int) -> int`
  - `@dataclass CpufreqState(min_khz: int, max_khz: int, limits: dict[str, int], governors: dict[str, str])` (klucze: nazwy `policyN`)
  - `read_cpufreq_state(root: Path) -> CpufreqState`
  - `available_governors(root: Path) -> set[str]`
  - `set_limit_pct(root: Path, pct: float) -> None`, `set_governor(root: Path, name: str) -> None`, `restore_state(root: Path, state: CpufreqState) -> None`
  - `@dataclass CheckResult(name: str, ok: bool, detail: str)`, `run_checks(root: Path) -> list[CheckResult]`; CLI `python -m fuzzy_cpu.preflight`

- [ ] **Step 1: Zainicjuj repozytorium i środowisko**

Run: `git init`, potem utwórz `requirements.txt` (numpy, matplotlib, pytest) i `.gitignore` (`__pycache__/`, `.venv/`, `.pytest_cache/`).
Expected: `git status` pokazuje repozytorium.

- [ ] **Step 2: Napisz fixture `fake_root` i testy, które mają nie przejść**

Fixture w `conftest.py` tworzy: `proc/stat`; `sys/devices/system/cpu/cpufreq/policy{0,1}/` z `cpuinfo_min_freq=800000`, `cpuinfo_max_freq=4000000`, `scaling_max_freq=4000000`, `scaling_governor=schedutil`, `scaling_available_governors=performance schedutil powersave`; `sys/class/hwmon/hwmon0/` z `name=coretemp`, `temp1_input=45000`, `temp2_input=52000`; `sys/class/powercap/intel-rapl:0/` z `energy_uj=5000`, `max_energy_range_uj=1000000`.

```python
def test_parses_core_line(fake_root):
    write_stat(fake_root, "cpu 1 1 1 1 1 0 0 0 0 0\ncpu0 100 0 100 700 100 0 0 0 0 0\n")
    assert read_core_times(fake_root) == {"cpu0": (200, 1000)}

def test_single_thread_is_high_load():
    prev = {f"cpu{i}": (0, 1000) for i in range(8)}
    cur = {f"cpu{i}": (0, 2000) for i in range(8)}
    cur["cpu3"] = (1000, 2000)
    assert max_core_load(prev, cur) == 100.0

def test_temp_is_hottest_sensor(fake_root):
    assert read_temp_c(fake_root) == 52.0

def test_missing_temp_raises(tmp_path):
    with pytest.raises(SensorError):
        read_temp_c(tmp_path)

def test_energy_counter_wrap():
    assert energy_delta_uj(900, 100, 1000) == 200

def test_set_limit_writes_khz_to_all_policies(fake_root):
    set_limit_pct(fake_root, 50)
    state = read_cpufreq_state(fake_root)
    assert set(state.limits.values()) == {2000000}

def test_restore_returns_to_original(fake_root):
    state = read_cpufreq_state(fake_root)
    set_limit_pct(fake_root, 50); set_governor(fake_root, "performance")
    restore_state(fake_root, state)
    assert read_cpufreq_state(fake_root) == state

def test_preflight_passes_on_complete_machine(fake_root):
    assert all(c.ok for c in run_checks(fake_root))

def test_preflight_reports_missing_rapl(fake_root):
    remove_rapl(fake_root)
    assert [c.name for c in run_checks(fake_root) if not c.ok] == ["energy"]

def test_preflight_reports_missing_schedutil(fake_root):
    set_available_governors(fake_root, "performance powersave")
    assert [c.name for c in run_checks(fake_root) if not c.ok] == ["schedutil"]

def test_preflight_fails_without_cpufreq(tmp_path):
    assert "cpufreq" in [c.name for c in run_checks(tmp_path) if not c.ok]
```

- [ ] **Step 3: Uruchom testy**

Run: `pytest tests/test_sysfs.py tests/test_preflight.py -v`
Expected: FAIL (brak modułów).

- [ ] **Step 4: Zaimplementuj `sysfs.py` i `preflight.py`**

Sprawdzenia preflight o nazwach: `cpufreq`, `writable_limit` (próba zapisu tej samej wartości), `temperature`, `energy`, `performance`, `schedutil`, `powersave`, `core_times`. Pojedyncze sprawdzenie nie może przerwać reszty. Na końcu CLI wypisuje wynik każdego i kończy się kodem 1, gdy nie przejdzie `cpufreq`, `writable_limit`, `temperature` lub `performance`.

- [ ] **Step 5: Uruchom testy**

Run: `pytest tests/test_sysfs.py tests/test_preflight.py -v`
Expected: PASS.

- [ ] **Step 6: Sprawdź prawdziwy komputer (warunek przejścia tygodnia 1)**

Run: `sudo python -m fuzzy_cpu.preflight`
Expected: kod wyjścia 0. Zapisz wynik dla README; braki `energy` lub `schedutil` obsługuje plan awaryjny.

- [ ] **Step 7: Commit**

```bash
git add .
git commit -m "feat: warstwa sysfs i sprawdzenie komputera"
```

### Task 2: Model rozmyty

**Files:**
- Create: `fuzzy_cpu/model.py`
- Test: `tests/test_model.py`

**Interfaces:**
- Produces:
  - `trimf(x: float, a: float, b: float, c: float) -> float`, `trapmf(x: float, a: float, b: float, c: float, d: float) -> float`; muszą obsłużyć a=b i c=d (bark, czyli przynależność 1 na krawędzi)
  - `LOAD_SETS`, `TREND_SETS`, `TEMP_SETS: dict[str, tuple]`, `RULES: list[Rule]`
  - `@dataclass Rule(id: str, temp: str, load: str | None, trend: str | None, output: float)`; `None` oznacza „dowolny”
  - `@dataclass FiredRule(id: str, strength: float, output: float)`
  - `fire_rules(load: float, trend: float, temp: float) -> list[FiredRule]`: tylko siła > 0; wejścia przycięte do zakresów
  - `infer(load: float, trend: float, temp: float) -> float`
  - `SCENARIOS: list[Scenario]`, `@dataclass Scenario(name: str, load: float, trend: float, temp: float, expected_sign: int)`

- [ ] **Step 1: Napisz testy z wartościami policzonymi ręcznie**

```python
@pytest.mark.parametrize("load,trend,temp,expected", [
    (100, 0, 30, 20.0),      # tylko R2
    (0, 0, 100, -20.0),      # tylko R1
    (35, 0, 30, -5.0),       # R7 i R4 po 0,5
    (100, 0, 77.5, -7.5),    # R1 i R10 po 0,5
    (50, 0, 62.5, 0.0),      # R4 i R13 po 0,5
])
def test_hand_computed(load, trend, temp, expected):
    assert infer(load, trend, temp) == pytest.approx(expected)

def test_all_combinations_are_covered():
    for l in range(0, 101, 5):
        for tr in range(-50, 51, 5):
            for t in range(30, 101, 5):
                assert fire_rules(l, tr, t)

def test_output_within_range():
    assert all(-20 <= infer(l, tr, t) <= 20
               for l in range(0, 101, 10)
               for tr in range(-50, 51, 10)
               for t in range(30, 101, 10))

def test_out_of_range_inputs_are_clipped():
    assert infer(150, 0, 20) == infer(100, 0, 30)

def test_more_heat_never_raises_limit():
    outs = [infer(100, 0, t) for t in range(30, 101)]
    assert all(b <= a + 1e-9 for a, b in zip(outs, outs[1:]))

@pytest.mark.parametrize("s", SCENARIOS, ids=lambda s: s.name)
def test_scenarios(s):
    assert (infer(s.load, s.trend, s.temp) > 0.5) - (infer(s.load, s.trend, s.temp) < -0.5) == s.expected_sign
```

`SCENARIOS` (także do tabeli na slajd): bezczynność (5, 0, 40, −1); start zadania (40, 30, 45, +1); pełne obciążenie, chłodno (100, 0, 45, +1); pełne obciążenie, gorąco (100, 0, 95, −1); praca stabilna (50, 0, 60, 0); koniec zadania (20, −30, 60, −1).

- [ ] **Step 2: Uruchom testy**

Run: `pytest tests/test_model.py -v`
Expected: FAIL (brak modułu).

- [ ] **Step 3: Zaimplementuj `model.py` z tabel „Decyzje projektowe”**

Siła reguły = min przynależności warunków innych niż „dowolny”.

- [ ] **Step 4: Uruchom testy**

Run: `pytest tests/test_model.py -v`
Expected: PASS. Jeśli zawiedzie scenariusz, najpierw sprawdź, czy błędny jest kod, czy reguła, i zapisz wniosek do strojenia.

- [ ] **Step 5: Commit**

```bash
git add fuzzy_cpu/model.py tests/test_model.py
git commit -m "feat: model Sugeno z 17 regułami"
```

### Task 3: Kontroler i bezpieczne wyjście

**Files:**
- Create: `fuzzy_cpu/controller.py`, `fuzzy_cpu/restore.py`
- Test: `tests/test_controller.py`

**Interfaces:**
- Consumes: wszystkie funkcje `sysfs` z Task 1, `infer` z Task 2.
- Produces:
  - `update_signals(prev: float | None, raw: float, alpha: float = 0.5) -> tuple[float, float]`: (wygładzone, trend)
  - `next_limit(current_pct: float, delta: float, min_pct: float) -> float`
  - `class Controller(root: Path, period_s: float = 0.5, log_path: Path | None = None, state_path: Path = Path("/tmp/fuzzy_cpu_state.json"))`, metody `start()`, `step() -> dict`, `stop()`, `run(duration_s: float | None = None)`
  - Kolumny logu CSV: `t_s,load_pct,trend,temp_c,delta_pct,limit_pct,energy_uj`
  - CLI: `python -m fuzzy_cpu.controller --duration 60 --log results/run.csv`; `python -m fuzzy_cpu.restore --state /tmp/fuzzy_cpu_state.json`

- [ ] **Step 1: Napisz testy**

```python
def test_signals_first_cycle(): assert update_signals(None, 70) == (70, 0)
def test_signals_smooth(): assert update_signals(40, 80) == (60, 20)
def test_signals_trend_clipped(): assert update_signals(0, 100, alpha=1.0)[1] == 50

def test_limit_clamped_top(): assert next_limit(95, 20, 30) == 100
def test_limit_clamped_bottom(): assert next_limit(35, -20, 30) == 30
def test_limit_normal(): assert next_limit(60, -5, 30) == 55

def test_start_sets_performance_and_stop_restores(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    c = Controller(fake_root, state_path=tmp_path / "s.json")
    c.start()
    assert set(read_cpufreq_state(fake_root).governors.values()) == {"performance"}
    c.stop()
    assert read_cpufreq_state(fake_root) == original

def test_step_logs_row_and_applies_limit(fake_root, tmp_path): ...
    # po start() i step(): w CSV jest wiersz z podanymi kolumnami,
    # a scaling_max_freq odpowiada limit_pct z wiersza

def test_sensor_failure_restores_and_raises(fake_root, tmp_path):
    original = read_cpufreq_state(fake_root)
    c = Controller(fake_root, period_s=0, state_path=tmp_path / "s.json")
    c.start(); remove_hwmon(fake_root)
    with pytest.raises(SensorError):
        c.run(duration_s=1)
    assert read_cpufreq_state(fake_root) == original

def test_restore_cli_after_hard_kill(fake_root, tmp_path):
    # start() zapisuje stan; bez stop() wywołaj restore.main(["--root", str(fake_root), "--state", ...])
    # stan ma wrócić do początkowego, a plik stanu zniknąć
```

- [ ] **Step 2: Uruchom testy**

Run: `pytest tests/test_controller.py -v`
Expected: FAIL.

- [ ] **Step 3: Zaimplementuj kontroler**

`start()` najpierw zapisuje `CpufreqState` jako JSON do `state_path`, a dopiero potem zmienia system; limit startowy 100%. `run()` używa `try/finally` z `stop()` i zamienia SIGTERM na `KeyboardInterrupt`; obsługa sygnału tylko w głównym wątku CLI. `min_pct = 100 * min_khz / max_khz`.

- [ ] **Step 4: Uruchom testy**

Run: `pytest tests/test_controller.py -v`
Expected: PASS.

- [ ] **Step 5: Sprawdź na sprzęcie**

Run: `sudo python -m fuzzy_cpu.controller --duration 60 --log results/run.csv`, a w drugim terminalu `stress-ng --cpu 0 --timeout 30`.
Expected: `limit_pct` rośnie pod obciążeniem i spada po nim; po wyjściu `scaling_governor` i `scaling_max_freq` mają wartości sprzed startu. Powtórz, kończąc przez Ctrl+C.

- [ ] **Step 6: Commit**

```bash
git add fuzzy_cpu/controller.py fuzzy_cpu/restore.py tests/test_controller.py
git commit -m "feat: pętla sterowania z przywracaniem ustawień"
```

### Task 4: Eksperymenty porównawcze

**Files:**
- Create: `experiments/run_experiment.py`, `experiments/analyze.py`
- Test: `tests/test_experiments.py`

**Interfaces:**
- Consumes: `Controller`, `read_energy_uj`, `read_energy_range_uj`, `energy_delta_uj`, `read_temp_c`, `set_governor`, `available_governors`.
- Produces:
  - `WORKLOADS: dict[str, list[str]]`
  - `plan_runs(modes: list[str], workloads: list[str], repeats: int, available: set[str], seed: int = 1) -> list[tuple[str, str, int]]`: losowa kolejność, pomija niedostępne governory (tryb `fuzzy` wymaga `performance`) i wypisuje ostrzeżenie
  - `results/raw.csv`: `mode,workload,repeat,time_s,energy_j,temp_max_c,temp_mean_c`; `energy_j` puste, gdy brak RAPL
  - `summarize(rows: list[dict]) -> list[dict]`: mediana i rozstęp IQR dla każdej miary w parze tryb–obciążenie; puste energie nie liczą się jako zero

Tryby: `fuzzy`, `schedutil`, `performance`, `powersave`. Obciążenia:
- `full`: `stress-ng --cpu 0 --cpu-method matrixprod --cpu-ops 20000`. Liczbę operacji dobierz tak, by przy `performance` trwało to około 60 s.
- `single`: to samo z `--cpu 1`, liczba operacji dobrana podobnie.
- `bursty`: 6 razy po 10 s pracy i 10 s przerwy.
- `idle`: `sleep 120`.

Parametry serii: 5 powtórzeń, przed każdym przebiegiem czekanie do temperatury ≤ temperatura bezczynności + 3°C, lecz najwyżej 180 s.

- [ ] **Step 1: Napisz testy**

```python
def test_plan_is_full_product():
    runs = plan_runs(["fuzzy", "schedutil"], ["full", "idle"], 5, {"performance", "schedutil"})
    assert len(runs) == 20 and len(set(runs)) == 20

def test_plan_skips_missing_governor():
    runs = plan_runs(["fuzzy", "schedutil"], ["full"], 1, {"performance", "powersave"})
    assert {r[0] for r in runs} == {"fuzzy"}

def test_plan_is_shuffled_and_reproducible():
    a = plan_runs(["fuzzy", "powersave"], ["full", "idle"], 5, {"performance", "powersave"})
    assert a == plan_runs(["fuzzy", "powersave"], ["full", "idle"], 5, {"performance", "powersave"})
    assert a != sorted(a)

def test_summary_median_and_iqr():
    rows = [row("fuzzy", "full", time_s=t, energy_j="") for t in [1, 2, 3, 4, 5]]
    s = summarize(rows)[0]
    assert s["time_s_median"] == 3 and s["time_s_iqr"] == 2
    assert s["energy_j_median"] is None
```

- [ ] **Step 2: Uruchom testy**

Run: `pytest tests/test_experiments.py -v`
Expected: FAIL.

- [ ] **Step 3: Zaimplementuj oba skrypty**

Każdy wynik dopisuj od razu do CSV, żeby awaria nie kasowała serii. Na końcu i przy przerwaniu przywróć stan z początku serii.

- [ ] **Step 4: Uruchom testy**

Run: `pytest tests/test_experiments.py -v`
Expected: PASS.

- [ ] **Step 5: Wykonaj serię próbną**

Run: `sudo python experiments/run_experiment.py --repeats 1 --out results/probe.csv`
Expected: wiersz dla każdego dostępnego trybu i obciążenia. Na tym etapie dobierz `--cpu-ops`. Podczas pomiarów zamknij inne programy, a laptop podłącz do zasilania.

- [ ] **Step 6: Commit**

```bash
git add experiments tests/test_experiments.py
git commit -m "feat: eksperymenty porównawcze i podsumowanie"
```

### Task 5: Wykresy do prezentacji

**Files:**
- Create: `plots/plot_model.py`, `plots/plot_results.py`
- Test: `tests/test_plots.py`

**Interfaces:**
- Consumes: `LOAD_SETS`, `TREND_SETS`, `TEMP_SETS`, `RULES`, `infer`, `summarize`, kolumny logu z Task 3.
- Produces: pliki PNG w `results/figures/`: `mf_load`, `mf_trend`, `mf_temp`, `surface_load_temp` (trend = 0), `surface_load_trend` (temp = 60), `bars_time`, `bars_energy`, `bars_temp`, `timeline_bursty`; tabele `rules.csv`, `mf_params.csv`.

- [ ] **Step 1: Napisz test, który sprawdza powstanie plików w katalogu tymczasowym na małych danych**

```python
def test_model_plots_created(tmp_path):
    plot_model.main(["--out", str(tmp_path)])
    assert {"mf_load.png", "surface_load_temp.png", "rules.csv", "mf_params.csv"} <= {p.name for p in tmp_path.iterdir()}
```

Dodaj analogiczny test `plot_results.main` z małym CSV, także dla pustej kolumny `energy_j`: wtedy `bars_energy.png` nie powstaje, a skrypt kończy się bez błędu.

- [ ] **Step 2: Uruchom test**

Run: `pytest tests/test_plots.py -v`
Expected: FAIL.

- [ ] **Step 3: Zaimplementuj skrypty**

Backend `Agg`. Słupki pokazują medianę, a wąsy IQR. Na `timeline_bursty` umieść na jednej osi czasu obciążenie, limit i temperaturę.

- [ ] **Step 4: Uruchom test**

Run: `pytest tests/test_plots.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add plots tests/test_plots.py
git commit -m "feat: wykresy modelu i wyników"
```

### Task 6: Demo na żywo

**Files:**
- Create: `demo/live.py`, `demo/run_demo.sh`
- Test: `tests/test_demo.py`

**Interfaces:**
- Consumes: kolumny logu z Task 3, `fire_rules`.
- Produces: `read_new_rows(path: Path, offset: int) -> tuple[list[dict], int]`, `top_rules(load: float, trend: float, temp: float, n: int = 3) -> list[str]`; CLI `python demo/live.py results/live.csv`.

- [ ] **Step 1: Napisz testy**

```python
def test_reads_only_new_rows(tmp_path):
    f = tmp_path / "l.csv"; write_log(f, rows=2)
    rows, off = read_new_rows(f, 0); assert len(rows) == 2
    append_log(f, rows=1)
    rows, _ = read_new_rows(f, off); assert len(rows) == 1

def test_ignores_partial_last_line(tmp_path):
    f = tmp_path / "l.csv"; write_log(f, rows=1); append_raw(f, "12.5,50")
    rows, off = read_new_rows(f, 0); assert len(rows) == 1
    append_raw(f, ",0,45,5,60,100\n")
    rows, _ = read_new_rows(f, off); assert len(rows) == 1

def test_top_rules_names_active_rule():
    assert top_rules(100, 0, 30)[0].startswith("R2")
```

- [ ] **Step 2: Uruchom testy**

Run: `pytest tests/test_demo.py -v`
Expected: FAIL.

- [ ] **Step 3: Zaimplementuj demo**

Okno z wykresami obciążenia, limitu i temperatury oraz listą aktywnych reguł, odświeżane co 0,5 s. `run_demo.sh` uruchamia kontroler, wykres i po 20 s `stress-ng --cpu 0 --timeout 30`, a na końcu sprząta procesy pułapką `trap`.

- [ ] **Step 4: Uruchom testy**

Run: `pytest tests/test_demo.py -v`
Expected: PASS.

- [ ] **Step 5: Przećwicz pokaz na komputerze prezentacyjnym i nagraj film zapasowy**

Run: `sudo bash demo/run_demo.sh`
Expected: po starcie obciążenia limit rośnie w ciągu kilku sekund, a po końcu spada; całość mieści się w około 2 minutach.

- [ ] **Step 6: Commit**

```bash
git add demo tests/test_demo.py
git commit -m "feat: demo na żywo z aktywnymi regułami"
```

### Task 7: Strojenie, wyniki końcowe i oddanie

**Files:**
- Create: `README.md`, `results/strojenie.md`, prezentacja PPTX (na `Szablon_prezentacji_projekt_FIS_2026-2027.pptx`)
- Modify: `fuzzy_cpu/model.py` (parametry po strojeniu)

**Interfaces:**
- Consumes: wszystkie skrypty z Task 1–6.

- [ ] **Step 1: Stroj model na podstawie serii próbnej**

Sprawdź zwłaszcza progi temperatury dla danego procesora, wielkość kroków i drgania limitu. Dla każdej zmiany zapisz w `strojenie.md`: co zmieniono, dlaczego i jaki był efekt, z wykresem przed i po. Testy Task 2 aktualizuj tylko wtedy, gdy zmiana wartości wynika z uzasadnionego strojenia.

- [ ] **Step 2: Wykonaj serię końcową**

Run: `sudo python experiments/run_experiment.py --repeats 5 --out results/raw.csv`, potem `python experiments/analyze.py results/raw.csv` i oba skrypty wykresów.
Expected: pełna tabela median i komplet wykresów. Po tej serii nie zmieniaj już modelu; ewentualna zmiana wymaga powtórzenia serii.

- [ ] **Step 3: Napisz README**

Wymagania (Linux na sprzęcie, Python, `stress-ng`, root), instalacja, kolejność uruchamiania, `restore` po awarii, opis źródła danych (własne pomiary w `results/`).

- [ ] **Step 4: Przygotuj prezentację według punktu 4.1 wytycznych**

| Slajd | Treść | Skąd |
|---|---|---|
| 1 | Temat, zespół | – |
| 2 | Problem, użytkownik (administrator lub użytkownik laptopa), dlaczego fuzzy | sekcja „Decyzje” |
| 3 | Wejścia i wyjście: zakresy, jednostki, źródła | Task 1 |
| 4 | Sugeno rzędu 0 i uzasadnienie | „Decyzje” |
| 5 | Funkcje przynależności, parametry | `mf_*`, `mf_params.csv` |
| 6 | Reguły, AND = min, źródło wiedzy | `rules.csv` |
| 7 | Implementacja i demo | Task 6 |
| 8 | Scenariusze i interpretacja | `SCENARIOS` |
| 9 | Powierzchnie 3D i przebieg w czasie | `surface_*`, `timeline_bursty` |
| 10 | Porównanie, strojenie, ograniczenia | `bars_*`, `strojenie.md` |
| 11 | Podział pracy, użycie narzędzi generatywnych, główny wniosek | – |

W ograniczeniach wymień co najmniej: RAPL mierzy tylko część zużycia, wyniki dotyczą jednego komputera, kontroler reaguje wolniej niż `schedutil`.

- [ ] **Step 5: Przejdź checklistę z punktu 8 wytycznych i próbę na czas**

Run: `pytest -v` oraz `sudo python -m fuzzy_cpu.preflight` na komputerze pokazowym.
Expected: testy przechodzą, preflight kończy się kodem 0, prezentacja zajmuje maks. 10 minut, każda osoba potrafi wyjaśnić przykład z Task 2 (35, 0, 30 → −5) i odpowiedzieć na pytanie o wynik względem `schedutil`.

- [ ] **Step 6: Commit**

```bash
git add README.md results fuzzy_cpu/model.py
git commit -m "docs: wyniki końcowe, strojenie i instrukcja uruchomienia"
```

### Task 8: Emulator procesora (dodane na prośbę użytkownika)

**Files:**
- Create: `emulator/__init__.py`, `emulator/cpu.py`, `emulator/simulate.py`, `emulator/__main__.py`
- Test: `tests/test_emulator.py`

**Interfaces:**
- Consumes: `sysfs` (układ katalogów), `Controller` (Task 3), `plan_runs`, `RAW_COLUMNS`, `MODES` (Task 4), `summarize` (Task 4).
- Produces: `CpuEmulator(root, cores=8, ...)` z `tick(dt_s)` i `set_workload(name)`; `simulate_run(mode, workload, repeat=0, seed=1, log_path=None, root=None, speed=0) -> dict`; CLI `python -m emulator run` oraz `python -m emulator compare`.

Emulator tworzy w `root` te same pliki co Linux i aktualizuje je z modelu: częstotliwość z governora i limitu, moc P = P_idle + C·V²·f·obciążenie, temperatura z modelu pierwszego rzędu. Wyniki trzeba oznaczać na prezentacji jako symulację, a nie pomiar.
