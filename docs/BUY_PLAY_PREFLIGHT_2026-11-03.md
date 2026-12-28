# Weryfikacja Buy/Play na filmie

Analiza offline `dobota.mp4`. Modele, dane źródłowe i film pozostały bez zmian. Bez treningu, pobierania kart i wejścia do klienta.

## Wynik na rzeczywistych obrazach

Pełny obserwator, tracker, istniejący BC+GRU i ranking uruchomiono na sześciu różnych klatkach: 91,200; 91,467; 91,733; 92,800; 96,000; 96,267 s. Raporty: `runs/dobota_video_20261103/card_preflight_pipeline/20261103_124121_2744e415/`, log `runs/dobota_card_preflight_pipeline.log`.

| Moment | Potwierdzone informacje | Wynik |
|---|---|---|
| 91,467 s, przed zakupem | Złoto 3/3, sklep 3 sloty, ręka 0, plansza 0 | Buy(0), Buy(1), Buy(2): nieznana legalność |
| 92,800 s, karta nad bohaterem | Rozpoznana rodzina Risen Rider poza slotami | Ręka niekompletna; aktywne ruchy zablokowane |
| 96,267 s, po zagrywaniu | Złoto 0/3, sklep 1 slot, ręka 0, plansza 1 | Brak karty w ręce do potwierdzenia Play |

Przed zakupem braki dla Buy to: `unobstructed`, `supported_kind`, `live_cost`, `affordable`, `buy_enabled`. W tej konkretnej próbce geometria jest już kompletna, ale dwuetapowe rozpoznawanie ilustracji nie potwierdziło typu karty w slotach przed animacją. Dopasowanie rodziny na wcześniejszych/późniejszych obrazach nie zostało przeniesione jako bieżący dowód.

Ranking na wszystkich sześciu klatkach wybrał WaitUntilCombat. **Nie uzyskano potwierdzonego Buy ani Play na prawdziwym ekranie.** Nie pominięto blokad w celu uzyskania aktywnego ruchu.

Osobne odczyty HUD (`runs/dobota_purchase_budget.json`) pokazują 3/3 do 92,533 s, brak zgodnego odczytu na 92,800 s, a następnie odczyty 0/3. Część odczytów 0/3 nie spełnia ostrego warunku potwierdzenia pojedynczej klatki; produkcyjny obserwator stosuje też stabilizację wieloklatkową. Jest to dowód zmiany salda netto, nie potwierdzenie jednostkowej ceny zakupu ani aktualnej ceny następnego obiektu. Nie podnosimy kosztu katalogowego do kosztu live.

## Naprawione błędy

1. Kontrakt Play nie sprawdzał bieżącego kosztu i wystarczającego złota, mimo że raport deklarował te pola jako wymagane. Teraz oba są wymagane. Zarówno Buy, jak i Play odrzucają koszt ze źródła `cached_bg_catalog`, nawet jeśli został błędnie wstawiony pod klucz `cost` zamiast `catalog_cost`.
2. Blokada nieprzypisanej karty poza slotami dotyczyła kontraktów klienta, ale część maski i `ui_choices` mogła nadal dopuścić Freeze. `visible_actions` cofa wszystkie pozytywne aktywne akcje do nieznanych podczas takiej interakcji. Oczekiwanie pozostaje dostępne, a wcześniej udowodnione akcje nielegalne nie są zmieniane.
3. Dodano `hs_observer/card_preflight.py`: lista jawnych warunków dla każdego Buy/Play, osobno dane katalogowe i koszt live, konkretny indeks, geometria oraz powody blokad. Wynik nigdy nie jest wykonywalny. Raport jest zapisany przez `first_hs_match.py` i wyświetlany w panelu.

## Testy

52 testy ukierunkowane zaliczono (`runs/dobota_preflight_final_tests.log`). Sprawdzają m.in.:

- Buy i Play przy kompletnych jawnych danych na atrapach.
- Brak kosztu live, błędne użycie kosztu katalogowego i niewystarczające złoto.
- Nielegalny indeks wstawienia niezależnie od braków danych o koszcie.
- Brak obejścia blokady przeciągania przez natywną maskę, fallback Freeze i ranking.

Pozytywne przypadki na atrapach nie są wynikiem na prawdziwej grze. Końcowa pełna regresja: **335 testów i 20 podtestów zaliczonych**, bez błędów, 108,43 s (`runs/dobota_buy_play_final_suite.log`).

## Co konkretnie potrzebne do dalszego odblokowania

- Bieżący, potwierdzony typ obiektu w slocie przed ruchem; sama zapamiętana rodzina nie wystarcza przy zmianach oferty i wariantach.
- Dowód ceny i dostępności zakupu lub zagrania w danym stanie. Jeżeli cena nie występuje na obrazie, potrzebny jest zweryfikowany profil reguł powiązany z wersją klienta i wariantem karty, a nie domyślne 3/0 albo zmiana złota po poprzednim ruchu.
- Dla Play: rzeczywiste przypisanie do indeksu ręki oraz rozpoznanie blokad i ewentualnych wymagań celu. Widoczna droga sklep → przeciąganie → plansza nie dowodzi istnienia spoczynkowego slotu ręki 0.

Nie należy teraz trenować modelu ani zakładać, że kolejny zwykły film sam uzupełni niewidoczne reguły. Najbliższa praca to niezależne potwierdzanie typu obiektu z geometrii i rozstrzygnięcie, które wymagania można odczytać z UI, a które wymagają wersjonowanych reguł. Obecny materiał wciąż wystarcza do testowania rozpoznawania; nie deklarujemy gotowości do pełnej autonomicznej partii.
