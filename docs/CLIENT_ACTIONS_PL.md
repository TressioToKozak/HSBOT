# Osobne kontrakty interakcji prawdziwego klienta

2026-11-01. Nie trenowano, nie zmieniono checkpointów i danych, nie pobierano
bazy i nie wysyłano wejścia do oficjalnego Hearthstone.

## Wynik na obrazach

Potwierdzono **dwa typy aktywnych ruchów zakupowych: Refresh i Freeze**.
Osobno działa rozpoznanie dwóch dostępnych opcji bohatera i propozycja
SelectHeroOption. Razem są to trzy typy interakcji UI. Wait/ObserveCombat
nie są liczone jako aktywne ruchy.

| Interakcja | Rzeczywiste klatki | Blokada/zakres |
|---|---|---|
| Wybór portretu | Potwierdzone opcje fizyczne 1 i 2; 0 i 3 zablokowane | Propozycja wyboru portretu, nie dowód wciśnięcia Akceptuj |
| Potwierdzenie wybranego bohatera | Portret z opcji 2 pojawia się w późniejszym HUD | Potwierdzona obserwowana tożsamość wizualna, nie dokładny ID ani wykonanie sugestii |
| Refresh | Potwierdzone, gold 3/3, koszt 1, aktywny obrys | Diagnostyczna propozycja i współrzędne; bez wykonania |
| Freeze | Potwierdzone przy aktywnym przycisku i cenie 0 | Nie jest domyślnym ruchem awaryjnym; nie dowodzi zmiany zamrożenia |
| Upgrade | Koszt 5 odczytany na klatce z gold 3 | Zablokowane: brak wystarczającego złota i dowodu aktywnego przycisku |
| Buy | Brak pełnego potwierdzenia | Brak bezpośredniego dowodu dostępności zakupu/ceny; nie przyjęto domyślnej ceny 3 |
| Play | Brak pełnego potwierdzenia | Skrzynia niegrywalna; później pełna plansza; inne wymagania i blokady nieznane |
| Sell | Brak pełnego potwierdzenia | Sam błękitny obrys dowodzi interaktywności, nie całej legalności sprzedaży |
| Koniec zakupów | WaitUntilCombat | Bez wejścia; licznik nie jest przyciskiem EndTurn |

### Bohater

`diagnostic_hero_selection_20261101.png` oraz zapis `selection.png` zawierają
cztery portrety. Pozytywna barwna tabliczka dostępnej opcji i obszar
blokady są oceniane oddzielnie, w dwóch obserwacjach. Odczyty OCR nazw
pozostają niepewne (zwłaszcza tekst Yogg-Sarona); nie podstawiamy ID na
podstawie podobnego napisu. Nie płacimy za odblokowanie ani wymianę opcji.

Mapowanie do intencji Choose: 30 = pierwsza dostępna opcja (fizyczny slot 1),
31 = druga dostępna opcja (fizyczny slot 2). Nie mylimy tego z bezpośrednim
mapowaniem czterech pozycji ekranu na natywne opcje. Nie deklarujemy
zgodności oferty bohaterów ani ich zdolności z wersją TavernGym.

Istniejący BC+GRU wybrał `Choose(1)`: środek fizycznej opcji 2 to
**(1150, 500)** w kliencie 1920×1080. To propozycja zaznaczenia portretu,
a nie pełne zatwierdzenie wyboru w jednym kliknięciu.

Następnie SIFT + homografia wiążą portrety dostępnych opcji z portretem
gracza podczas zakupów. Zaobserwowano 158 oraz 164 zgodne punkty dla
opcji 2 w dwóch różnych rzeczywistych klatkach; drugi kandydat miał 6.
Potwierdza to obserwowany wybór portretu Yogg-Sarona. Nie potwierdza, że
została wykonana propozycja AI, ani że znamy dokładny wariant/ID bohatera.
`verify_hero_accept` dodatkowo obsługuje potwierdzenie dokładnego ID,
gdy zaznaczona opcja i bieżący bohater są faktycznie znani — testy atrap.

Aktywnego przycisku Akceptuj po zaznaczeniu nie ma w dostępnych danych.
Nie wygenerowano dla niego fałszywego potwierdzenia ani polecenia wejścia.

### Pierwsza aktywna propozycja zakupowa

Na `vision_data/hearthstone_screen.png` widoczne jest 3/3 złota,
odświeżanie za 1 i zielony aktywny obrys przycisku. Odczyt białych cyfr
zastąpił zawodny OCR całego ozdobnego tła. Faza zakupów wymaga
niezależnych dowodów: napisu sek w liczniku, aktywnego obrysu i odznak sklepu.

Po ustabilizowaniu odczytów BC+GRU wybrał **Refresh (akcja 1), ranking 64**.
Wyższe niepotwierdzone akcje zostały odrzucone. Docelowy środek przycisku:
**(1122.5, 196.5)**. Nie kliknięto go i nie deklarujemy skutku odświeżenia.

