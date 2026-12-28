# Pierwsza analiza dobota.mp4

Źródło: `C:/Users/Kacper/Videos/dobota.mp4`, 300 868 683 bajty. Odczyt OpenCV: 8165 klatek, 30 FPS, 1916×1074, 272,17 s. Oryginał pozostawiono bez zmian. Nie uruchamiano gry, wejścia klienta, pobierania kart ani treningu.

## Przygotowany materiał

`runs/dobota_video_20261103/`:

- `overview/`: 14 klatek co 20 s i arkusz podglądowy całego filmu.
- `first_turn/`: 21 klatek, 85–105 s, odstęp 1 s.
- `purchase_play_dense/`: 34 klatki, 88–97 s, odstęp 8 klatek filmu (0,2667 s; żądane 0,25 s zaokrąglono do całych klatek).
- Każda ekstrakcja ma manifest z numerem klatki i względnym czasem filmu. Nie nadajemy im zmyślonego czasu obserwacji na żywo.

Dodano `extract_match_video.py`: odczyt bez modyfikacji źródła, zakres czasu, odstęp próbkowania, nowe katalogi bez nadpisywania, manifest i arkusz podglądowy. Kod raportuje również rzeczywisty odstęp po zaokrągleniu do klatek.

## Rzeczywiste wyniki

Podgląd pokazuje menu, wyszukiwanie meczu, początek partii, zakupy i walki. To fragment początkowych tur, nie pełny mecz. Około 89 s widoczna jest powiększona karta zaklęcia; około 92–96 s następuje przejście stronnika sklep → ręka → plansza. Tekst powiększonej karty brzmi „Wskrzeszony jeździec”. Lokalne dopasowanie ilustracji niezależnie od tego tekstu znajduje rodzinę **Risen Rider, BG25_001**, w sklepie przy 88 s i na planszy przy 96 s.

Nie uzyskano automatycznej identyfikacji tej rodziny w ręce przy 93 s. Powiększona karta pod kursorem i animacje zmieniają geometrię. Automatyczny audyt nie ogłosił potwierdzonego transferu: brak kompletnej identyfikacji wszystkich stref i oryginalnych czasów UTC jest jawny. Względnego czasu filmu nie zastąpiono aktualną datą.

Na klatce 91 s matcher zwrócił rodzinę Timewarped Cyclone dla dwóch ofert. To wyniki pojedynczej klatki, nie potwierdzona dokładna wersja karty ani dowód zgodności reguł z TavernGym. Specjalne oferty/warianty nie mogą przejąć zwykłych zasad kupowania bez weryfikacji.

Pełne `first_hs_match.py --mode diagnostic --card-zones hand shop` uruchomiono offline na 88, 93 i 96 s. Wyniki w `pipeline/20261103_010706_970ce0be/`:

| Czas | Faza | Złoto | Karczma | Potwierdzona liczba sklepu |
|---|---|---|---|---|
| 88 s | zakupy | 3/3, potwierdzone | 1, niepewne | nieznana |
| 93 s | zakupy | 0/3, niepewne | 1 | nieznana |
| 96 s | zakupy | 0/3, potwierdzone | 1, potwierdzone | 1 |

HP odczytano jako 30. Pancerz pozostał nieznany mimo widocznej cyfry 8: tylko jeden wariant OCR ją rozpoznał. Liczba planszy i ręki pozostała niepotwierdzona w tej krótkiej próbie. Nie odblokowano zakupu ani zagrania i nie wysłano wejścia. Nie deklarujemy gotowości autonomicznej partii na podstawie filmu.

## Testy i ograniczenia

7 testów zaliczonych (`runs/dobota_video_tests_final.log`): ekstrakcja na syntetycznym filmie, zachowanie źródła, odmowa nadpisania, odrzucenie niepoprawnych wejść oraz dotychczasowe testy transferów i rzeczywistej geometrii ręki. Nie uruchamiano ponownie pełnego zestawu 295 wcześniejszych testów, ponieważ ta zmiana dodaje samodzielny importer i jego testy, bez zmiany modelu lub produkcyjnego obserwatora.

Materiał wystarcza do dalszego debugowania powiększonych kart i animacji; nowego nagrania obecnie nie potrzeba. Nadal trzeba oddzielić geometrię karty powiększonej od spoczynkowego slotu ręki, połączyć względny czas filmu z importerem sekwencji oraz sprawdzić specjalne warianty ofert. Widoczny wynik zakupu nie stanowi automatycznie dowodu wszystkich warunków legalności przed ruchem.
