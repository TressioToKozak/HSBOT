# Karta poza slotami i wybór opcji — wyniki offline

Źródło: dostarczony film `C:/Users/Kacper/Videos/dobota.mp4`. Bez treningu, zmiany checkpointów, pobierania kart, uruchamiania gry i wejścia klienta. Oryginalny film i wcześniejsze dane zachowano.

## Wdrożone zmiany

- Rozpoznawanie małych kart z odznaką poziomu poza normalnym rzędem sklepu, oddzielnie od powiększonego podglądu. Weryfikacja ilustracji używa istniejących lokalnych grafik. SIFT raportuje prostokąt faktycznie dopasowanych punktów, a nie tylko obszar poszukiwania. Nakładające się hipotezy tej samej rodziny są łączone; nie przeliczamy ich na liczbę kart.
- Dopasowanie ilustracji całkowicie wewnątrz spoczynkowego rzędu planszy nie stanowi dowodu ruchu. Naprawia to błędne zgłoszenia nieruchomego Risen Ridera na końcu sekwencji.
- `CardMotionMemory` zachowuje krótką historię rodzin kart, źródłowych klatek, współrzędnych i czasu. Wiązania pomiędzy obszarami mają status niepewny. Nie otrzymują identyfikatora fizycznej instancji, indeksu ręki, wykonanej akcji ani prawa do wykonania. Kilka możliwych źródeł pozostaje listą kandydatów. Nowe źródło, odwrócony czas, zbyt długa przerwa i faza poza zakupami zrywają ciągłość.
- Pamięć została podłączona do audytu filmu, `first_hs_match.py` i panelu. Audyt używa względnego czasu filmu; diagnostyka zwykłych obrazów jawnie opisuje swój zegar jako czas analizy, nie moment nagrania.
- Podczas obserwacji nieprzypisanej karty poza slotami liczba kart w ręce jest niepotwierdzona nawet wtedy, gdy jej normalny obszar wygląda na pusty. Kontrakty Buy/Play/Sell/Refresh/Upgrade/Freeze są wstrzymane. Wait pozostaje dostępny. Zniknięcie karty z widoku nie potwierdza wykonania ruchu.
- Faza „Wybierz jedno” może być potwierdzona przez dokładnie odczytane słowo „jedno” i trzy niezależne ramki opcji, gdy animacja monet zasłania pierwszy wyraz nagłówka. Nie używamy samego przybliżonego OCR.
- Stabilizacja trzech opcji porównuje pokrycie ramek (IoU co najmniej 0,85) i przesunięcie środków do 20 px. Poprzedni limit zmiany szerokości 12 px odrzucał te same opcje z animowaną poświatą. To dowód geometrii dostępnych opcji, nie ich tożsamości.
- Poprawiono komunikat diagnostyki: wybór zwykłej karty nie jest już opisywany jako wybór bohatera.

## Co odzyskano z prawdziwego filmu

Sekwencja 88–97 s, 34 różne klatki: rodzina Risen Rider jest rozpoznawana w sklepie, jako podgląd, na karcie przeciąganej nad bohaterem i później na planszy. Przykłady karty poza slotami: 92,800, 93,067, 93,867 i 94,133 s. Rodzina Tavern Coin jest wykrywana poza slotami na początku sekwencji i w późniejszym powiększeniu.

**Nie potwierdzono indeksu ręki 0.** Na części klatek karta jest przeciągana bezpośrednio nad bohaterem, poza normalnym obszarem ręki. Podobna ilustracja w kolejnych obszarach nie dowodzi samodzielnie, że to ta sama fizyczna kopia. Potrzebne są dalsze dowody ciągłości, a nie domyślne przypisanie slotu.

Raport końcowego audytu: `runs/dobota_video_20261103/motion_guard_review/report.json`. Karta poza slotami jest rozpoznana na 8 z 34 klatek; na 14 klatkach powstają niepewne powiązania rodziny z wcześniejszymi obszarami. To liczby zwróconych wyników, nie miary dokładności detekcji. Obserwowane wiązania rodziny nie są zapisane jako potwierdzone zakupy, zagrania ani wyniki wykonania. Braki kompletności pozostałych kart i reguł wciąż blokują Buy/Play.

## Konkretna rekomendacja istniejącego modelu

Wyodrębniono trzy kolejne klatki wyboru: 190,800; 191,067; 191,333 s (`choice_motion/`). Pełny obserwator, tracker, ranking BC+GRU i kontrakty UI uruchomiono bez wejścia klienta.

W sesji `choice_verified_pipeline/20261103_122955_71096311/`:

1. Pierwsza klatka: faza wyboru rozpoznana, geometria czeka na stabilizację.
2. Druga: trzy opcje potwierdzone. Ranking modelu wybiera **Choose(2), indeks akcji 32**, najwyższy logit 4,72135. Cel to trzecia opcja, prostokąt `[1212, 300, 268, 430]`, środek `[1346, 515]` w obrazie referencyjnym 1920×1080. To współrzędne diagnostyczne, nie wysłane wejście.
3. Trzecia: ranking zmienia propozycję na Choose(1), ale `ObservationGuard` pozostaje w `awaiting_observed_change` dla akcji 32. Nie zgłasza drugiego ruchu ani wykonania pierwszego.

To potwierdzony kontrakt wyboru widocznej opcji UI. Dokładne ID karty pozostaje nieznane; nie ogłaszamy zgodności efektu z TavernGym ani dobrej decyzji strategicznej. Wykonanie w obu przypadkach jest wyłączone. Dodatkową sekwencję przeciąganie → podgląd → plansza → wybór uruchomiono w `motion_guard_pipeline/`, log `runs/dobota_motion_guard_pipeline.log`.

## Testy

61 testów ukierunkowanych przeszło w `runs/dobota_motion_regression.log`. Obejmują rzeczywiste przemieszczane karty, brak fałszywego ruchu nieruchomej planszy, wybór z monetami, stabilizację poświaty, odrzucanie przerw i różnych źródeł oraz niewnioskowanie indeksu ręki. Po dodatkowej blokadzie nieprzypisanej karty pełna regresja zakończyła się wynikiem **326 testów i 20 podtestów zaliczonych**, bez błędów, 185,37 s (`runs/dobota_motion_guard_full_tests.log`). Sumy SHA256 obu modeli pozostają takie jak przed pracą.

## Pozostałe blokady

1. Brak potwierdzonego połączenia karty poza slotami ze spoczynkowym indeksem ręki; nie uzupełniamy go domyślną wartością 0.
2. Podobne grafiki zwykłych/specjalnych wariantów nadal nie rozstrzygają aktualnych zasad.
3. Bieżące ceny, blokady i wymagania celu Buy/Play nie są kompletnie potwierdzone.
4. Potwierdzone wybranie widocznej opcji UI nie potwierdza jej efektu ani zakończenia całej partii.

Nadal pracujemy na dostarczonym materiale; nowe nagranie nie jest obecnie potrzebne. Nie deklarujemy autonomicznej gry na podstawie tych testów.
