# Pierwsza diagnostyczna rekomendacja BC+GRU na prawdziwym ekranie

Aktualizacja: domyślną zależność od dokładnych pikseli zastąpił detektor
dynamiczny. Wyniki na nowych klatkach: [DYNAMIC_SLOTS_PL.md](DYNAMIC_SLOTS_PL.md).
Poniższy opis ręcznych review dotyczy wcześniejszego etapu.

2026-11-01. Analizowano zapisane screenshoty z rzeczywistego meczu.
Nie uruchamiano treningu, nie tworzono modeli, nie pobierano bazy i nie
wysyłano kliknięć. SHA-256 checkpointów PPO oraz BC+GRU pozostały bez zmian.

## Dlaczego wcześniej nie było widać ruchu

`PartialRecommender.recommend()` liczył logity, lecz zwracał `action=None`,
gdy brakowało potwierdzonej legalnej akcji lub wersji/semantyki klienta.
Panel wyświetlał tylko wynik tej bramki. Nie oznaczało to, że sieć nie
potrafi obliczyć preferencji przy częściowym stanie.

Dotychczasowe bramki pozostawiono. Nie odtworzono fikcyjnych pól
`needs_action`, `pending`, limitów akcji ani pełnego stanu TavernGym.

## Trzy oddzielne wyniki

`partial_agent/proposals.py`, wywoływany z `pipeline.py`, dodaje `move_report`:

1. `raw_proposal`: argmax BC bez maski, pięć najwyższych logitów,
   status `unverified_proposal`, zawsze `executable:false`.
   Logit nie jest pewnością OCR ani prawdopodobieństwem legalności.
2. `raw_legality`: potwierdzona / nielegalna / nieznana, z konkretnymi
   brakującymi faktami: slot, obecność, koszt, blokada karty, złoto,
   pokrycie ręki/planszy lub oczekujący wybór. Geometria celu sprawdzana
   jest oddzielnie. Brak geometrii nie jest zastępowany przybliżeniem.
3. `verified_ui_subset_proposal`: wybór przez BC tylko spośród potwierdzonych
   zachowań interfejsu. Nadal diagnostyczny, nie jest gotowym poleceniem
   wykonania. `recommendation` pozostaje oddzielnym wynikiem starej bramki
   wykonania; `execution_blockers` wyjaśnia odmowę.

Potwierdzone zachowania UI:

- `WaitUntilCombat`: gdy potwierdzona jest faza zakupów. Modelowy indeks 0
  (`EndTurn`) jest tu projektowany na **oczekiwanie** na koniec zakupów.
  Nie ma przycisku wcześniejszego końca tury; nie twierdzimy, że udowodniono
  natywną maskę `EndTurn`. Wartość 0 w masce nie jest wymyślana.
- `Freeze`: tylko po bieżącym dowodzie aktywnego, darmowego przycisku
  według istniejącej kalibracji. Sam zielony kolor, stary odczyt lub
  symulatorowa maska nie wystarczają. Podgląd środka przycisku:
  `(1238.5,176)` w pikselach klienta 1920×1080.

Podczas walki propozycję surową nadal można obejrzeć, lecz ruchy modelu
mają ocenę nielegalną i nie generujemy zakupowego podzbioru UI. Przy
sprzecznościach trackera pozostaje wyłącznie niezweryfikowana propozycja.

`ActionTransaction` odrzuca oba diagnostyczne statusy. Propozycje nie
przechodzą przez podmianę statusu na `ready`. Diagnostyka nie wywołuje `issue`.

## Sloty na zapisanych klatkach

`vision_annotations/slot_layouts_v1.json` zawiera ręcznie sprawdzoną
geometrię czterech konkretnych screenshotów. `SlotReviews` stosuje ją tylko
przy identycznym SHA-256 pikseli; zmiana choćby jednego piksela odbiera
potwierdzenie. To **review zapisanych klatek, nie ogólny automatyczny detektor**.

