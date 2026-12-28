# Rozpoznawanie zasłoniętych kart z kolejnych klatek

Prace dotyczą prawdziwych klatek `dobota.mp4`, bez uruchamiania Hearthstone, treningu, pobierania kart i wejścia klienta. Użyto istniejącego BC+GRU. Nie tworzono nowych wag ani architektury sieci.

## Zmiany

- `LiveArtworkMemory` zachowuje ograniczony zestaw lokalnych wzorców obrazu, pochodzących z rozpoznań katalogowych potwierdzonych w kolejnych klatkach. Wzorce są tylko w RAM; nie zastępują checkpointu ani bazy kart.
- Przy nieudanym dopasowaniu do katalogu aktualny fragment ilustracji porównywany jest do tych wzorców. Wymagane są co najmniej 16 inlierów, stosunek inlierów do dopasowań co najmniej 0,6, pokrycie co najmniej 0,12, zgodna geometria i przewaga nad inną rodziną co najmniej 6 inlierów. Nazwa ani skrót pliku nie wybierają wyniku.
- Wynik ma zawsze status **niepewny**. Powierzchnie efektów mogą być podobne między kartami; nie jest to samodzielny dowód dokładnego ID, wariantu, ceny lub legalności. Niepewny wynik nigdy nie jest uczony jako kolejny wzorzec, więc nie powstaje łańcuch samopotwierdzających się hipotez.
- Maksymalnie 16 wzorców, maksymalnie dwa na rodzinę w strefie. Wygasają po 8 jednostkach przekazanego zegara; w trybie filmu są to sekundy filmu. Nowe źródło, cofnięty zegar i faza poza zakupami czyszczą pamięć. Nieznany zegar wyłącza tę ścieżkę.
- Nie utrwalamy wariantów `is_timewarped` ani skórek. Podobne ilustracje zwykłego i specjalnego Cyclone'a nie wystarczają do rozpoznania jego reguł. Ta poprawka ogranicza nową pamięć; nie naprawia wszystkich niejednoznaczności wcześniejszego matchera katalogowego.
- `HandCardVerifier` używa tej ścieżki dla sklepu dopiero po nieudanym odczycie katalogowym. Zapamiętana rodzina nie jest kopiowana bez nowego dopasowania pikseli. Kolejny obraz bez dopasowania usuwa wcześniejszą hipotezę.
- `first_hs_match.py` przekazuje źródło, czas i numer klatki. Raport przechowuje aktualny dowód, referencyjną klatkę, wiek wzorca i jego sumę kontrolną. Suma służy audytowi, nie dopasowaniu konkretnego screenshotu.

## Pierwszy wynik na obrazie

Wzorzec Risen Ridera pochodzi z rozpoznanej ilustracji klatki 2656 (88,533 s), a nie z ręcznej etykiety produkcyjnej. Na klatkach 2728, 2736 i 2744 (90,933–91,467 s), gdzie katalog nie dawał dostatecznego dopasowania, nowy test uzyskał odpowiednio **49, 50 i 45 inlierów**, pokrycie około 0,48. Wynik nadal jest hipotezą rodziny.

Artefakt próby: `runs/live_reference_probe.json`. Niezależny negatywny test na 11 wycinkach innych kart (sześć z wcześniejszej partii i pięć z późniejszej tury filmu): **0 dodatkowych kandydatów**. To mała próba negatywna, nie oszacowanie dokładności systemu. Artefakt: `runs/live_artwork_heldout_probe.json`.

## Wejście istniejącego modelu

Hipoteza rodziny trafia do `partial_agent.observation.encode` w dotychczasowym formacie. Test integracyjny sprawdza, że token rodziny jest dostępny, a jego maski mają wartości `[available=1, confirmed=0]`. Dokładne ID i cena pozostają nieznane. Typ karty jest niepewny, więc nie spełnia wymagania potwierdzonego typu dla Buy/Play.

Nie ma zer podstawianych jako rozpoznana cena lub ID. Nie zmieniono filtrów legalności, modelu, architektury, checkpointów ani transportu.

Końcowe odtworzenie 34 klatek ze źródłowym zegarem filmu: `runs/dobota_video_20261103/visual_memory_final/20261103_134004_d3f0d17f/`, log `runs/live_artwork_memory_final_video.log`. Wcześniejsze porównanie przed dodatkową blokadą Timewarped jest zachowane osobno w `visual_memory/` i `runs/live_artwork_memory_summary.json`; nie traktujemy wszystkich jego 23 hipotez jako prawidłowych identyfikacji.

W końcowym porównaniu tych samych klatek odzyskano **8 wcześniej niedostępnych hipotez rodziny Risen Rider**, wszystkie niepewne. W nowej ścieżce nie powielono hipotez Timewarped Cyclone. Ranking pozostał: 28 klatek WaitUntilCombat, 5 Refresh, 1 bez wyboru. Potwierdzone Buy/Play: 0. Nie deklarujemy poprawy jakości decyzji ani autonomicznej gry. Podsumowanie: `runs/live_artwork_final_summary.json`.

## Testy i dalsze ograniczenia

24 testy ukierunkowane przeszły (`runs/live_artwork_final_regression.log`). Obejmują rzeczywiste obrazy, inne karty, pustą klatkę, wygasanie, zmianę źródła i fazy, cofnięty zegar, identyczny obraz dwóch rodzin, odrzucenie specjalnego wariantu, maski modelu i wycofanie starej hipotezy. Pełna końcowa regresja: **365 testów i 20 podtestów zaliczonych**, bez błędów, 156,67 s (`runs/live_artwork_final_full_tests.log`). Sumy SHA256 PPO oraz BC+GRU pozostały bez zmian.

To poprawa danych dostępnych naszemu modelowi na rzeczywistym obrazie. Nie oznacza potwierdzenia Buy/Play ani gotowości do samodzielnego meczu w oficjalnym kliencie. Nadal brakuje wiarygodnych cen i dostępności interakcji oraz przypisania przemieszczanej karty do indeksu ręki. Wykonawca klienta pozostał wyłączony.

Odtworzenie (nowa sesja, bez klienta gry):

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --video-manifest runs/dobota_video_20261103/purchase_play_dense/manifest.json --output-root runs/visual_memory_verification
```
