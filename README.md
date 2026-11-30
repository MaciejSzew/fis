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
| Funkcje trójkątne i trapezowe | Teoretyczne uzasadnienie ich powszechnego użycia | [2] |
| Sąsiednie zbiory zachodzą tak, że stopnie sumują się do 1 | Podział Ruspiniego: brak luk i płynne przejścia | [3] |
| Wykorzystanie procesora: „niskie” do 20%, „wysokie” od 80% | Domyślne progi Linuksa: `down_threshold` = 20 (governor conservative) i `up_threshold` = 80 (governor ondemand) | [4], [5] |
| Krok wyjścia 5% (oraz 10% i 20% jako mocniejsze reakcje) | Governor conservative domyślnie zmienia taktowanie o 5% częstotliwości maksymalnej | [4] |
| Temperatura CPU do 100°C, „wysoka” w pełni od 85°C | Procesor sam zwalnia po przekroczeniu Tj,max: zwykle 100–110°C u Intela, 95°C np. w AMD Ryzen 7 7700. Od 85°C zostaje zapas co najmniej 10°C | [6], [7] |
| Emulator wzorowany na AMD Ryzen 7 7700: 8 rdzeni, maksymalne taktowanie 3800 MHz, 65 W przy pełnym obciążeniu | Ryzen 7 7700: 8 rdzeni, taktowanie bazowe 3,8 GHz, TDP 65 W. Boost do 5,3 GHz jest pominięty, a pojemność C = 1,37 dobrano tak, żeby przy 3,8 GHz moc wynosiła 65 W | [7] |
| Moc ~ C·V²·f, napięcie rośnie razem z częstotliwością | Model mocy dynamicznej CMOS stosowany w pracach o DVFS | [8] |
| Stała czasowa nagrzewania τ = 20 s | Stała czasowa radiatora jest rzędu dziesiątek sekund | [9] |
| Opór cieplny 0,9 K/W (bez sterownika ok. 89°C przy 65 W) | Słabsze, fabryczne chłodzenie. Testy pokazały, że 65-watowy i7-12700 z fabrycznym coolerem Intela dochodzi do 100°C | [10] |
| Rozmyte sterowanie temperaturą procesora | Takie podejście jest stosowane w badaniach jako alternatywa dla regulatora PID | [11] |
| Minimalne taktowanie 800 MHz, napięcie 0,7–1,2 V | Przyjęte. Najniższy punkt pracy (LFM) i zakres napięć różnią się między modelami, a znalezione źródła nie podają jednej wartości | — |
| Zmiana wykorzystania ±20 i ±50 p.p., krok 0,5 s, wygładzanie α = 0,5 | Decyzje projektowe. Linux sprawdza obciążenie zwykle co ~10 ms, a 0,5 s wybrano, żeby zmiany były widoczne na wykresach | — |

1. T. Takagi, M. Sugeno, *Fuzzy identification of systems and its applications to modeling and control*, IEEE Trans. Systems, Man, and Cybernetics, SMC-15(1), 1985, s. 116–132.
2. W. Pedrycz, *Why triangular membership functions?*, Fuzzy Sets and Systems 64(1), 1994, s. 21–30, doi:10.1016/0165-0114(94)90003-5.
3. E. H. Ruspini, *A new approach to clustering*, Information and Control 15(1), 1969, s. 22–32.
4. Dokumentacja jądra Linux, *CPU frequency governors*: https://www.kernel.org/doc/Documentation/cpu-freq/governors.txt
5. Kod jądra Linux, `drivers/cpufreq/cpufreq_ondemand.c` (`DEF_FREQUENCY_UP_THRESHOLD = 80`).
6. Intel, *Information about Temperature for Intel Processors*: https://www.intel.com/content/www/us/en/support/articles/000005597.html
7. AMD, *Ryzen 7 7700*: https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-7-7700.html
8. A. Beloglazov i in., *A Taxonomy and Survey of Energy-Efficient Data Centers and Cloud Computing Systems*, 2010: https://arxiv.org/abs/1007.0066
9. J. Srinivasan, S. V. Adve, *The Importance of Heat-Sink Modeling for DTM and a Correction to "Predictive DTM for Multimedia Applications"*, WDDD 2005: https://pharm.ece.wisc.edu/wddd/2005/papers/WDDD05_srinivasan.pdf
10. PC Gamer, *Intel's upcoming Alder Lake stock cooler gets tested*: https://www.pcgamer.com/intels-upcoming-alder-lake-stock-cooler-gets-tested
11. G. Bambini i in., *Modeling and Controlling Many-Core HPC Processors: an Alternative to PID and Moving Average Algorithms*, 2024: https://arxiv.org/abs/2405.18030