Na dwóch klatkach karczmy 4 potwierdzono 4 sloty sklepu i 6 planszy.
Na dwóch późniejszych klatkach zamrożonego sklepu potwierdzono 7 slotów
sklepu i 7 planszy. Wcześniejszy detektor pomijał część jednostek.
Nie dopisano ID, wariantów złotych, statystyk ani niewidocznych efektów.
Istniejące niepewne dopasowania ilustracji pozostają niepewne.

W ręce wskazano widoczną kartę, lecz bez potwierdzenia pełnego pokrycia.
Jej kolejność/hipoteza slotu 0 jest **niepewna**, liczba wszystkich kart
pozostaje nieznana. Nie wolno na tej podstawie wskazać karty do zagrania.
Nowe klatki live nie otrzymują tych potwierdzeń na podstawie podobieństwa.

## Faktyczny wynik istniejącej sieci

Przetworzono kolejno:

| Klatka | Sklep / plansza — potwierdzone sloty | Surowy wybór BC | Ocena | BC w podzbiorze UI |
|---|---:|---|---|---|
| Zakupy, karczma 4 | 4 / 6 | `Play { hand: 0, pos: 6 }` | nieznana | czekaj, jedyny kandydat po pierwszej klatce |
| Kolejna klatka | 4 / 6 | `Play { hand: 0, pos: 6 }` | nieznana | **czekaj**, wybrane spośród czekaj + Freeze |
| Późny zamrożony sklep | 7 / 7 | `Play { hand: 0, pos: 6 }` | nieznana | **czekaj**, spośród dwóch zachowań |
| Kolejna późna klatka | 7 / 7 | `Play { hand: 0, pos: 6 }` | nieznana | **czekaj**, spośród dwóch zachowań |

Ostatni surowy logit Play wyniósł około 6.2154; logit wybranego w UI
oczekiwania około -0.9334. To nie jest porównanie jakości na partiach.
Zagranie blokują m.in. niepotwierdzony rzeczywisty slot ręki, koszt/
rodzaj/blokady karty oraz warunki oczekującego wyboru. Dodatkowo bramka
wykonania nie zna wersji/semantyki klienta. Pełna plansza przy nieznanym
rodzaju karty nie dowodzi sama, że chodzi o nielegalne zagranie stronnika:
nie zgadujemy, czy nierozpoznana karta jest stronnikiem czy zaklęciem.

Raporty czterech klatek:
`runs/first_match/20261101_211622_eb964164/`.
W każdym są `move_report`, `slot_review`, podgląd celów oraz bramki.

## Uruchomienie i testy

```powershell
# Offline: rekomendacje istniejącej sieci na zapisanych prawdziwych klatkach
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --images vision_data/live_shopping_t4_20261101.png vision_data/live_shopping_t4_next_20261101.png

# Live: propozycje również przy zablokowanym wykonaniu, bez klikania
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1

.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_proposal_diagnostics.py
```

Przeszło **143 testy regresji** dostępnych modułów unittest, w tym 11 nowych
testów. Trzy stare moduły wymagające brakującego pytest były jawnie wyłączone,
jak wcześniej. Nowe testy sprawdzają rzeczywiste wnioskowanie, nielegalną
surową propozycję, niezależny podzbiór UI, konflikt wersji, blokadę wykonawcy,
braki historii i błędne logity, dokładne sloty, odwołanie review po zmianie
piksela oraz geometrię kupna bez uznawania go za legalne.

Log regresji: `runs/proposal_regression_20261101.txt`.
Po doprecyzowaniu walidacji review ponownie przeszło 11 nowych testów:
`runs/proposal_tests_final_20261101.txt`.

Pierwsza użyteczna rekomendacja diagnostyczna istnieje: **poczekaj do walki**,
wybrana przez BC spośród dwóch zweryfikowanych zachowań UI. Nie ukończono
autonomicznej partii i nie deklarujemy gotowości do kupowania/zagrywania
nieznanych kart. Do tego nadal brakuje ogólnego potwierdzania slotów ręki,
kosztów, celów oraz szerszej legalności w aktualnej wersji klienta.
