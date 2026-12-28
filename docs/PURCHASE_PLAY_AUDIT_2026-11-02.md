# Analiza przejścia sklep → ręka → plansza, 2026-11-02

Analiza offline rzeczywistych klatek 88–90 z sesji `20261102_121037_d8c9ef82`. Bez uruchamiania gry, treningu, pobierania kart i wysyłania wejścia. Modele zachowały wcześniejsze sumy SHA256.

## Co widać

| Klatka | Sklep | Plansza | Ręka | Złoto odczytane z HUD |
|---|---|---|---|---|
| 88 | 6 obiektów, w tym Flighty Scout | 5 stronników, jeden Bubble Gunner | Bubble Gunner | 10/10 |
| 89 | 5 obiektów, Flighty Scout zniknął | 6 pozycji; jedna ilustracja zasłonięta animacją | Flighty Scout | 7/10 |
| 90 | Nowy zestaw 6 obiektów | 7 stronników, dwa Bubble Gunnery i Twilight Tidehunter | Flighty Scout | 3/10 |

Dopasowanie lokalnych ilustracji wskazuje dwie różne zmiany: Flighty Scout (`BG32_330`) przeszedł ze sklepu do ręki, a Bubble Gunner (`BG31_149`) z ręki na planszę. Liczba kart w ręce pozostała równa jeden. Sama liczba kart nie wykrywa takiej wymiany. Porównanie 88→90 pozwala ominąć zasłoniętą animacją ilustrację z klatki 89.

To kandydaci zdarzeń, nie potwierdzone wywołania akcji. Pomiędzy klatkami mogło wystąpić kilka ruchów. Spadek złota jest zmianą netto, a nie dowodem ceny pojedynczego zakupu. Nie ustalamy kolejności wszystkich ruchów ani niewidocznych efektów. Nie utożsamiamy rodziny ilustracji z potwierdzonym wariantem normalnym/złotym.

## Zmiany w kodzie

- `audit_shop_hand_board.py`: niezależne wykrywanie geometrii i dopasowanie ilustracji w trzech strefach; porównywanie multizbiorów rodzin kart. Ograniczenie do fazy zakupów i odstępu do 15 sekund. Niepełna lub nierozpoznana strefa nie daje dowodu transferu. Raport zawiera źródłowe klatki, czas, dowody dopasowania oraz jawne niewiadome; żaden kandydat nie jest wykonywalny.
- `DynamicSlots`: przekazuje osobno aktualną hipotezę kompletności geometrii, bez podnoszenia jej automatycznie do statusu potwierdzonego.
- `HandCardVerifier`: pojedyncza odizolowana karta może uzyskać potwierdzenie pozycji i obecności z bieżącej kompletnej geometrii wspartej dopasowaniem ilustracji. Identyfikacja rodziny nadal wymaga dwóch kolejnych dopasowań. Zmiana rodziny zeruje jej stabilizację. Rozwiązanie nie dotyczy niepełnego wachlarza ręki.
- Cztery testy obejmują różne karty kupowaną i zagrywaną przy niezmienionej liczbie kart w ręce, zasłoniętą planszę, przerwy/fazę walki oraz rzeczywistą klatkę z niezależnym potwierdzeniem pozycji.

## Wyniki uruchomień

27 testów ukierunkowanych przeszło. Pełny zestaw: **295 testów i 20 podtestów zaliczonych**, bez błędów (125,50 s). Pełna diagnostyka `first_hs_match.py` na trzech oryginalnych obrazach zakończyła się kodem 0:

- Ręka: liczba 1 potwierdzona na wszystkich trzech klatkach.
- Rodzina: Bubble Gunner niepewny → Flighty Scout niepewny → Flighty Scout potwierdzony. Nie przeniesiono starej tożsamości na nową kartę.
- Ranking wybrał Wait, Refresh, Refresh; ostatnia propozycja została zatrzymana przez `awaiting_observed_change`, zamiast ponownego zgłoszenia ruchu bez potwierdzenia jego efektu.
- Play pozostało zablokowane. Żadne kliknięcie nie zostało wysłane.

Artefakty: `runs/purchase_play_audit_20261102/reviewed/report.json`, `focused_tests.log`, `full_tests.log` oraz `pipeline/20261102_141106_ae863b2e/`.

## Co nadal blokuje Buy i Play

Pozycję i rodzinę karty potrafimy odczytać, ale nie potwierdzamy kompletnej legalności przed ruchem: bieżącej ceny i wyjątków zakupu, blokad zagrania, ewentualnych celów, modyfikatorów i zgodności zachowania z aktualnym klientem. Mapowanie obu rodzin na identyfikatory symulatora istnieje; zgodność zasad pozostaje niezweryfikowana. Wariant złoty/normalny też pozostaje nieznany. Katalogowy koszt nie zastępuje widocznego kosztu zagrania.

Flighty Scout ma w lokalnym katalogu efekt przy rozpoczęciu walki działający z ręki. Sam fakt trzymania go w ręce nie świadczy więc o błędzie ani o konieczności natychmiastowego zagrania. Nie używamy tego tekstu do potwierdzania aktualnych reguł klienta.

Najbliższy potrzebny dowód to gęsta sekwencja z widoczną kartą/przyciskiem przed ruchem i zmianą stanu po ruchu, z odczytem ceny oraz ewentualnego celowania. Obecne obrazy pozwalają rozpoznać kandydatów transferów i poprawić pamięć pozycji, ale nie uzasadniają automatycznego odblokowania Buy/Play ani deklaracji gotowości do samodzielnej partii.
