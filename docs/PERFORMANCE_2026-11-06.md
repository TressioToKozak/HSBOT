# Profilowanie AutoTavern na ośmiu klatkach

Materiał pochodzi z sesji `20261106_104700_9843bd6d`. Porównywarka `benchmark_diagnostics.py` sprawdza zgodność plików PNG przed zestawieniem raportów. Mierzony jest wiek klatki od odczytu obrazu do końca walidacji planu. P95 liczymy przez interpolację liniową. Przy ośmiu klatkach wynik silnie zależy od najwolniejszych prób.

| Przebieg | Mediana | P95 | Klatki < 5 s | Plany zatwierdzone |
|---|---:|---:|---:|---:|
| Pierwszy pomiar przed zmianami | 9,28 s | 10,31 s | 0/8 | 0 |
| Pierwszy pełny pomiar po zmianach | 14,80 s | 18,18 s | 0/8 | 0 |
| Kolejne porównanie, cache wyłączony i pełnoklatkowy OCR fazy przywrócony | 11,07 s | 20,33 s | 0/8 | 0 |
| Kolejne porównanie, optymalizacje włączone | 6,61 s | 7,68 s | 0/8 | 0 |

Ostatnie dwa przebiegi wykonano kolejno w tym samym procesie na identycznych plikach. W pierwszym wyłączono cache, przywrócono dodatkowy OCR i użyto domyślnej konfiguracji OpenMP. Oba przebiegi korzystały ze zmian ograniczających zbędne kopiowanie obrazów oraz pomijających szczegółowe dopasowanie przy braku kandydatów. To porównanie wpływu włączanych optymalizacji, a pierwszy wiersz tabeli pochodzi z kodu sprzed zmian. Obciążenie innych procesów nie było izolowane. Wyniki czasowe różniły się między przebiegami.

| Etap | Mediana przy wyłączonych optymalizacjach | Mediana przy włączonych optymalizacjach |
|---|---:|---:|
| HUD i faza | 4,34 s | 1,13 s |
| Podglądy i karty poza slotami | 3,93 s | 3,77 s |
| Rozpoznawanie kart | 1,71 s | 1,18 s |
| Inferencja BC | 0,94 ms | 0,71 ms |

W osobnym profilu jednej klatki 48 wywołań ekstrakcji SIFT zajęło 7,66 s z 9,16 s wykrywania podglądów i ruchu. Detektor składowych obrazu wyklucza kosztowne dopasowanie przy braku kandydatów. Gdy znajdują się niejednoznaczne składowe, nadal wymagamy dopasowania ilustracji. Cache ponownie wykorzystuje wyniki tylko przy identycznych pikselach wejścia, ustawieniach OCR albo zbiorze kandydatów i poziomie karczmy. Wieloklatkowe potwierdzenie, zasłonięcia, ceny oraz reguły interakcji są oceniane osobno dla klatki.

Niezależne wycinki OCR są przetwarzane równolegle w istniejących pulach. Diagnostyka domyślnie ogranicza OpenMP Tesseract do jednego wątku na proces OCR i respektuje ustawienie środowiskowe. Sekwencja aktualizacji trackera i wyboru ruchu pozostaje uporządkowana. Osobny pomiar z ograniczeniem wątków OpenCV nie wykazał korzyści, więc nie włączono go w diagnostyce.

Ręczne etykiety obejmują fazę, liczebność sklepu, planszy i ręki oraz liczbę podglądów i kart poza slotami. W każdym porównaniu uzyskano 28 poprawnych potwierdzeń, 0 błędnych potwierdzeń i 4 odczyty niepotwierdzone. Zgodnych było 16 liczników podglądów i kart poza slotami. Jedna rzeczywista karta poza slotem została wykryta w pierwszej klatce. Nie zmienił się żaden porównany potwierdzony fakt ani żadna z częściowych masek legalności. Etykiety nie obejmują tożsamości wszystkich kart i wariantów.

