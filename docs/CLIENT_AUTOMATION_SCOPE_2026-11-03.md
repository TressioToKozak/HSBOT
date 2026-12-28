# Zakres automatyzacji oficjalnego klienta

Weryfikacja z 2026-11-03 dotyczy zwykłej ośmioosobowej Ustawki wskazanej przez użytkownika. Wcześniejsza instrukcja użytkownika uzależniała wykonawcę od dopuszczenia zewnętrznej automatyzacji w danym środowisku. Nie przedstawiono autoryzacji Blizzarda dla tego projektu ani osobnego autoryzowanego środowiska testowego.

Oficjalna [Blizzard End User License Agreement](https://www.blizzard.com/en-gb/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement), w ograniczeniach licencji dotyczących botów, zabrania oprogramowania automatycznie kontrolującego grę lub jej część bez wyraźnej autoryzacji Blizzarda. To ograniczenie regulaminu usługi; nie twierdzimy, że każdy bot narusza prawo karne. Publiczny warunek nie potwierdza wyjątku dla zwykłego meczu Battlegrounds. Nie traktujemy braku antycheata, zwykłych kliknięć ani nieskutecznej gry jako autoryzacji.

Źródło sprawdzono przez indeks oficjalnej strony w wyszukiwarce. Bezpośredni odczyt HTML przez narzędzie zwrócił 403. Oficjalne odnośniki weryfikacyjne:

- [EULA, wersja en-GB](https://www.blizzard.com/en-gb/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement).
- [EULA, wersja en-US](https://www.blizzard.com/en-us/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement).

## Konsekwencje dla projektu

- Transport wejścia oficjalnego klienta pozostaje wyłączony. Nie dopisano automatycznego klikania, obchodzenia zabezpieczeń ani odczytu procesu gry.
- Samodzielne wykonywanie decyzji może być testowane w lokalnym TavernGym i na atrapach. Nie jest to rozegrana partia w oficjalnym kliencie.
- Obserwacja filmów, lokalne testy i rekomendacje diagnostyczne nadal działają. Ta weryfikacja nie potwierdza oddzielnie dopuszczalności każdego rodzaju asystenta używanego podczas meczu; nie należy przedstawiać jej jako takiej zgody.
- Poprawa rozpoznawania Buy/Play nie usuwa ograniczenia dotyczącego automatycznego sterowania usługą. Nie deklarujemy, że kolejne nagranie lub kolejna liczba zaliczonych testów zapewni możliwość automatycznej gry w zwykłej Ustawce.

## Wykonana analiza rozpoznawania

Sprawdzono, czy dodanie wcześniej rozpoznanej rodziny do kandydatów SIFT odzyska identyfikację zamrożonego Risen Ridera. `HandCardVerifier.recognize(..., candidate_ids=...)` może teraz otrzymać dodatkowe hipotezy, ale każda musi przejść niezmienione testy na bieżących pikselach. Nie podłączono automatycznego podnoszenia faktów z pamięci do potwierdzonych.

Na sześciu rzeczywistych wycinkach dodanie kandydata nie poprawiło liczby zaakceptowanych dopasowań: 3/6 przed i po. Na klatce 2736 poprawny kandydat dał tylko 7 inlierów, poniżej wymaganego minimum 12; pozostał nieznany. Nie obniżono progu, nie przypisano domyślnej tożsamości ani typu. Wyniki: `runs/dobota_seeded_retrieval_probe.json`.

Dodano regresje: błędny kandydat nie nadpisuje rzeczywistej ilustracji, poprawny kandydat nie potwierdza zasłoniętej karty, pusty obraz nie dziedziczy tożsamości. To rozszerzenie wyszukiwania i testy ostrożności, a nie odblokowanie Buy/Play.

## Faktyczny test autonomii lokalnej

Uruchomiono istniejący BC+GRU komendą `replay_ranked_actions.py --native-match --seed 1704`. Zakończył pełną partię TavernGym: **79 decyzji, 11 tur, 6. miejsce, 0 nielegalnych akcji**. Na 58 decyzjach ranking odrzucił pierwszą propozycję i wybrał niższą legalną. Nie uruchamiano treningu. Maska legalności pochodziła z lokalnego symulatora, więc wynik nie potwierdza poprawności obserwatora ani gry w oficjalnym kliencie.

Raport: `runs/ranked_replay_58050aa5/report.json`, log `runs/native_match_20261103_scope.log`. Zachowano modele i wszystkie wcześniejsze dane. Testy ukierunkowane: 17 zaliczonych (`runs/artwork_candidate_safety_tests.log`); pełna regresja: **348 testów i 20 podtestów zaliczonych**, bez błędów, 105,37 s (`runs/automation_scope_full_tests.log`).
