# Synchronizacja obrazu, logów i propozycji BC+GRU — 4 listopada 2026

## Zaimplementowane

- Parser `hs_observer/power_options.py` odtwarza strefy, pozycje, kontrolera, typ i dostępny koszt własnych kart z jawnych wpisów GameState. Nie wypełnia brakujących pól zerami. Kompletność planszy/ręki/sklepu wymaga inicjalizacji i spójnych pozycji.
- Jawny stan serwera ma pierwszeństwo przed opóźnionym opisem encji w pakiecie opcji. Przykład rzeczywisty: opcja nadal opisuje kartę jako HAND, mimo wcześniejszego przejścia do PLAY. Zapobiega to ponownej propozycji zagrania tej samej karty.
- Dodano kandydatów Play dla własnej karty w ręce: wyłącznie jawna opcja POWER bez błędu i dodatkowych celów, znany typ, dla stronnika potwierdzone wolne miejsce. Mapowanie obejmuje lewą pozycję, nie wszystkie możliwe ustawienia. Celowane zagrania i nieobsługiwane podopcje pozostają zablokowane.
- `hs_observer/log_effects.py` porównuje kolejne kompletne pakiety tej samej gry, źródła i perspektywy. Wymaga zdarzenia PLAY z dokładnym aktorem/celem oraz zgodnego przejścia encji. Sam spadek liczby kart nie potwierdza wykonania.
- `hs_observer/replay_sync.py` szuka przedziałów przesunięcia zegarów na podstawie potwierdzonych ID, pozycji i liczebności. Wymaga dwóch różnych stanów wizualnych i jednej zgodnej gry. Nie wybiera arbitralnej sekundy. Zmiana stanu w logu kończy ważność pakietu.
- `synchronize_hs_replay.py` zapisuje nowy raport łączący klatki z archiwalnymi propozycjami istniejącego BC+GRU. Nie jest wykonawcą. Historia GRU jest resetowana także między źródłami logów.

## Rzeczywiste dane i wyniki

Log: `C:\Program Files (x86)\Hearthstone\Logs\Hearthstone_2026_11_03_00_59_30\Power.log`, 33 723 wiersze, 29 kompletnych pakietów Battlegrounds. Pozostałe tryby nie mogą dostarczać kandydatów. Żadnej konfiguracji klienta nie zmieniano.

W końcowej wersji, uwzględniającej potwierdzoną kompletność stref, istniejący model wybrał 15 Buy, 6 Play i 8 Sell. W 19 pakietach pominął najwyższą surową propozycję na rzecz obsługiwanego kandydata. Osiem propozycji ma zgodny późniejszy efekt historyczny: sześć Play, jeden Buy i jeden Sell. To zgodność z działaniami zapisanymi wcześniej przez klienta, nie ruchy wykonane przez naszego bota. Ceny sklepowe nie są wyprowadzane z tagu COST stronnika. Wcześniejszy wariant wejścia bez potwierdzonej kompletności stref wybierał inne akcje; podane tutaj liczby pochodzą wyłącznie z końcowego raportu.

Raport źródłowy: `runs/power_options/bg_options_5db7e0cd8e/report.json`.

Sprawdzono również niezależny mieszany log `Hearthstone_2026_11_03_12_20_29`: 1 040 018 wierszy, 540 przyjętych pakietów BG, 27 pakietów innych trybów odrzuconych, 20 niekompletnych/nieobsługiwanych pominiętych. Parser uzyskał 441 kandydatur Play, 1748 Buy, 3027 Sell, 420 Refresh i 540 Freeze. To test parsera na drugim źródle, bez uruchamiania modelu i bez potwierdzania pozycji na obrazie. Raport: `runs/power_options/bg_options_22bd4c9f81/report.json`.

Nagranie: 34 rzeczywiste klatki, sekundy 88–96,8, sesja `runs/dobota_video_20261103/shop_tier_identity/20261103_135649_32db5467`. Pięć klatek z potwierdzonymi tożsamościami służy do kalibracji. Wszystkie dopuszczalne przesunięcia pozwalają powiązać 14 klatek z jednym pakietem; pozostałe 20 jest niejednoznacznych lub wypada poza ważność pakietu. Powiązane klatki otrzymują archiwalne propozycje: 1 Play, 2 Buy, 11 Sell. To liczby klatek, nie odrębnych ruchów.

Raport: `runs/synchronized_replays/synchronized_757a2b75d7/report.json`. Pierwszy powiązany Play dotyczy BG28_810, slot ręki 0, akcja 46; nie oznacza to tożsamości tej karty w dowolnym późniejszym slocie 0.

Kalibracja korzysta z całego fragmentu offline. Nie jest niezależnym testem synchronizacji online ani walidacją pełnej partii. Zegar logu to czas doby, nie potwierdzony UTC. Żadna historyczna propozycja nie otrzymuje uprawnienia wykonania na żywo.

## Testy i zachowanie modeli

Testy obejmują opóźnione metadane stref, ujawnianie encji, brak inicjalizacji, wygaśnięcie pakietu, wymagane zdarzenie i skutek ruchu, różne źródła/gier/tryby, niekompletne pakiety, dwuznaczną synchronizację i niepoprawne zegary. Końcowa pełna regresja: **398 testów i 20 podtestów zaliczonych**, bez błędów, 120,69 s. Log: `runs/log_sync_full_tests_20261104_final.log`. Dodano 11 testów względem poprzedniego wyniku 387. Kompilacja zmienionych modułów również przeszła.

SHA256 modeli pozostają zgodne z wcześniejszymi:

- BC+GRU: `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`.
- PPO: `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`.

Nie uruchamiano treningu, Hearthstone, pobierania kart ani wejścia do oficjalnego klienta. Istniejące dane pozostają zachowane; wyniki trafiają do nowych katalogów.

## Co blokuje pierwszą autonomiczną partię

1. Synchronizacja jest historyczna. Trzeba potwierdzać aktualną grę, perspektywę, świeżość i zgodność obrazu z pakietem w czasie rzeczywistym, także przy obrocie logów i animacji.
2. Nie wszystkie wybory bohatera, efekty wymagające celu, odkrycia i inne dodatkowe ekrany mają obsługiwane mapowanie.
3. Potrzebna jest weryfikacja cyklu decyzja–skutek w świeżej sesji. Zbieżność z historycznym działaniem nie jest potwierdzeniem wykonania przez bota.
4. Ta ścieżka nie wysyła wejścia do klienta; nie obchodzono wcześniejszych ograniczeń transportu. Nie deklarujemy rozegrania ani gotowości pełnej autonomicznej partii.

## Powtórzenie analizy offline

Z katalogu projektu, bez uruchamiania gry:

```powershell
.\.venv\Scripts\python.exe synchronize_hs_replay.py --session runs/dobota_video_20261103/shop_tier_identity/20261103_135649_32db5467 --options-report runs/power_options/bg_options_5db7e0cd8e/report.json
```
