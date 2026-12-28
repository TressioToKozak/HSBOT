# Postęp: warianty kart i opcje prawdziwego klienta

Cel pozostaje ten sam: decyzje naszego istniejącego BC+GRU, bez ręcznej gry asystenta. Nie uruchamiano treningu ani wejścia klienta, nie zmieniano checkpointów, konfiguracji Hearthstone lub bazy kart.

## 1. Poprawione rozróżnianie kart na obrazie

`shop_tier.py` odczytuje gwiazdki z bieżącej odznaki obiektu. Sprawdza ich wyśrodkowanie, symetrię i podstawową geometrię. Jedna ocalała gwiazdka z czterech jest odrzucana zamiast ogłoszenia poziomu 1. `HandCardVerifier` wymaga dwóch zgodnych klatek; zmiana źródła i zasłonięcie odznaki cofają potwierdzenie.

Dopasowanie katalogowe może teraz korzystać z potwierdzonego poziomu. Kandydaci o sprzecznym poziomie nie są wybierani. Podobne nazwy służą wyłącznie rozszerzeniu wyszukiwania referencji, nie ustalaniu tożsamości. Nadal obowiązują dotychczasowe progi SIFT/RANSAC. Niepewny lub zapamiętany poziom nie jest filtrem.

Na trzech sprawdzonych wycinkach połączenie ilustracji i poziomu 1 rozstrzygało rodzinę na `BGS_119` (Crackling Cyclone), zamiast podobnego wariantu `BG34_Giant_012` (Timewarped Cyclone). W lokalnej bazie te karty mają różne poziomy i teksty zasad. Dokładny wariant złoty/normalny i zgodność zachowania z bieżącym klientem nadal nie wynikają z samej ilustracji.

Odtworzenie 34 klatek z BC+GRU: `runs/dobota_video_20261103/shop_tier_identity/20261103_135649_32db5467/`. Uzyskano 44 potwierdzone odczyty poziomu oraz 12 wystąpień potwierdzonej rodziny BGS_119; są to wielokrotne odczyty tych samych kart, nie 44/12 różnych obiektów ani pomiar dokładności całego systemu. W ścieżce opartej tylko na ekranie Buy/Play pozostają niepotwierdzone. Podsumowanie: `runs/shop_tier_identity_summary.json`.

## 2. Istniejące logi — nowe źródło dowodów

Znaleziono istniejące pliki `Power.log` w katalogu instalacji. Konfiguracji `log.config` nie zmieniono. Zapis zawiera zarówno Ustawkę, jak i standardowy Hearthstone, dlatego nie można używać go bez podziału na gry i tryby.

Dodano `PowerOptionsParser` i `audit_bg_power_options.py`:

- Wymagany jawny `GT_BATTLEGROUNDS` po `GameState` CREATE_GAME. Standard, nieznany tryb i Duos są odrzucane w tym prototypie przeznaczonym dla zwykłej ośmioosobowej Ustawki.
- Powielone CREATE_GAME z `PowerTaskList` nie resetuje kontekstu `GameState`.
- Parser czyta opublikowane przez klienta opcje i osobne cele pomocniczych akcji DragBuy/DragSell, Refresh i Freeze. Samo `error=NONE` na obiekcie sklepu nie jest interpretowane jako legalny zakup.
- Dla zakupu/sprzedaży wymagane są zgodne `error=NONE` rodzica i celu, właściwy kontroler oraz pozycja w odpowiednim zakresie. Nieznane błędy numeryczne, np. 127, nie są traktowane jako sukces. Sprzeczne przypisanie dwóch obiektów do jednego indeksu jest blokowane.
- Niekompletny pakiet przy końcu pliku oraz nieobsłużone podopcje nie dostarczają kandydatów.
- Nie są przechowywane nazwy graczy, identyfikatory kont ani surowe wiersze. Tożsamości obcej ręki i ukrytych stref są redagowane.

Każdy wynik ma `screen_binding=unknown` oraz `executable=false`. Opcja była dostępna w historycznym zapisie; nie dowodzi to dostępności na obecnym ekranie. Parser nie wypełnia domyślnymi wartościami ceny, złota, typu karty ani kompletności stref.

## 3. Faktyczne wyniki na logach

Archiwalny log sesji `Hearthstone_2026_11_03_00_59_30`:

- 33 723 wiersze, 29 kompletnych pakietów BG.
- 34 kandydatury zakupu, 40 sprzedaży, 18 odświeżenia, 29 zamrożenia. To liczby kandydatów w pakietach, nie liczby wykonanych ruchów.
- Pierwsza oferta w logu zawiera ID BG25_001 oraz dwie karty BGS_119. To niezależne dane klienta; nie przypisano ich automatycznie do klatek filmu bez synchronizacji.

Niezależny mieszany log sesji `Hearthstone_2026_11_03_12_20_29`:

- 1 040 018 wierszy, 540 przyjętych pakietów BG, **27 pakietów innych trybów odrzuconych**, 20 niekompletnych/nieobsługiwanych pakietów pominiętych.
- 1225 kandydatur zakupu i 2812 sprzedaży. Nie wykonano żadnej z nich.
- Raport: `runs/power_options/bg_options_8dbc431724/report.json`, log `runs/bg_power_mixed_mode_actual.log`.

## 4. Nasz model na rzeczywistych historycznych opcjach

`log_model_review.py` podaje istniejącemu BC+GRU tylko dostępne ID i pozycje z pakietów. Nie uzupełnia złota, cen, fazy lub liczebności niewidocznych stref. Model używa dotychczasowych masek braków. Jego ranking jest filtrowany zarejestrowanymi kandydatami klienta. Zamrożenie nie jest automatycznym ruchem awaryjnym; ta ścieżka nie wybiera go przy braku aktywnego kandydata.

W 29 pakietach model wybrał:

| Rodzaj propozycji | Liczba |
|---|---:|
| Buy | 6 |
| Sell | 9 |
| Refresh | 12 |
| Brak obsługiwanego aktywnego kandydata | 2 |

Na 27 pakietach pominął swoją najwyższą propozycję. Pierwszy wybór to **Buy(1), indeks 9, BGS_119, piąte miejsce w rankingu**. Jest to propozycja na podstawie historycznych opcji prawdziwego klienta, nie aktualne polecenie ani wykonany zakup.

Raport: `runs/power_options/bg_options_48ab76cdd2/report.json`, część `model_review`; log `runs/bg_power_options_model_actual.log`.

## 5. Testy i stan końcowy

11 testów odznak i tożsamości oraz 11 testów parsera/opcji i wejścia modelu przeszło. Pełna regresja: **387 testów i 20 podtestów zaliczonych**, bez błędów, 179,40 s (`runs/bg_log_and_tier_full_tests.log`). Sumy SHA256 PPO i BC+GRU zachowane.

W tym etapie uzyskaliśmy rzeczywiste ID oraz dowody dostępnych celów akcji, których brakowało na obrazie. Nie ogłaszamy gotowości do samodzielnej partii. Pozostaje powiązanie bieżącej klatki z właściwą grą, graczem i świeżym pakietem, obsługa Play/wyborów i celowania oraz potwierdzanie skutków. Parser nie ma transportu wejścia. Ograniczenia oficjalnego klienta i wcześniejsza blokada zatwierdzania nie są obchodzone.

Komenda powtórzenia analizy istniejącego logu z naszym modelem (nowy raport):

```powershell
.\.venv\Scripts\python.exe audit_bg_power_options.py --log "C:\Program Files (x86)\Hearthstone\Logs\Hearthstone_2026_11_03_00_59_30\Power.log" --model-review
```
