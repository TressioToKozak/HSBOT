# Wspólne akcje solo i Duetów — wynik implementacji

## Zmiany w kodzie

- Dodano jawny zakres wspólnych działań (`hs_observer/log_scope.py`). Opcja `--shared-duos` włącza diagnostyczną analizę własnych Buy/Sell, niecelowanego Play oraz opcji Refresh/Freeze. Nie oznacza obsługi całych Duetów. Nie dodano przekazywania, sterowania współgraczem, wyborów, mocy ani ulepszania bez odpowiedniego kontraktu.
- `PowerOptionsParser`, `audit_bg_power_options.py`, `PowerLogTail`, `LogScreenBridge`, ranking modelu i sprawdzanie skutków rozumieją ten zakres. Domyślny filtr nadal odrzuca inne tryby; Duety wymagają jawnej opcji. Ranking i weryfikacja skutków ponownie sprawdzają zakres, więc samo dopisanie nieobsługiwanej kandydatury do raportu nie daje rekomendacji.
- Cele zakupu muszą należeć do jednoznacznie ustalonego kontrolera sklepu. Niejednoznaczna lista sklep/współgracz nie uprawnia do zakupu. Własna ręka i plansza pozostają oddzielone od obiektów współgracza; cudze tożsamości ręki są redagowane.
- Historia GRU resetuje się przy zmianie perspektywy lub trybu. Diagnostyczna propozycja może zostać porzucona po potwierdzonym przejściu do walki, bez ogłaszania wykonania lub zgodnego skutku. Nie usuwa się w ten sposób zasad rzeczywistego wykonawcy — ścieżka logowa nadal nie wysyła wejścia.
- Naprawiono fałszywe wykrywanie kart stojących w sklepie jako kart poza slotami. Rozpoznana ilustracja mieszcząca się w bieżącej ramce sklepu nie jest dowodem przeciągania. Podobnie wycinek wyszukiwania sięgający ilustracji spoczywającej w obszarze ręki nie dowodzi ruchu karty. Testy prawdziwie przeciąganego Risen Rider nadal przechodzą.
- Dodano `replay_recorded_log_bridge.py`: odtwarzanie sesji z rzeczywistymi znacznikami czasu przechwytywania oraz jawnym przesunięciem UTC logu. Domyślnie cały przedział ±0,5 s musi mieścić się w jednym zgodnym pakiecie. To założenie wspólnego zegara hosta, nie zmierzona synchronizacja serwera i nie dowód świeżości live.
- `reanalyze_shared_sequence.py` przelicza zmienioną geometrię i rozpoznanie sklepu na oryginalnych obrazach, zapisując nowe katalogi. Zachowuje źródłowy czas przechwytywania i jawnie oznacza ponownie wykorzystane odczyty HUD/fazy. Nie podaje nowego czasu analizy jako czasu nagrania.

## Wyniki na rzeczywistym logu Duetów

Źródło: `Hearthstone_2026_11_04_12_11_22/Power.log`. Audyt: `runs/power_options/bg_options_815ff08273/report.json`.

Przyjęto 310 kompletnych pakietów; dziewięć niekompletnych/nieobsługiwanych pominięto. Wszystkie pochodzą z GT_BATTLEGROUNDS_DUO, z tą samą logową perspektywą kontrolera 3. Kandydatury: Buy 1092, Sell 1788, Play 977, Refresh 252, Freeze 310. To nie liczby wykonanych ruchów ani pełna maska legalności.

Dotychczasowy BC+GRU bez treningu wybrał historycznie:

| Rodzaj propozycji | Liczba |
|---|---:|
| Buy | 28 |
| Play | 209 |
| Sell | 46 |
| Refresh | 27 |

W 284 stanach pominął najwyższą surową propozycję. Szesnaście wybranych propozycji ma później zgodne zdarzenie PLAY i przejście encji: 2 Buy, 10 Play, 4 Sell. To korelacja z historycznymi działaniami klienta, nie ruchy naszego bota. Nie było awaryjnego zamrażania.

## Wyniki na rzeczywistych klatkach

Pierwsze odtworzenie wszystkich 214 zapisanych klatek z marginesem ±0,5 s przypisało 125 klatek do przedziałów historycznych pakietów. Potwierdzono 97 klatek walki; nie wybrano aktywnego ruchu. Po zdjęciu ogólnej blokady Duetów pozostały konkretne problemy: niejednoznaczny przedział czasu/niezgodne karty, fałszywe lub prawdziwe zgłoszenia interakcji przejściowej i brak dwóch aktualnych kotwic ID. Raport: `runs/recorded_log_bridge/recorded_bridge_b44dccd297/report.json`.

