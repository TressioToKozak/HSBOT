# Wybór z pełnego rankingu BC + GRU

2026-11-01. Istniejący checkpoint, bez treningu, nowych modeli, pobierania
kart i wejścia do klienta. SHA256 obu checkpointów pozostały niezmienione.

## Zasada wyboru

`partial_agent/proposals.py::rank_actions` sortuje wszystkie 245 logitów
stabilnie i ocenia każdą akcję względem tego samego rozpoznanego stanu.
Używa niezależnej trójstanowej maski `visible_actions` i negatywnych
dowodów `check_play`. Logit nie jest pewnością rozpoznania.

1. Nielegalne i niepotwierdzone akcje nie są kandydatami wykonania.
2. Najwyższy potwierdzony aktywny ruch wygrywa, nawet jeśli jest dopiero
   na pozycji 245. Brak zgodności wersji/semantyki blokuje aktywny ruch;
   sprzeczności trackera blokują również wybór zachowania UI.
3. Dopiero przy braku aktywnych kandydatów ranking modelu wybiera z
   potwierdzonych zachowań UI. W zakupach można czekać na walkę;
   w walce można kontynuować obserwację. Freeze wymaga własnego
   potwierdzenia aktywnego przycisku i ceny zero. Nie ma domyślnego Freeze.
4. Brak potwierdzonej fazy lub opcji daje blocked dla tej klatki,
   lecz odtwarzanie i ciągła diagnostyka analizują kolejne klatki.
5. `game_over` kończy ocenianą sekwencję statusem complete.

Natywne EndTurn i bezczynne WaitUntilCombat to różne zachowania.
Akcja 0 sieci nadaje ocenę obu, ale nie wymyślamy przycisku końca tury.
Freeze jest osobnym potwierdzanym zachowaniem przycisku, nie uniwersalnym
ruchem ratunkowym. Zmiana reguł wyboru nie dodaje dowodów legalności.

Zwykłe `PartialRecommender.recommend` stosuje ten sam wybór w trybie
widocznych warunków, zachowując wymagania bramki wykonania. Diagnoza
może pokazać potwierdzone zachowanie bez wejścia, gdy bramka natywnego
ruchu pozostaje zablokowana. Propozycje diagnostyczne mają executable=false.
Natywna maska symulatora nie jest dowodem legalności na ekranie klienta.

## Panel i uruchomienie

