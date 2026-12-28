# Nasz BC+GRU połączony z wykonawcą

Ten test dotyczy decyzji istniejącego modelu, a nie decyzji asystenta klikającego w grze. Nie uruchamiano klienta, treningu ani pobierania kart. Nie wysłano wejścia do oficjalnego Hearthstone.

## Implementacja

`hs_observer/model_executor.py` łączy:

1. Istniejący `PartialRecommender` i checkpoint BC+GRU.
2. Historię częściowych obserwacji kodowaną dotychczasowym `encode`.
3. Ranking wszystkich 245 akcji przez `rank_actions`.
4. Sprawdzenie aktualnego, potwierdzonego kontraktu UI dla wybranej akcji.
5. Powiązanie planu z konkretną klatką i przekazanie go do istniejącego `ActionTransaction` / `autonomous_loop`.
6. Oczekiwanie na potwierdzony skutek przed następną decyzją.

Transport istnieje tu **wyłącznie dla jawnej atrapy** `MockBattlegroundsUI`. Nie ma API wejścia Windows, połączenia z procesem gry ani opcji włączenia transportu klienta. Obserwacja o źródle `live_window` jest odrzucana przez ten runner przed wywołaniem modelu. Geometria oraz skrót stanu w testach są syntetyczne i tak oznaczone, nie pochodzą z obrazu.

Dodano `first_hs_match.py --mock-match`. Komenda uruchamia nasz model i wykonawcę zamiast dotychczasowego oddzielnego wyświetlania rankingu. Źródło stanów to jawna atrapa dwóch tur, nie TavernGym ani odtworzenie screenshotów. Dostępność przycisków, koszty, tożsamości i geometria w niej są danymi testowymi. Nie trafiają do rozpoznawania prawdziwych obrazów i nie uzupełniają braków w obserwatorze.

## Faktyczne uruchomienie oryginalnego checkpointu

Komenda:

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mock-match --output-root runs/model_executor
```

Raport: `runs/model_executor/model_executor_mock_4a618bdb7d/report.json`, log `runs/model_executor_actual_bc_gru.log`.

Model sam wybrał:

| Etap | Indeks akcji | Wybór |
|---|---:|---|
| Wybór opcji | 31 | Choose(1) |
| Tura 1 | 8 | Buy(0) |
| Tura 1 | 46 | Play(hand=0, pos=0) |
| Tura 1 | 0 | Oczekiwanie |
| Tura 2 | 8 | Buy(0) |
| Tura 2 | 47 | Play(hand=0, pos=1) |
| Tura 2 | 0 | Oczekiwanie |

Wynik: 12 obserwacji, 9 wywołań modelu, 7 poleceń do atrapy, **7 potwierdzonych skutków**, zakończenie scenariusza. Pierwsze dwie niepewne obserwacje nie uruchomiły poleceń. Nie podstawiono listy ruchów jako odpowiedzi modelu. Scenariusz ogranicza dostępność ruchów; ten wynik nie mierzy skuteczności strategii ani rozpoznawania ekranu.

Checkpoint SHA256 po uruchomieniu pozostał `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`. Model PPO również zachował wcześniejszą sumę. Brak treningu i nowych wag.

## Testy błędów

Nowe testy obejmują cały scenariusz z rankingiem pomijającym nielegalną pierwszą propozycję, poprawne wstawienie na pozycji 1 dopiero przy zajętej planszy, brak ponawiania po niepotwierdzonym skutku, blokadę źródła live, niepoprawne logity i limit długości. Przy symulowanym braku efektu wykonano tylko jedno polecenie do atrapy, a pętla zakończyła się `unverified_stop`. Brak efektu nie jest traktowany jako sukces.

Raportowanie rozróżnia próby wywołania modelu od poprawnych rankingów. NaN zatrzymuje wybór; nie jest zamieniany na logit 0 ani zastępczą decyzję.

Testy ukierunkowane: 26 zaliczonych (`runs/model_executor_tests.log`), końcowa regresja nowego modułu: 6 zaliczonych (`runs/model_executor_final_regression.log`). Pełny zestaw: **354 testy i 20 podtestów zaliczonych**, bez błędów, 173,16 s (`runs/model_executor_full_tests.log`).

## Czego to nie rozwiązało

To działające połączenie naszego modelu z wykonawcą na atrapach. **Nie potwierdza gotowości do samodzielnej partii na prawdziwym ekranie.** Na rzeczywistych klatkach nie wolno podstawiać testowych cen, slotów, `buy_enabled` ani `play_enabled`. Braki potwierdzenia Buy/Play opisane w `BUY_PLAY_PREFLIGHT_2026-11-03.md` pozostają. Ten runner nie obchodzi wcześniejszej blokady automatycznej kontroli klienta ani mechanizmu zatwierdzania wejścia.