Po poprawce detektora ponownie przeliczono 15 klatek z pięciu krótkich odcinków: liczba zgłoszeń kart poza slotami spadła z 23 do 9, uzyskano 18 potwierdzonych pozycji sklepu liczonych po klatkach. To nie ręcznie zmierzona dokładność wszystkich slotów. Raport: `runs/shared_reanalysis/shared_reanalysis_bf4e2ab9e1/summary.json`.

Na dwóch dłuższych odcinkach (10 klatek) potwierdzono m.in. sześć rodzin kart sklepu na klatce 151. Wszystkie sześć ID i pozycji zgadza się z logiem. Przy marginesie ±0,5 s odtworzenie nadal blokuje aktywne ruchy — ta klatka jest zbyt blisko zmiany stanu logowego. Raport: `runs/recorded_log_bridge/recorded_bridge_da2d54db37/report.json`.

Osobny **test wrażliwości z marginesem 0 s**, bez zmiany domyślnego marginesu lub zasad live, dał diagnostyczne Buy(1), indeks 9, BG36_620, encja 30060, czwarte miejsce rankingu, na klatce 151 o 12:42:40. Źródło około (750,399), punkt obszaru ręki (860,1005), w pikselach obrazu. Dokładne ID pochodzi z logu; wariant nie jest potwierdzony wizualnie. Raport: `runs/recorded_log_bridge/recorded_bridge_291e3a5b9f/report.json`.

**To nie jest w pełni zweryfikowana akcja do wykonania.** Zmniejszenie marginesu pokazuje ograniczenie czasowe danych, nie usuwa go. Nie wykorzystano takiej propozycji do sterowania i nie uznano niepewnej synchronizacji za potwierdzoną. Nie ma podstaw do deklaracji autonomicznej partii.

## Wykonawca i testy

Istniejący BC+GRU i dotychczasowy wykonawca na jawnej dwuturowej atrapie: 12 obserwacji, 9 wywołań modelu, 7 poleceń i 7 potwierdzonych skutków. Sekwencja: wybór, Buy, Play, oczekiwanie/walka, Buy, Play, oczekiwanie/walka. Raport: `runs/first_match/model_executor_mock_1533901259/report.json`. Nie jest to symulacja pełnych zasad Duetów ani rozpoznawanie rzeczywistego ekranu. Żadnego transportu do oficjalnego klienta nie uruchomiono.

Testy pokrywają opt-in Duetów, izolację ręki i planszy współgracza, odrzucenie Pass i innych nieobsługiwanych akcji, reset GRU przy zmianie perspektywy, zgodność aktora/celu/skutku, stare pakiety, północ, przesunięcie UTC i margines zegara, fałszywe detekcje oraz rzeczywiście przeciągane karty. Końcowy wynik: **447 testów i 20 podtestów zaliczonych**, bez błędów, 295,85 s. Dodano 27 testów względem stanu 420 po diagnozie trybu Duetów. Log: `runs/shared_duos_final_tests_20261104.log`. Końcowy zestaw obejmuje również poprawkę wycinka sięgającego do ręki.

Modele i dane zachowano. Nie trenowano, nie pobierano kart, nie uruchamiano Hearthstone ani kliknięć. Sumy modeli nadal: BC+GRU `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`, PPO `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`.

## Co nadal blokuje samodzielną partię

Wspólne opcje Duetów nie są już odrzucane tylko z powodu trybu. Nadal potrzebujemy świeżego powiązania aktualnego ekranu, perspektywy i opcji, pewnych celów Play/Sell i przycisków, obsługi wyboru bohatera oraz dodatkowych ekranów i sprawdzonego transportu z weryfikacją skutku. Ta ścieżka pozostaje diagnostyczna (`input_sent=false`, `executable=false`, niepełna maska). Nie zgaduje kosztów ani nie traktuje samych historycznych opcji jako pozwolenia na wykonanie teraz.

Komenda następnej diagnostyki wspólnych akcji Duetów, z katalogu projektu, przy już uruchomionej grze:

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --shared-duos --continuous --duration 1800 --interval 1 --delay 5 --power-log ((Get-ChildItem -LiteralPath 'C:\Program Files (x86)\Hearthstone\Logs' -Filter Power.log -File -Recurse | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName)
```

Bez kliknięć. Zatrzymanie: Ctrl+C lub plik STOP w katalogu nowej sesji. Polecenie nie uruchamia Hearthstone ani nie modyfikuje konfiguracji logowania.