Panel PNG pokazuje początek rankingu, powody odrzuceń i końcowy wybór
(także jeśli wypada poza pierwszą dziesiątką). `ranking.html` zawiera
wszystkie 245 pozycji, braki, oceny i wyróżniony wybór. Działa z lokalnego
pliku, bez serwera i fetch. `panel.html` ma odsyłacz do pełnej tabeli.
JSON zawiera pełne wyniki. Oznaczenie EndTurn w tabeli dotyczy natywnej
akcji, a WaitUntilCombat w wyborze dotyczy oddzielnego zachowania UI.

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1
.\.venv\Scripts\python.exe replay_ranked_actions.py --demo
.\.venv\Scripts\python.exe replay_ranked_actions.py --native-match --seed 1701
.\.venv\Scripts\python.exe -m pytest -q
```

Pierwsza komenda tylko obserwuje otwarte okno. Druga odtwarza jawne
atrapy, a trzecia rozgrywa wyłącznie lokalny symulator. Żadna nie klika
w oficjalnym Hearthstone. `--reports plik1_report.json plik2_report.json ...`
odtwarza rozpoznane obserwacje w podanej kolejności, bez ponownego OCR.
Nie odtwarza skutków hipotetycznego ruchu na nagranej przyszłości.

## Faktyczne wyniki

### Pełna sekwencja atrap, istniejąca sieć

Dziewięć klatek: nieznane opcje bohatera, dwie fazy zakupów, dwie walki,
chwilowa utrata widoczności i koniec meczu. Dwa aktywne wybory,
cztery zachowania UI, dwie zablokowane klatki i końcowe complete.
Replay kontynuuje po blokadach. To test przepływu, nie nagranie pełnego
prawdziwego meczu i nie dowód wyboru bohatera przez AI.
Dowód: runs/ranked_replay_fb3e6aef/report.json.

Test deterministyczny wymusza najwyższe Play(0,6) na niegrywalnej
Skrzyni, potem niepotwierdzony/pusty Buy, wysokie Freeze/Wait i niżej
legalne Sell. Wygrywa Sell, a nie pierwszy logit ani automatyczny Freeze.
Inny test wymusza jedyny legalny ruch na pozycji 245. Mock transport
rejestruje jedną sprzedaż i potwierdza zmianę planszy oraz złota.

### Trzy pełne partie TavernGym

| Seed | Decyzje | Odrzucona pierwsza propozycja | Nielegalne wykonania | Tura końcowa | Miejsce |
|---|---:|---:|---:|---:|---:|
| 1701 | 125 | 50 | 0 | 13 | 6 |
| 1702 | 118 | 37 | 0 | 11 | 8 |
| 1703 | 38 | 19 | 0 | 9 | 8 |

Wszystkie zakończone. Suma: 281 decyzji, 106 odrzuceń pierwszej propozycji.
Model dostawał częściowe projekcje screen_like i historię GRU.
Weryfikator używał natywnej maski TYLKO tego lokalnego środowiska.
To test działania rankingu przez cały mecz; nie certyfikuje legalności
wyprowadzonej z obrazu, mapowania bohaterów ani możliwości klienta.
Dowody: runs/ranked_replay_20a842fd/report.json,
runs/ranked_replay_6bcb8695/report.json, runs/ranked_replay_79d48194/report.json.

### Prawdziwe zapisane obrazy — pełna ścieżka obserwatora

Sesja runs/first_match/20261101_223255_46eef104 zawiera siedem klatek,
każda przeszła OCR, dynamiczne sloty, pamięć, BC+GRU i ranking 245 akcji.
Pierwszych pięć: shopping / WaitUntilCombat. Ostatnie dwie:
combat / ObserveCombat. Na trzeciej klatce surowe Play(0,6) jest
nielegalne, ale selektor kontynuuje i wybiera potwierdzone czekanie.
Nie wysłano wejścia. Nie było potwierdzonych aktywnych ruchów.
Nie ma w tej sekwencji końca prawdziwego meczu: nie deklarujemy jego
ukończenia przez program. Skok do późniejszego sklepu jest testem
odporności odtwarzania, nie historią potwierdzonych własnych akcji.

Oddzielny replay siedmiu wcześniejszych raportów:
runs/ranked_replay_d488ecff/report.json — siedem wyborów UI, brak
aktywnych wyborów i brak końcowej klatki game_over.

### Środowisko testowe

Zainstalowano pytest 9.2 w istniejącym .venv, a zależność testowa
jest zapisana w pyproject.toml. Usunięto przesłanianie zainstalowanego
TavernGym przez python/ bez _core.pyd. Testy smoke weryfikują źródła
tego checkoutu jawnie, zamiast błędnego REPO_ROOT pakietu z site-packages.
Odczyty plików UTF-8 w testach nie używają już Windows cp1250.
Nie zmieniono oczekiwań reguł ani zawartości danych testowych.

Pełny wynik: **223 testy i 20 podtestów przeszło**, bez pominięcia
test_batch, test_debug i test_rules. Log: runs/ranked_pytest_verified_20261101.log.

## Co nadal blokuje pierwszą pełną prawdziwą partię

Ranking nie zatrzymuje się na pierwszej złej propozycji. Na prawdziwych
klatkach brakuje jednak potwierdzenia wersji i reguł dostępności aktywnych
akcji (needs_action, pending i inne wymagane warunki). Wybór bohatera
nie ma jeszcze potwierdzonych opcji/mapowania. Kupowanie wymaga własnej
walidacji ceny, miejsca w ręce i blokad; zagrywanie nadal wymaga zasad
konkretnej karty i celów. Samo wykrycie pozycji nie rozstrzyga tych faktów.

Kolejny konkretny krok to niezależne kontrakty poszczególnych działań
klienta: potwierdzenie bieżącego stanu przycisku/slotu, ceny i warunków,
osobno dla Buy, Sell, Play oraz wyboru bohatera, zamiast uzupełniania
ukrytych flag wartościami domyślnymi. Następnie testy widocznych skutków
na sekwencjach przed/po. Obecna zmiana nie osłabia tych blokad.
