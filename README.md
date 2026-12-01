# Rozmyty sterownik taktowania CPU

Projekt FIS. Sterownik Sugeno co 0,5 s zmienia maksymalne taktowanie emulowanego procesora (wzorowanego na AMD Ryzen 7 7700) na podstawie wykorzystania procesora, tego, jak szybko wykorzystanie się zmienia, i temperatury CPU. Całość jest w jednym pliku `fis_cpu.py`.

## Uruchomienie

Wymagany Python 3.10 lub nowszy.

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python fis_cpu.py
```

Na Linuksie i macOS zamiast `.venv\Scripts\` wpisz `.venv/bin/`.

### Analiza wyników

```bash
.venv\Scripts\python fis_cpu.py --analiza
```

Wypisuje w konsoli tabelę scenariuszy i porównanie energii, a w katalogu `wyniki/` zapisuje:

| Plik | Zawartość |
|---|---|
| `scenariusze.csv` | 7 scenariuszy: wejścia, wynik, oczekiwany kierunek zmiany, aktywne reguły z siłą |
| `funkcje_przynaleznosci.png`, `parametry_zbiorow.csv` | Wykresy i parametry zbiorów rozmytych |
| `reguly.csv` | Pełna baza 17 reguł |
| `powierzchnie.png` | Powierzchnie 3D: zmiana taktowania od wykorzystania i temperatury przy zmianie wykorzystania −30, 0 i +30 p.p. |
| `trendy_2d.png` | Przekroje 2D: wynik od każdego wejścia przy pozostałych ustalonych |
| `symulacja.png`, `symulacja.csv` | Ten sam 300-sekundowy profil zapotrzebowania ze sterownikiem i przy stałych 3800 MHz, dla dwóch wariantów chłodzenia: energia, temperatura maksymalna, odsetek wykonanej pracy |
| `strojenie.png`, `strojenie.csv` | Warianty strojenia na tym samym profilu oraz przebiegi przed strojeniem i po nim |

### Strojenie

Pierwsza wersja sterownika oscylowała przy pełnym obciążeniu. Przy słabym chłodzeniu (1,5 K/W) taktowanie skakało w zakresie około 800–3400 MHz, a drgania wygasały dopiero po ponad 100 s. Przyczyna: temperatura reaguje na zmianę taktowania z opóźnieniem (stała czasowa 20 s). Sterownik widzi więc przegrzanie za późno, za mocno obniża taktowanie, a potem za mocno je podnosi.

Zmiany w samej bazie reguł nie pomogły (`strojenie.csv`, profil z symulacji, chłodzenie 1,5 K/W):

| Wariant | Energia [J] | Temp. maks. [°C] | Wahania taktowania w 100–150 s [MHz] |
|---|---|---|---|
| przed strojeniem | 7559 | 78,0 | 636 |
| R1: −20% → −10% | 7796 | 81,0 | 626 |
| wszystkie wyjścia reguł ×0,5 | 7525 | 79,7 | 556 |
| **prognoza temperatury za 5 s** | **7490** | **73,0** | **0** |

Wybrany wariant: model zamiast bieżącej temperatury dostaje temperaturę prognozowaną za 5 s, czyli T + 5 s · dT/dt, z dwóch ostatnich pomiarów. Zbiory i reguły się nie zmieniły. Działa to jak człon różniczkujący w regulatorze PID: sterownik widzi, że temperatura szybko rośnie, i zwalnia, zanim procesor się przegrzeje. Horyzont 5 s wybrano z wartości 5, 10 i 20 s jako najkrótszy, który usuwa oscylacje. Dłuższe horyzonty obniżały taktowanie bardziej, niż było trzeba, kosztem wykonanej pracy.

Ograniczenie: pochodna wzmacnia szum czujnika. W emulatorze szumu nie ma, a na prawdziwym procesorze temperaturę trzeba by przed różniczkowaniem wygładzić.

Emulator nie ma wbudowanego dławienia termicznego procesora, więc przy stałym taktowaniu i słabym chłodzeniu temperatura może przekroczyć Tj,max. Na prawdziwym procesorze sprzęt by wtedy sam zwolnił.

## Co widać w oknie

- **Po lewej:** wykorzystanie procesora, maksymalne taktowanie i temperatura CPU w czasie.
- **Na środku:** funkcje przynależności trzech wejść (temperatura to prognoza za 5 s, patrz „Strojenie”). Przerywana linia to bieżąca wartość, a w legendzie są stopnie przynależności.
- **Po prawej:** wszystkie 17 reguł z siłą zadziałania i wynik wnioskowania (zmiana maksymalnego taktowania).
- **Na dole:** suwaki do sterowania emulatorem: zapotrzebowanie na moc, liczba zajętych rdzeni, temperatura otoczenia i słabość chłodzenia.

## Jak to działa

Co 0,5 s:

1. Emulator liczy wykorzystanie, moc i temperaturę wirtualnego procesora.
2. Sterownik wygładza wykorzystanie, liczy, o ile zmieniło się od poprzedniego kroku, i prognozuje temperaturę za 5 s.
3. Model rozmyty: rozmywa trzy wejścia, liczy siłę reguł (minimum przesłanek) i zwraca zmianę maksymalnego taktowania jako średnią wyjść reguł ważoną ich siłą.
4. Sterownik ustawia nowe maksymalne taktowanie, które wpływa na następny krok emulatora.

Parametry emulatora są przyjęte, a nie zmierzone, więc wyniki to symulacja, a nie pomiar prawdziwego procesora.

## Skąd te liczby

Część wartości ma źródło w dokumentacji albo w literaturze. Pozostałe to decyzje projektowe i tak są oznaczone.

| Wartość | Uzasadnienie | Źródło |
|---|---|---|
| Model Sugeno rzędu 0, AND = min, średnia ważona | Klasyczna postać modelu Takagi–Sugeno | [1] |
| Funkcje trójkątne i trapezowe, sąsiednie stopnie sumują się do 1 | Proste, czytelne i uzasadnione teoretycznie. Brak luk między zbiorami daje płynne przejścia | [2] |
| Wykorzystanie procesora: „niskie” do 20%, „wysokie” od 80% | Domyślne progi Linuksa: `down_threshold` = 20 (governor conservative) i `up_threshold` = 80 (governor ondemand) | [3] |
| Krok wyjścia 5% (oraz 10% i 20% jako mocniejsze reakcje) | Governor conservative domyślnie zmienia taktowanie o 5% częstotliwości maksymalnej | [3] |
| Emulator wzorowany na AMD Ryzen 7 7700: 8 rdzeni, 3800 MHz, 65 W, „wysoka” temperatura w pełni od 85°C | Ryzen 7 7700: 8 rdzeni, taktowanie bazowe 3,8 GHz, TDP 65 W, Tj,max 95°C (od 85°C zostaje 10°C zapasu). Boost do 5,3 GHz pominięty, pojemność C = 1,37 dobrana tak, żeby przy 3,8 GHz moc wynosiła 65 W | [4] |
| Moc ~ C·V²·f, napięcie rośnie razem z częstotliwością | Model mocy dynamicznej CMOS stosowany w pracach o DVFS | [5] |
| Stała czasowa τ = 20 s, opór cieplny 0,9 K/W | Przyjęte. Radiator nagrzewa się w ciągu dziesiątek sekund, a 0,9 K/W odpowiada słabszemu chłodzeniu (bez sterownika ok. 88,5°C przy 65 W) | — |
| Minimalne taktowanie 800 MHz, napięcie 0,7–1,2 V | Przyjęte. Najniższy punkt pracy i zakres napięć różnią się między modelami procesorów | — |
| Zmiana wykorzystania ±20 i ±50 p.p., krok 0,5 s, wygładzanie α = 0,5 | Decyzje projektowe. Linux sprawdza obciążenie zwykle co ~10 ms, a 0,5 s wybrano, żeby zmiany były widoczne na wykresach | — |

1. T. Takagi, M. Sugeno, *Fuzzy identification of systems and its applications to modeling and control*, IEEE Trans. Systems, Man, and Cybernetics, SMC-15(1), 1985, s. 116–132.
2. W. Pedrycz, *Why triangular membership functions?*, Fuzzy Sets and Systems 64(1), 1994, s. 21–30, doi:10.1016/0165-0114(94)90003-5.
3. Dokumentacja i kod jądra Linux: *CPU frequency governors* (https://www.kernel.org/doc/Documentation/cpu-freq/governors.txt) oraz `drivers/cpufreq/cpufreq_ondemand.c` (`DEF_FREQUENCY_UP_THRESHOLD = 80`).
4. AMD, *Ryzen 7 7700*: https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-7-7700.html
5. A. Beloglazov i in., *A Taxonomy and Survey of Energy-Efficient Data Centers and Cloud Computing Systems*, 2010: https://arxiv.org/abs/1007.0066