Wyniki liczbowe znajdują się w `runs/perf_comparison_20261106.json` oraz `runs/perf_ablation_comparison_20261106.json`. Etykiety są zapisane w `runs/perf_labels_20261106.json`. Szczegóły źródeł legalności opisuje `docs/LEGALITY_EVIDENCE_PL.md`.

## Przebieg dwustopniowy

Pierwszy etap równolegle odczytuje fazę i HUD z tej samej klatki. Następnie wyznacza geometrię stref, porównuje odciski bieżących pikseli oraz zbiera prostokąty kandydatów podglądu i ruchu. Drugi etap sprawdza ilustracje tylko we wskazanych prostokątach i aktualnych slotach. Pusta lista kandydatów kończy odpowiednie sprawdzenie bez SIFT.

Geometria może zostać ponownie użyta tylko przy identycznych pikselach używanych przez dany detektor, z marginesem filtrów obrazu. Cache dopasowań wymaga zgodnego wycinka i parametrów. Bieżące zasłonięcia są stosowane po pobraniu geometrii, przed potwierdzeniem slotów. Tracker, historia rozpoznania i walidacja otrzymują klatki w kolejności. Wspólny obiekt dopasowywania ilustracji jest używany kolejno, a osobny pracownik odczytu fazy działa przez całą sesję.

| Powtórzenie | Mediana | P95 | Klatki < 5 s | Zatwierdzone plany |
|---|---:|---:|---:|---:|
| 1 | 5,82 s | 7,33 s | 0/8 | 0 |
| 2 | 6,08 s | 6,49 s | 0/8 | 0 |
| 3 | 5,94 s | 6,78 s | 0/8 | 0 |
| Razem | 5,93 s | 6,86 s | 0/24 | 0 |

Każde powtórzenie uruchamiało świeży proces na identycznych ośmiu obrazach. Referencja z poprzedniego etapu miała medianę 6,61 s i P95 7,68 s. Pomiary odtworzenia wykonano bez równoległej regresji. Nie są pomiarem przechwytywania live.

Mediany HUD i fazy wyniosły 0,75–0,80 s, geometrii i sprawdzania zmian 129–134 ms, dopasowań podglądu i ruchu 3,34–3,53 s, rozpoznania kart 1,09–1,21 s. W pierwszym przebiegu było 18 trafień głównego cache ilustracji i zero trafień cache geometrii. Zmiany pikseli odświeżały geometrię mimo podobnego układu stołu. Niejednoznaczne prostokąty podglądów nadal kosztują najwięcej.

Każdy przebieg dał 28 poprawnych odczytów oznaczonych ręcznie, 0 błędnych i 4 niepotwierdzone. Wszystkie 16 liczników podglądów i kart poza slotami było zgodnych. Potwierdzone fakty i częściowe maski legalności zgadzały się z referencją na wszystkich klatkach. Etykiety obejmują fazę, liczebność stref i wykrycia podglądów, bez pełnego oznaczenia wariantów kart.

Ograniczenie wydajnościowe pozostaje widoczne w czasie dopasowań i w zerowej liczbie klatek poniżej 5 s. Odrębnie od tego na zapisanych klatkach nadal brakuje danych silnika i dowodów dla części konkretnych interakcji. Żaden plan nie uzyskał pełnego zatwierdzenia. Szczegóły dowodów opisuje `docs/LEGALITY_EVIDENCE_PL.md`.

Powtórzenie benchmarku wymaga nowego katalogu wyjściowego. Poniższe polecenie zapisze trzy przebiegi i ich wspólne podsumowanie.

```powershell
.\.venv\Scripts\python.exe benchmark_repeat.py runs/real_pixels_live/20261106_104700_9843bd6d runs/two_stage_repeat --reference runs/perf_ablation_optimized/20261106_112032_2137a968 --labels runs/perf_labels_20261106.json
```
