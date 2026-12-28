# Poprawki po pierwszym rzeczywistym zapisie partii

2026-11-02. Praca wyłącznie offline: bez uruchamiania Hearthstone, treningu,
pobierania kart, zmiany checkpointów i wysyłania kliknięć.

## Wynik na całym zapisie: 245 klatek

| Faza | Przed | Po |
|---|---:|---:|
| Wybór bohatera | 6 | 6 |
| Zakupy | 68 | 145 |
| Walka | 6 | 51 |
| Okno wyboru | 0 | 4 |
| Koniec meczu | 0 | 1 |
| Niepotwierdzona | 165 | 38 |

Liczba klatek z potwierdzoną sceną wzrosła z 80 do 207. To pomiar pokrycia
rozpoznawania, **nie niezależnie zmierzona dokładność wszystkich 245 etykiet**.
Pozostałych 38 scen nie wymuszono na shopping. Materiał pochodzi z jednej
partii i zawiera przerwy; nie jest ślepym benchmarkiem ani ciągłym filmem.

Wybrane przypadki zweryfikowano wizualnie i zapisano jako regresje:
65/281 — Walcz; 195 — wybór trzech kart; 243 — zakupy z czerwonym licznikiem;
283 — wynik. Negatywne testy zasłaniają tytuł wyboru lub etykietę klasyfikacji:
nie wolno wtedy odpowiednio uruchomić zakupów ani potwierdzić końca meczu.

## Co zmieniono

### Rozpoznawanie scen

`hs_observer/scene_reader.py` czyta semantyczne napisy w obszarach UI:
Walcz, Wybierz bohatera, Wybierz jedno oraz wynik miejsca i Klasyfikacja.
Rozpoznawanie zakupów korzysta z odznaki karczmy, geometrii oferty i
widocznych przycisków. Nie wymaga, by przyciski były aktualnie aktywne.

Okno wyboru ma pierwszeństwo przed zakupami, nawet gdy w tle widać licznik
i sklep. Dodatkowo duże ramki ofert blokują zwykły sklep przy nieczytelnym
nagłówku. Nie przypisuje się mu fikcyjnie pełnego stanu.

Koniec meczu wymaga miejsca 1..8 oraz osobnej etykiety klasyfikacji w panelu
wyniku. Na tej partii oba odczyty dają **1. miejsce**. Normalny program
diagnostyczny potwierdził game_over i zakończył cykl statusem complete.

### Koszty i złoto

Stary wycinek kosztu odświeżania obejmował ozdobne fragmenty monety, a koszt
ulepszenia miał zbyt wąski region dla dwóch cyfr. Nowy odczyt wydziela
komponenty cyfr, obsługuje białe i zielone cyfry i nadal wymaga zgodności OCR.
Sprawdzono rzeczywiste koszty 1 oraz 10. Gdy segmentacja nie daje wyniku,
dopuszczony jest stary pełny odczyt tylko bez sprzecznych silnych głosów.
Żaden koszt nie jest ustawiany domyślnie na 1, 3 ani 0.

Poprawione fazy pozwalają odbudować stabilizację z surowych odczytów
bieżącej klatki, zamiast zachowywać dawne fałszywe resety shopping/unknown.
Złoto może też uzyskać potwierdzenie z pojedynczej bieżącej klatki, gdy
wszystkie trzy segmentacje 6/7/8 zgadzają się, wszystkie mają ważny wynik
i confidence >=35, a co najmniej dwie >=90. Słabsze odczyty nadal wymagają
kolejnych zgodnych klatek. Sprzeczny, brakujący lub zapamiętany odczyt nie
korzysta z tej ścieżki. To kontrakt dowodów OCR, nie kalibrowane prawdopodobieństwo.
Nie założono reguły gold <= maximum_gold ani nie odtwarzano wydatków z domysłu.

Aktywność przycisku sprawdza zielony obrys z lewej, prawej i od dołu,
w kolejnych obserwacjach. Usunięto niestabilne kryterium samej powierzchni
zieleni. Zielona grafika mocy przeciwnika w tym samym prostokącie nie
spełnia nowego kontraktu.

### Wybory kart

`hs_observer/choice_slots.py` obsługuje konkretny układ trzech dużych ofert
z aktywnymi obrysami po obu stronach. Każda pozycja musi być widoczna,
a geometria potwierdzona między klatkami. Nieznane układy pozostają zablokowane.

Na klatkach 70–71 potwierdzono dostępne opcje 0,1,2 i mapowanie Choose.
Identyfikatory i nazwy kart nie są dopowiadane; sieć otrzymuje maskowane
nieznane tokeny. Legalność wybrania dostępnej opcji jest oddzielona od
znajomości jej wartości. Zniknięcie modalu lub niezmieniony portret bohatera
nie potwierdzają, którą kartę wybrano.

