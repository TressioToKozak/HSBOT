# Audyt dopasowania ilustracji

Benchmark `benchmark_artwork_audit.py` odczytuje osiem oryginalnych obrazów z sesji `20261106_104700_9843bd6d`. Wczytuje je przed pomiarem i używa zapisanej geometrii stref. Pomiar obejmuje znalezienie prostokątów podglądu i ruchu, rozpoznanie tych kandydatów oraz ilustracji w slotach. Nie obejmuje przechwytywania, OCR HUD, BC ani pełnej walidacji planu.

Każde powtórzenie uruchamia trzy warianty w innej kolejności z osobnymi matcherami i świeżymi cache. Wszystkie korzystają z tej samej metody wyszukiwania kandydatów w katalogu. SIFT 4× odpowiada produkcyjnej weryfikacji. SIFT 2× zmniejsza skalę wycinka oraz próg odległości RANSAC proporcjonalnie do skali. ORB 2× sprawdza w tym samym miejscu deskryptory binarne. Progi inlierów, pokrycia i przewagi nad drugim kandydatem pozostają porównywalne. ORB nie był dostrajany do tych ośmiu obrazów. Zegary rozpoznawania wieloklatkowego są jednakowe dla wszystkich metod w eksperymencie.

Surowe wyniki zapisują każdą próbę według klatki, strefy i kolejności kandydata. Zawierają rozmiar wycinka, czas wyszukiwania i weryfikacji razem, osobny koszt wykonanej weryfikacji szczegółowej, trafienie cache oraz rodziny, dla których uzyskano dowód dopasowania. Trafienia cache pozostają w statystykach czasu. Koszt weryfikacji szczegółowej pomija ponowne wykonanie przy trafieniu w cache. Etykiety oceniają wykrycie podglądu i obiektu poza slotem. Tożsamości rodzin w slotach porównujemy z SIFT 4×, ponieważ nie ma ręcznych etykiet każdej karty.

## Próba szybszego sita przed SIFT

Wykrywanie składowych fioletowej maski wyznaczyło 47 prostokątów powiększonego podglądu i 83 prostokąty możliwego obiektu poza slotem. W próbce jest jeden rzeczywisty obiekt poza slotem i zero powiększonych podglądów. Prostokąty są hipotezami wejściowymi i ich liczba nie jest liczbą fałszywych rozpoznań.

Eksperymentalne sito Canny i Hough szukało dwóch długich, prawie pionowych krawędzi w wycinku. Zachowało 18 z 47 prostokątów, przy medianie dodatkowego kosztu około 129 ms na klatkę. Na trzech osobnych klatkach z potwierdzonymi podglądami zachowało 2 z 3 kandydatów. Odrzucony kandydat to Risen Rider w 92. sekundzie zapisanego filmu. Wynik nie uzasadnia użycia filtra do wykluczania podglądów. Może on służyć do ustalania kolejności weryfikacji. Pominięcie niezbadanego kandydata musi pozostawić stan nieznany.

## Wyniki

Każda para w tabeli podaje medianę oraz P95 czasu części obrazu na klatkę. Wszystkie trzy powtórzenia obejmują te same osiem klatek.

| Metoda | Powtórzenie 1 | Powtórzenie 2 | Powtórzenie 3 | Nadmiarowe / pominięte wykrycia |
|---|---:|---:|---:|---:|
| SIFT 4× | 4,63 / 5,00 s | 13,09 / 17,36 s | 5,28 / 12,62 s | 0 / 0 |
| SIFT 2× | 8,45 / 11,58 s | 8,40 / 10,15 s | 3,45 / 3,87 s | 0 / 0 |
| ORB 2× | 7,39 / 10,13 s | 7,91 / 11,14 s | 8,79 / 11,20 s | 0 / 3 |

SIFT 4× i 2× wykryły tę samą kartę poza slotem BG28_888 we wszystkich trzech próbach. ORB pominął ją w każdej próbie. Wszystkie metody zachowały ten sam zestaw potwierdzonych rodzin w slotach względem SIFT 4× w odpowiadającym powtórzeniu. Jest to zgodność z referencją, nie pomiar prawdy dla wszystkich kart. Próbka główna nie zawiera prawdziwego powiększonego podglądu, więc nie uzasadnia zastąpienia weryfikatora podglądów wariantem 2×.

| Obszar | Próby SIFT 4× | Mediana / P95 na próbę | Szczegółowa weryfikacja 4× / 2× / ORB, suma trzech przebiegów |
|---|---:|---:|---:|
| Powiększone podglądy | 141 | 605 / 1876 ms | 49,63 / 19,48 / 6,04 s |
| Obiekty poza slotami | 249 | 140 / 549 ms | 26,70 / 15,33 / 8,43 s |
| Sklep | 126 | 75 / 311 ms | 6,04 / 3,01 / 1,85 s |
| Plansza | 90 | 138 / 413 ms | 9,95 / 6,09 / 3,28 s |
| Ręka | 21 | 137 / 540 ms | 2,66 / 1,23 / 1,03 s |

Weryfikacja szczegółowa SIFT 2× zużyła mniej czasu w pomiarze sumarycznym. Cały tor nadal korzystał z wyszukiwania kandydatów przez SIFT i czasy były niestabilne między próbami. Benchmark mierzy czas ścienny na współdzielonym komputerze. Nie potwierdza stałego przyspieszenia całej analizy ani spełnienia limitu 5 s. ORB w pierwszym użyciu danej grafiki uwzględnia także przygotowanie deskryptorów referencyjnych i sprawdzenie lokalnego zasobu.

Pozostawiamy SIFT 4× jako punkt odniesienia w produkcji. Wariant 2× ma sens jako następny eksperyment na osobno oznaczonych podglądach, kartach poza slotami, wariantach złotych i kartach pod animacją. Tanie sito może priorytetyzować pracę, lecz w trybie ograniczonego budżetu nierozstrzygnięte prostokąty muszą pozostać nieznane. Przebudowa wydajnościowa powinna zaczynać analizę od dowodów potrzebnych dla konkretnej intencji UI, a kosztowną identyfikację zlecać tylko tam, gdzie jej wynik może rozstrzygnąć kontrakt. Nowsza klatka może unieważnić oczekującą analizę. Wynik starszej klatki nie powinien wtedy trafiać do decyzji dla aktualnego obrazu.

Surowe czasy każdego wycinka znajdują się w `runs/artwork_arch_audit_20261106.json`. Statystyki obszarów i różnice rodzin są w `runs/artwork_arch_audit_20261106_summary.json`. Próba krawędzi jest zapisana w `runs/preview_border_audit_20261106.log`.

## Odtworzenie benchmarku

Polecenie tworzy nowe pliki z wynikami trzech powtórzeń. Katalog wejściowy zawiera oryginalne klatki oraz raporty geometrii.

```powershell
.\.venv\Scripts\python.exe benchmark_artwork_audit.py runs/real_pixels_live/20261106_104700_9843bd6d runs/perf_labels_20261106.json runs/artwork_arch_audit_repeat.json
```
