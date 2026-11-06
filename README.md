# Rozmyty sterownik taktowania CPU

Projekt FIS. Sterownik Sugeno co 0,5 s ustawia limit częstotliwości procesora na podstawie obciążenia, jego trendu i temperatury. Napięcie dostosowuje się samo przez DVFS.

Działa w dwóch trybach:

- **Prawdziwy Linux:** pomiary na sprzęcie. Te wyniki służą do oceny projektu.
- **Emulator:** działa także na Windows, bez roota. Wyniki to symulacja modelu, a nie pomiar.

## Wymagania

- Python 3.10 lub nowszy.
- Biblioteki z `requirements.txt` (numpy, matplotlib, pytest).
- Tylko dla prawdziwego sprzętu: Linux bezpośrednio na komputerze (nie maszyna wirtualna), root oraz `stress-ng`.
- Do okna demo: matplotlib z obsługą okien (np. pakiet `python3-tk` na Linuksie).

## Instalacja

Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Windows (w poleceniach niżej zamień `.venv/bin/python` na `.venv\Scripts\python`):

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Wszystkie polecenia uruchamiaj z katalogu projektu.

Testy (działają też bez Linuksa):

```bash
.venv/bin/python -m pytest
```

## Emulator

Porównanie wszystkich trybów w czasie wirtualnym (około minuty):

```bash
.venv/bin/python -m emulator compare
```

Pokaz na żywo w dwóch terminalach. Najpierw sterownik:

```bash
.venv/bin/python -m emulator run --workload demo --log results/live.csv
```

Potem okno z wykresami:

```bash
.venv/bin/python -m demo.live results/live.csv --caption "Symulacja w emulatorze"
```

Dostępne obciążenia: `idle`, `full`, `single`, `bursty`, `demo`. Wykresy z wyników emulatora:

```bash
.venv/bin/python -m plots.plot_results results/emulator/raw.csv --out results/emulator/figures --caption "Symulacja w emulatorze, nie pomiar"
```

Parametry modelu mocy i temperatury w `emulator/cpu.py` są przyjęte, a nie zmierzone. Wyniki emulatora trzeba na prezentacji oznaczać jako symulację.

## Prawdziwy Linux

1. Sprawdź komputer. Kod wyjścia 0 oznacza, że sterownik może działać. Brak `energy` lub `schedutil` nie blokuje pracy, ale zawęża porównanie.

   ```bash
   sudo .venv/bin/python -m fuzzy_cpu.preflight
   ```

2. Uruchom sterownik na 60 s, a w drugim terminalu `stress-ng --cpu 0 --timeout 30`.

   ```bash
   sudo .venv/bin/python -m fuzzy_cpu.controller --duration 60 --log results/run.csv
   ```

3. Dobierz liczbę operacji tak, by przy `performance` zadania trwały około 60 s.

   ```bash
   sudo .venv/bin/python -m experiments.run_experiment --repeats 1 --out results/probe.csv --full-ops 20000 --single-ops 3000
   ```

4. Wykonaj serię końcową z tymi samymi `--full-ops` i `--single-ops`. Podczas pomiarów zamknij inne programy, a laptop podłącz do zasilania. Plik wyników jest dopisywany, więc przed nową serią usuń stary.

   ```bash
   sudo .venv/bin/python -m experiments.run_experiment --repeats 5 --out results/raw.csv
   ```

5. Policz podsumowanie i narysuj wykresy.

   ```bash
   .venv/bin/python -m experiments.analyze results/raw.csv
   ```

   ```bash
   .venv/bin/python -m plots.plot_model
   ```

   ```bash
   .venv/bin/python -m plots.plot_results results/raw.csv --timeline results/run.csv
   ```

6. Pokaz na żywo:

   ```bash
   sudo PYTHON=.venv/bin/python bash demo/run_demo.sh
   ```

Sterownik sam przywraca governor i limit po zakończeniu, błędzie, Ctrl+C i SIGTERM. Po `kill -9` użyj:

```bash
sudo .venv/bin/python -m fuzzy_cpu.restore
```

## Struktura

| Katalog | Zawartość |
|---|---|
| `fuzzy_cpu/` | model rozmyty, odczyt i zapis ustawień, pętla sterowania |
| `experiments/` | pomiary porównawcze i podsumowanie |
| `plots/` | funkcje przynależności, powierzchnie 3D, wykresy wyników |
| `demo/` | okno z przebiegiem na żywo |
| `emulator/` | model procesora zastępujący `/proc` i `/sys` |
| `results/` | wyniki, wykresy i zapis strojenia |

## Dane i ograniczenia

- Dane pochodzą z własnych pomiarów zapisywanych w `results/`. Zawartość `results/emulator/` to wyłącznie symulacja.
- W obciążeniach `full` i `single` praca jest stała, więc energię i czas można porównywać wprost.
- `bursty` i `idle` trwają stały czas. Tryb wolniejszy wykonuje w `bursty` mniej pracy, więc niższa energia nie musi oznaczać lepszej wydajności energetycznej.
- RAPL obejmuje tylko część zużycia energii komputera, a wyniki dotyczą jednego komputera.
- Sterownik reaguje co 0,5 s, a `schedutil` znacznie częściej, więc może przegrywać pod względem czasu.
- Emulator ma jedną częstotliwość dla całego procesora i nie modeluje turbo.