Ważne ograniczenie: dodatnie złoto jest dostępne jako jeden unikalny
zapisany screenshot. Odtworzono go dwukrotnie do testu stabilizatora.
To regresja na rzeczywistym obrazie, nie niezależny dwuklatkowy benchmark
live. Dla hero/HUD użyto również różnych rzeczywistych klatek.

## Kod i rozdzielenie dowodów

`hs_observer/client_actions.py` zawiera detektor i osobne kontrakty Buy,
Play, Sell, Refresh, Upgrade, Freeze oraz wyboru bohatera. Każdy ma listę
blokad, cenę jeśli znana, obiekt docelowy, źródło i powiązanie z klatką.
Kontrakty są ponownie oceniane; zniknięcie odczytu nie utrzymuje pewności
wcześniejszego kosztu/przycisku. Niewspierane proporcje okna blokują je.

Nie zmieniono ukrytych needs_action/pending/action_cap_reached/skipping
na wartości domyślne. Zgodność globalnej wersji klienta pozostaje nieznana.
Osobny `confirmed_client_ui_contract` opisuje obserwowaną interakcję
przycisku/portretu. Nie staje się pełną natywną maską ani dowodem
zgodności efektów kart. Pełna bramka natywnego wykonawcy pozostaje
oddzielona; wszystkie te propozycje mają executable=false.

`partial_agent/proposals.py` używa potwierdzonych kontraktów do rankingu
istniejącej sieci. `diagnostic_execution.py` mapuje wybór bohatera,
przyciski, kupno oraz potwierdzone na atrapach sprzedaż i pozycję zagrania.
Sprawdza granice stref. `verify_effect` wymaga konkretnych zmian stanu,
np. zapłaty i zmiany sklepu dla Refresh; sama animacja nie potwierdza ruchu.
Nie jest podłączony do transportu myszy. Przeciąganie zakupu/sprzedaży/Play
sprawdzono na atrapach; nie utożsamiamy tego z legalnością na screenshotach.

## Testy i artefakty

- `runs/first_match/20261101_224732_73254bf2/`: rzeczywisty screenshot z dodatnim złotem, Refresh i jego cel; ranking.html, panele i raporty.
- `runs/first_match/20261101_225242_d3984f54/`: rzeczywiste obrazy wyboru bohatera → zakupy → potwierdzenie portretu → walka.
- `tests/test_client_actions.py`: kontrakty wszystkich podstawowych działań, niepełne dane, brak złota, blokady, cele, pełna plansza, geometria oraz skutki.
- Test pełnego przepływu atrap: bohater → Buy → Play → Sell → Refresh → Upgrade → Freeze → Wait → combat → następna tura → game_over.
- Istniejący test pełnej partii TavernGym nadal korzysta wyłącznie z lokalnego silnika. Nie uznajemy natywnej maski za dowód dla klienta.

Pełna regresja: **255 testów i 20 podtestów przeszło**.
Log: `runs/client_actions_final_20261101.log`. Wcześniejszy pełny przebieg
254 testów również przeszedł; nowy test sprawdza całą sekwencję kontraktów.
Końcowe kontrole detektora i diagnostyki są zapisane osobno w
`runs/client_actions_focused_final_20261101.log`.

Nie ma nagranej klatki końca prawdziwego meczu w tych sekwencjach.
Pełne przejście do game_over jest sprawdzane w atrapach i TavernGym,
nie przedstawiane jako pełna partia wykonana w oficjalnym kliencie.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --images vision_data/hearthstone_screen.png vision_data/hearthstone_screen.png
```

Panel pokazuje kontrakty poszczególnych ruchów, ich braki, opcje bohaterów,
potwierdzenie portretu, ranking i cel diagnostycznego wyboru. `ranking.html`
pokazuje wszystkie 245 pozycji; raport JSON ma pełną proweniencję.

## Co konkretnie nadal blokuje prawdziwą partię

1. Bezpośrednie dowody ceny/dostępności Buy i Play oraz dopuszczalności
   Sell. Potrzebne są rzeczywiste klatki stosownego podświetlenia/tooltipu
   oraz przed/po, nie ustawienie brakujących flag na true.
2. Zaznaczenie → aktywny Akceptuj → przejście do gry wymaga materiału
   z etapów pośrednich. Teraz potwierdzamy dostępność i późniejszy portret.
3. Dokładne ID/wersje, wymagania celów, modyfikatory i zdolności bohatera
   pozostają nieznane tam, gdzie nie da się ich odczytać.
4. Brak rzeczywistej sekwencji z ostatniej tury i ekranu zakończenia meczu.
5. Wejście do oficjalnego klienta jest wyłączone zgodnie z zadaniem.

To usuwa blokadę polegającą na wybieraniu wyłącznie Wait: istniejąca sieć
potrafi teraz wskazać potwierdzone Refresh i dostępną opcję bohatera.
Nie oznacza jeszcze samodzielnego ukończenia prawdziwej partii.