## Faktyczne rekomendacje istniejącego BC+GRU

Końcowy przebieg całych 245 obserwacji:

| Wybór | Klatki |
|---|---:|
| Choose(1), bohater | 5 |
| Choose(2), trzecia oferta karty | 1 |
| Refresh | 2 |
| WaitUntilCombat | 143 |
| ObserveCombat | 51 |
| Brak potwierdzonej propozycji | 43 |

Refresh na klatkach 89 i 90 jest najwyżej ocenioną potwierdzoną aktywną
akcją, odpowiednio z miejsca 43 i 23 rankingu. Wyższe niepotwierdzone akcje
zostały odrzucone. Freeze miał potwierdzony kontrakt na 52 klatkach, lecz
nie został wymuszony jako uniwersalny ruch awaryjny.

To rekomendacje historyczne na obrazach. **Nie wykonano ani jednego ruchu
w kliencie i nie przypisano modelowi wyniku Twojej ręcznej partii.**

## Weryfikacja pełnego programu

Oprócz odtwarzania danych uruchomiono normalne `first_hs_match.py` na obrazach:

- `runs/first_match/20261102_133930_cdf32552/`: trzy kolejne rzeczywiste
  klatki zakupów, pełny nowy OCR. Wybory: Wait, Refresh, Refresh.
  Cykl: new_advisory, new_advisory, awaiting_observed_change.
  Trzecia klatka nie ponawia operacji ani nie udaje potwierdzonego wykonania.
- `runs/first_match/20261102_133929_0b19f865/`: rzeczywisty finał,
  automatycznie odczytane miejsce 1, game_over, complete; panel pokazuje wynik.

Główny pełny replay ponownie czyta fazy, geometrię i koszty. Pozostałe OCR
i rozpoznania kart korzystają wyłącznie z `current_observation` tej samej
zapisanej klatki, nie ze scalonej pamięci ani maski symulatora. To przyspieszone
odtwarzanie dowodów obrazu, **nie deklaracja ponownego pełnego OCR każdej klatki**.
Obrazy mają kontrolę integralności; cache faz ma kontrolę wersji detektora.
Przerwy ponad 20 s resetują stabilizację i historię modelu, zamiast dopisywać
niezaobserwowane działania. Zidentyfikowano przerwy 101,7 s i 21,5 s.

Artefakty:

- `runs/phase_audit_20261102/full_phase_pass/evaluation.json`: fazy wszystkich obrazów.
- `runs/phase_audit_20261102/policy_replay_final/evaluation.json`: końcowy ranking i kontrakty.
- Oddzielne raporty każdej klatki w katalogu policy_replay_final.
- `runs/phase_audit_20261102/final_full_tests.log`: **291 testów i 20 podtestów przeszło**.
- `runs/phase_audit_20261102/panel_regression.log`: dodatkowo 23 kontrole po końcowej zmianie prezentacji.

Wcześniejsza pełna regresja wykryła utratę poprawnego starego odczytu kosztu
na historycznym obrazie. Przywrócono kontrolowany fallback, nie obniżono
progów sprzeczności; ponowne uruchomienia przeszły.

## Zakupy, zagrania i sprzedaż — co pozostaje

Sprawdzono przejścia liczników i złota; żaden nie spełnił nawet ostrożnych
warunków kandydata Buy/Play/Sell w porównywanych sąsiednich pewnych stanach.
Nie oznacza to braku takich ruchów w Twojej grze. Niepełne rozpoznanie ręki,
szybkie wielokrotne działania między zrzutami i przerwy nie pozwalają
przypisać pojedynczego ruchu z pewnością.

Kandydaty są jawnie uncertain, nigdy dowodem legalności lub wykonania przez AI.
Nie ustawiono buy_enabled/play_enabled/sell_enabled ani nieznanych blokad
na wartości true/false tylko po to, żeby uzyskać rekomendację. Nie uzupełniono
zerami brakujących kart, celów, wariantów ani wymagań.

**Bot nadal nie jest gotowy do pełnej samodzielnej partii.** Fazy i wynik są
znacznie lepiej rozpoznawane, a istniejący model daje aktywne rekomendacje
na nowym materiale. Pozostają niezawodne odczyty wielokartowej ręki,
kontrakty Buy/Play/Sell, cele i potwierdzanie ich konkretnych skutków.
Automatyczne wejście do klienta pozostaje wyłączone.

## Odtworzenie

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe reanalyze_live_match.py --sessions runs/first_match/20261102_120758_bf2c72c4 runs/first_match/20261102_121037_d8c9ef82
```

Polecenia nie uruchamiają gry. Reanalysis zapisuje wyniki do nowego katalogu.
Modele i wszystkie oryginalne obrazy/raporty pozostają bez zmian; SHA obu
checkpointów zweryfikowano jako zgodne z wcześniejszym raportem integralności.
