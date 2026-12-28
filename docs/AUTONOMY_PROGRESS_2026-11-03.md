# Próba doprowadzenia do pierwszej partii — wynik

**Stan: działająca pętla diagnostyczna na filmie; brak gotowości do samodzielnego meczu w oficjalnym kliencie.** Nie uruchamiano gry, transportu wejścia, treningu ani pobierania bazy. Sumy SHA256 istniejących modeli nie zmieniły się.

## Co wykonano

- Zbadano możliwość rozpoznawania typu karty niezależnie od ilustracji. Próby ramek i kolorów liczników nie odróżniały bezpiecznie wszystkich obiektów; OCR dwóch wariantów wycinków liczników pozostał nieznany. Nie dodano klasyfikatora opartego na obniżeniu progów lub nazwie screenshotu. Artefakty: `runs/dobota_shop_kind_probe.json`, `dobota_kind_ocr_probe.json`, `dobota_kind_tight_probe.json`.
- Wykonawca `autonomous_loop` dostał opcjonalne `blocked_grace_frames`: może przeczekać ograniczoną liczbę nowych niepewnych klatek bez wywołania transportu. Domyślna wartość 0 zachowuje wcześniejsze zachowanie; test jawnie włącza okres rozgrzewki. Nie zmieniono wymagań legalności i geometrii akcji.
- Dodano ochronę przed cofniętym zegarem, powtarzaniem decyzji na identycznych pikselach oraz obsługę końca źródła jako `source_exhausted`, a nie zakończonego meczu. Niepewny skutek już wysłanego ruchu nadal nie jest ponawiany.
- `first_hs_match.py --video-manifest ...` uruchamia obserwator, tracker, model BC+GRU, ranking, panel i kontrolę przebiegu bezpośrednio na manifestach ekstraktora filmu. Pamięć ruchu kart i `ObservationGuard` używają czasu filmu. Raport zawiera indeks oryginalnej klatki i źródło. Data analizy pozostaje datą analizy; nie wymyślamy czasu UTC nagrania.
- Walidacja manifestu odrzuca niespójne FPS/czasy, cofnięte lub powtórzone indeksy oraz ścieżki wychodzące poza katalog klatek. Tryb jest wyłącznie diagnostyczny i nie przełącza się na przechwytywanie gry.

## Wyniki z rzeczywistego filmu

Sesja: `runs/dobota_video_20261103/timed_loop/20261103_125510_659557d6/`.

34 kolejne obrazy, 88,000–96,800 s filmu, z rzeczywistym odstępem 0,2667 s:

| Wynik | Liczba klatek |
|---|---:|
| Rozpoznana faza zakupów | 33 |
| Faza nieznana | 1 |
| Wybrany przez ranking Refresh z potwierdzonym kontraktem UI | 5 |
| WaitUntilCombat | 28 |
| Brak wyboru | 1 |
| Potwierdzony Buy lub Play | 0 |

Kontrola przebiegu: 4 nowe komunikaty diagnostyczne oraz 30 stanów `awaiting_observed_change`. Liczba 5 klatek z Refresh nie oznacza pięciu wykonanych odświeżeń. Wejście było wyłączone przez cały test; nie zgłoszono wykonania ruchu. Podsumowanie maszynowe: `runs/dobota_timed_loop_summary.json`, log `runs/dobota_timed_loop.log`.

Z 50 raportów Buy w sekwencji wszystkie miały niepotwierdzone `live_cost`, `affordable`, `buy_enabled` i `unobstructed`. Na 43 raportach brakowało także potwierdzonego typu obiektu; 29 nie miało potwierdzonej pojemności ręki. To liczby braków w raportach, nie odsetki błędów na oznaczonym zbiorze testowym. Odczyt złota i same pozycje nie wystarczają do zastąpienia tych danych.

## Testy

23 testy ukierunkowane zaliczone (`runs/video_closed_loop_tests.log`): walidacja czasu filmu, rozgrzewka, ograniczenie niepewności, brak powtórzeń i koniec źródła; dotychczasowe transakcje oraz ekstrakcja filmu. Pozytywny test pełnego przebiegu oczekiwanie → walka → koniec dotyczy atrap, nie oficjalnego klienta.

Pełna regresja: **345 testów i 20 podtestów zaliczonych**, 118,53 s, bez błędów (`runs/video_closed_loop_full_tests.log`).

## Dlaczego nie ogłaszamy gotowości

Nie uzyskano potwierdzonej legalności zakupów i zagrywania na prawdziwych obrazach. Pozostają bieżące ceny, dostępność interakcji, pochodzenie przemieszczanej karty i jej indeks ręki oraz zgodność reguł wariantów z wersją klienta. Na nagraniu nie ma pełnego meczu zakończonego ekranem wyniku; ten fragment nie może potwierdzić przejścia całej partii. Transport oficjalnego klienta pozostaje wyłączony.

Wymagania ceny/grywalności muszą mieć rzeczywiste źródło: widoczny dowód UI albo zweryfikowane reguły przypisane do wersji gry i wariantu. Ustawienie ceny 3/0, `play_enabled=True` lub slotu ręki 0 na podstawie typowej rozgrywki nie jest rozwiązaniem. Dostępny materiał pozwolił poprawić i zweryfikować pętlę, ale nie dostarczył tych brakujących potwierdzeń. Trening modelu nie był uruchamiany.

## Jedna komenda odtworzenia testu

Z katalogu projektu, bez uruchomionego Hearthstone:

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --video-manifest runs/dobota_video_20261103/purchase_play_dense/manifest.json --output-root runs/verified_video_replays
```

Każde uruchomienie zapisuje nową sesję z panelami, rankingiem i powodami blokad. Nie wykonuje kliknięć.
