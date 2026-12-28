# Podglądy kart i analiza sekwencji filmu

Prace offline na `C:/Users/Kacper/Videos/dobota.mp4`. Nie uruchamiano Hearthstone, treningu, pobierania bazy ani wejścia klienta. Oryginał, checkpointy i wcześniejsze raporty zachowano.

## Implementacja

1. `hs_observer/card_preview.py` wykrywa powiększone odznaki poziomu, buduje hipotezy wycinków i sprawdza ilustracje istniejącym matcherem SIFT. Odrzuca kontrolki, nadmiernie ucięte wycinki i dopasowania zajmujące mniej niż 12% badanego obszaru ilustracji. Ten ostatni warunek naprawił faktyczny błąd z filmu: poświata zaklęcia otaczała małego Cyclone'a i dawała fałszywy podgląd.
2. Podgląd ma osobny typ dowodu. Rodzina jest niepewna, pochodzenie/strefa, indeks ręki i dokładny wariant pozostają nieznane. Zielona poświata nie oznacza legalności.
3. `DynamicSlots.update(..., occlusions=...)` cofa kompletność zasłoniętych stref i przerywa serię stabilizacji. Podgląd nie jest dodatkowym slotem, a zniknięcie spod niego nie stanowi dowodu pustej ręki.
4. `first_hs_match.py` analizuje podglądy przed geometrią, zapisuje `card_previews` w raporcie i przekazuje zasłonięcia detektorowi slotów. Panel tekstowy wyświetla nazwę, współrzędne i jawny brak przypisania do slotu.
5. `audit_shop_hand_board.py --video-manifest ...` czyta ścieżki i względne czasy z ekstrakcji filmu. Porównania nie mieszają różnych źródeł, odwróconego czasu ani NaN. Nie nadajemy filmowi zmyślonych dat UTC. Zasłonięte strefy nie są kompletne również w audycie. Transfer nadal wymaga pełnego dowodu rozpoznania obu stref.

## Rzeczywista sekwencja 88–97 s

Końcowy raport: `runs/dobota_video_20261103/dense_review_final/report.json`, 34 klatki, odstęp 8 klatek / 0,2667 s.

- Faza zakupów rozpoznana na 33/34 klatkach; jedna pozostała nieznana. To pokrycie wynikami, nie miara trafności na oznaczonym zbiorze.
- Podgląd Tavern Coin: 88,800 i 89,067 s.
- Podgląd Risen Rider: 92,000, 93,067 i 93,333 s.
- Risen Rider jest niezależnie dopasowywany w sklepie przed zakupem, a na planszy m.in. od 94,133 s. Podgląd pośredni zawiera tę samą rodzinę, ale sam nie dowodzi, że jest to slot ręki 0.
- Nie utworzono potwierdzonych transferów zakupu/zagrania: pełna identyfikacja wszystkich stref pozostaje nieosiągnięta. Żadne Buy/Play nie zostało odblokowane.
- Oferty Cyclone przełączają wyniki między Crackling Cyclone i Timewarped Cyclone. Rozpoznanie ilustracji nie wystarcza do ustalenia specjalnego wariantu i reguł. Nie ustalono wiarygodnej częstości błędów nazw bez niezależnych etykiet.

## Dodatkowe klatki: późniejsza tura

Po zakończeniu zmian wyodrębniono osiem klatek 185–199 s co 2 s (`later_turn/`). Kod nie był dostrajany do tych klatek. Raport: `later_review/report.json`.

- Podglądy: 191 s Tusked Camper i Harmless Bonehead (widoczne opcje wyboru), 193 s Harmless Bonehead, 199 s Eternal Knight.
- 191 s: ekran wyboru pozostaje fazą nieznaną. Nie jest sklasyfikowany jako zwykły sklep. Dwie rozpoznane duże karty nie oznaczają potwierdzonej kompletności trzech opcji ani ich mapowania na Choose.
- Pozostałe siedem klatek: zakupy. Nie mierzymy tu dokładności detekcji slotów ani poprawności decyzji agenta.

## Integracja i testy

Końcowy obserwator z istniejącym BC+GRU uruchomiono na 88, 92, 93 i 96 s; log `runs/dobota_pipeline_final.log`, raporty w `pipeline_final/`. Podgląd Risen Rider pojawia się oddzielnie od ręki. Na 93 s powód niekompletności ręki jawnie wskazuje zasłonięcie. Wyjście klienta pozostaje wyłączone, a aktywne ruchy bez pełnego dowodu nadal są blokowane.

30 testów ukierunkowanych zaliczonych (`runs/dobota_preview_regression.log`). Obejmują rzeczywiste podglądy i negatywne klatki, błąd poświaty, reset stabilizacji przy zasłonięciu, oddzielenie nagrań oraz dotychczasową geometrię i transfery. Pełna regresja końcowego kodu: **308 testów i 20 podtestów zaliczonych**, bez błędów, 145,23 s (`runs/dobota_full_tests_final.log`).

Sumy SHA256 modeli po pracy:

- PPO: `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`.
- BC+GRU: `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`.

## Pozostałe blokady

Nadal trzeba wiarygodnie połączyć podgląd z fizycznym slotem ręki i śledzić ruch karty podczas przeciągania, rozróżnić specjalne warianty o podobnej ilustracji oraz potwierdzić aktualne ceny, blokady i cele akcji. Na późniejszej turze potrzebna jest poprawa rozpoznania nagłówka wyboru. Rozpoznanie tych podglądów nie jest dowodem gotowości do autonomicznej partii. Do dalszych prac nadal wystarcza przesłany film.

Powtórzenie audytu do nowego katalogu (PowerShell, z katalogu projektu):

```powershell
.\.venv\Scripts\python.exe audit_shop_hand_board.py --video-manifest runs/dobota_video_20261103/purchase_play_dense/manifest.json --output runs/dobota_video_20261103/dense_review_next
```
