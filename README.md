# Rozmyty sterownik taktowania CPU

Sterownik Sugeno, który co 0,5 s ustawia maksymalne taktowanie emulowanego procesora na podstawie wykorzystania CPU, jego zmiany i temperatury. Cały projekt to plik `fis_cpu.py`.

## Uruchomienie

Wymagany Python 3.10+ oraz biblioteki `numpy` i `matplotlib` (`requirements.txt`).

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python fis_cpu.py             # okno z symulacją i suwakami (demo)
.venv\Scripts\python fis_cpu.py --analiza   # scenariusze, wykresy i strojenie do katalogu wyniki/
```

Na Linuksie i macOS zamiast `.venv\Scripts\` wpisz `.venv/bin/`.

## Dane

Projekt nie korzysta z zewnętrznych zbiorów danych. Dane generuje wbudowany emulator procesora. Jego parametry są przyjęte, a nie zmierzone. Wartości z zewnętrznych źródeł:

- Ryzen 7 7700 (8 rdzeni, 3,8 GHz, 65 W, Tj,max 95°C): https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-7-7700.html
- progi wykorzystania 20% i 80% oraz krok 5%, czyli domyślne wartości governorów Linuksa: https://www.kernel.org/doc/Documentation/cpu-freq/governors.txt
