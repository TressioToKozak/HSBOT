# Pamięć rozgrywki i sekwencje klatek

Nowy, osobny model uczący się bezpośrednio na częściowych obserwacjach jest
opisany w [PARTIAL_AGENT_PL.md](PARTIAL_AGENT_PL.md). Nie wymaga kompletności
starego wektora; nadal wymaga potwierdzenia legalności pokazywanego ruchu.

Implementacja z 1 listopada 2026. Przeczytano `BRIDGE_PL.md` i zweryfikowano
kod przed rozszerzeniem. Bez pobierania bazy kart, treningu PPO, zmiany modeli,
uruchamiania Hearthstone i sterowania oficjalnym klientem.

## Co zostało zaimplementowane

- `hs_observer/tracker.py`: pamięć jednej sesji meczu, fakty z pochodzeniem,
  czasem, identyfikatorem klatki i statusem pewności; pełne zdarzenia klatki,
  ostatnie zmiany, rejestr instancji i historycznych plansz przeciwników.
- `pipeline.py`: porównanie kompletności bez pamięci i z pamięcią, istniejący
  adapter, kontrola legalności oraz bramka PPO. Konflikty trackera blokują sieć.
- `replay.py`: odtwarzanie sekwencji screenshotów według manifestu, osobne
  profile i korekty klatek, granice sesji oraz raporty JSON i panele PNG.
- `observe_hearthstone.py --sequence`: tryb offline, opcjonalnie panel GUI.
  Dotychczasowe tryby pojedynczego obrazu i live również używają trackera.
- `tracker_fixtures.py`, `make_tracker_demo.py`: oznaczone syntetyczne obrazy
  i etykiety testowe. To nie jest OCR prawdziwej gry ani kompletna symulowana partia.
- Panel pokazuje stan bieżący, historyczne informacje z oznaczeniem ich zakresu,
  ostatnie zdarzenia, sprzeczności, przyrost kompletności i blokady rekomendacji.

## Zasady pamięci

Każdy fakt w stanie trackera ma `source`, `source_frame`, `observed_at`,
`session_id`, `confidence` i `status`. Pewność ma trzy poziomy:
`confirmed`, `uncertain`, `unknown`. Nie są to skalibrowane procenty.

Potwierdzone właściwości stabilne w sesji, np. wcześniej rozpoznany bohater,
tożsamość jego mocy i wersja klienta, mogą być zachowane wraz z pierwotnym
czasem i źródłem. Sprzeczna potwierdzona obserwacja tworzy konflikt;
nie zastępuje po cichu poprzedniego pewnego faktu.

Niewidoczne wartości zmienne — złoto, HP, pancerz, statystyki, liczba obiektów
i pokrycie strefy — nie pozostają potwierdzone. Tracker zachowuje ostatnią
wartość jako niepewną i zapisuje `last_confirmed`; adapter jej nie koduje.
Nieznane pozostaje NaN/-1, nie zero.

Jeśli plansza zniknie na kilka klatek, ostatnio widziane karty nadal są
w pamięci historycznej. Nie są umieszczane jako pewna bieżąca plansza.
Puste `cards: []` bez dowodu pełnego pokrycia nie oznacza pustej strefy.

### Powiązanie instancji

Powtarzające się identyczne karty nie są automatycznie utożsamiane. Odzyskanie
pewnej tożsamości/normalnego lub złotego wariantu wymaga potwierdzonego
`track_id` oraz `identity_continuity` — dowodu ciągłości tej samej instancji
bez nierozstrzygniętej transformacji. Dynamiczne statystyki nie dziedziczą
przez to potwierdzenia.

W demonstracji takie dowody dostarczają jawne etykiety testowe. Obecny detektor
na prawdziwym obrazie nie dostarcza jeszcze pewnych identyfikatorów instancji.
Nie należy mylić działającego mechanizmu pamięci z gotowym automatycznym
śledzeniem każdej zasłoniętej lub zduplikowanej karty.

### Zdarzenia i walki

Zmiany potwierdzonych pól, statystyk, stref, faz i numeru tury są rejestrowane.
Powiązania typu ubytek sklepu + przyrost ręki, ręka → plansza lub ubytek planszy
+ wzrost złota tworzą `possible_purchase`, `possible_play`, `possible_sale`.
Pozostają **niepewne**: kilka ruchów lub efekty zdolności mogą dać taki sam
obraz. Sama zmiana złota nie dowodzi zakupu.

Wynik walki zapisujemy tylko przy jawnym potwierdzonym odczycie wyniku.
Ubytek HP nie jest zastępstwem za wynik, a brak bannera nie oznacza remisu.
Ostatni zaobserwowany wynik jest opisany jako historyczny — nie zakładamy,
że znamy najnowszy wynik gry, jeśli obserwacja była niepełna.

Planszę przeciwnika do pamięci modelu zapisujemy z potwierdzonego początku
walki i po potwierdzeniu jego względnego indeksu względem miejsca gracza.
Pozycja w rankingu lub sam portret nie wyznaczają tego indeksu.
Nie zapisujemy zniszczonych już jednostek ze środka walki jako pełnej planszy
początkowej. Brak początku kolejnej walki unieważnia właściwą pamięć do PPO,
a przy nieznanym przeciwniku — wszystkie potencjalnie nieaktualne wpisy.

Tracker odrzuca odwróconą kolejność czasu, powtórzony ID klatki i zduplikowane
pewne ID instancji w jednej klatce. Pominięte lub cofnięte numery tur tworzą
ostrzeżenie i blokują rekomendacje. Nowy mecz wymaga nowej sesji. Konflikty
nie są automatycznie rozwiązywane przez zgadywanie; obecnie trzeba je wyjaśnić
w danych wejściowych i odtworzyć sesję ponownie.

## Rzeczywiste wyniki demonstracji

Sekwencja: `vision_sequences/tracker_demo_v1/sequence.json`, 8 oznaczonych
syntetycznych klatek i etykiet. Obejmuje zakup, zagranie, buff bez odgadniętej
przyczyny, początek walki, zasłonięcie, nową turę, sprzedaż i nieznaną kartę.
Nie mierzy skuteczności OCR. Widoczne etykiety i pola fixture są zadanymi
danymi testowymi; nie są obserwacjami wyciągniętymi z prawdziwego filmu.

| Wynik | Bez pamięci, ostatnia klatka | Z pamięcią, ostatnia klatka |
|---|---:|---:|
| Znane cechy | 945/3227 | 1162/3227 |
| Znane indeksy kart | 24/124 | 33/124 |

Pamięć odzyskała **217 cech i 9 indeksów**. 217 to zapis jednej historycznej
planszy przeciwnika: parametry widzianej jednostki oraz kodowanie sześciu
potwierdzonych pustych slotów. Dziewięć indeksów obejmuje siedem pozycji tej
planszy oraz zapamiętanego bohatera i moc. Nie są to dziewięć nowych kart.

W całej sekwencji odzyskano 8 różnych stabilnych faktów: tożsamość, nazwę,
typ i wariant instancji oraz wersję klienta, bohatera, jego nazwę i moc.
Nie sumujemy ponownego wykorzystania tego samego faktu jako nowej informacji.
Zapamiętano jedną planszę przeciwnika. Najlepsza klatka miała 1163 cechy
i 34 indeksy. Rekomendacja była zablokowana we wszystkich ośmiu klatkach.

Końcowo nadal brak **2065 cech i 91 indeksów**, w grupach:

| Grupa | Brakujące cechy |
|---|---:|
| Globalne i liczniki | 44 |
| Zadania | 6 |
| Oczekujący wybór | 9 |
| Sklep | 1 |
| Opcje wyboru | 640 |
| Przeciwnicy i pozostała pamięć | 1365 |

Nie ma również potwierdzonej pełnej maski legalnych akcji. Część braków to
nieudowodniony brak obiektów, np. brak wyboru, a nie 640 rzeczywiście obecnych
przedmiotów. Bez dowodu nie wstawiamy zer tych slotów.

Raport: `runs/sequences/20261101_182135_3c3f34c7/summary.json`.
Każda klatka ma pełny raport `frame_000N.json`, w tym dokładne listy braków,
`tracker.frame_events`, `tracker.recent_changes` i `current_observation`.

## Trzy screenshoty użytkownika

Kopie oryginałów, profile kadrowania i korekty widocznych liczników są w
`vision_sequences/user_samples_v1/`. Oryginałów z Temp nie zmieniano.

Obrazy mają rozmiary 1165×1030, 1050×925 i 781×696. Nie są domyślnymi
klatkami klienta 1920×1080. Są przycięte, częściowo zasłonięte interfejsem
filmu/czatem, a ostatni przedstawia walkę w toku. Dostały odrębne profile.
Zapisany czas jest jawnym zegarem replay, nie datą nagrania.

Nie ma zweryfikowanej ciągłości meczu ani chronologii. Każdy screenshot otwiera
osobną sesję, więc **przyrost z pamięci wyniósł 0**. Nie zbudowano fikcyjnej
historii zakupów pomiędzy tymi obrazami.

Z jawną wizualną korektą odczytów (nie jest to wynik samego OCR):

| Screen | Złoto | HP | Pancerz | Faza | Znane cechy |
|---|---|---:|---|---|---:|
| 1 | 9/10 | 10 | 5 | zakupy | 5 |
| 2 | 11/10 | 10 | 5 | zakupy | 5 |
| 3 | 0/10 | 5 | nieznany | walka | 4 |

Nie obcięto 11/10 do 10/10. Brak czytelnej tarczy w trzecim obrazie nie został
zamieniony na zero pancerza. Nie potwierdzono wersji gry ani dokładnych slotów
kart. Rekomendacje są zablokowane.

Dotychczasowy detektor kandydatów znalazł w tych klatkach odpowiednio
5/4/1, 1/1/1 i 0/0/0 kandydatów sklepu/planszy/ręki. To nie są liczby kart
obecnych w grze — pokazują ograniczenie detekcji złotych ram, przyciętych
obiektów i animacji. Wartości typu 5.5k pozostają nieznane jako dokładne
statystyki. Nie przeliczamy zaokrąglonego napisu na rzekomo pewną liczbę.

Raport screenshotów: `runs/sequences/20261101_181357_76f72115/summary.json`.

## Czy pełny stan PPO został odzyskany?

**Nie.** Pamięć zwiększa kompletność, ale nie dostarcza sama niezaobserwowanych
modyfikatorów, liczników, kolejek kart, celów wyboru ani całej historii walk.
Brakuje też potwierdzonej maski 245 akcji; dla prawdziwych obrazów dodatkowo
wersji klienta, pewnej segmentacji i ciągłości instancji. Model legacy nie ma
historycznego hasha katalogu w checkpointcie. Szczegóły kontraktu są w BRIDGE_PL.md.

Żaden wektor ani maska nie są pożyczane z losowej partii TavernGym do obrazu.
Fixture z etykietami także nie może odblokować modelu przez pole `native_mask`.
Testy sprawdzają brak wywołania sieci dla niepełnego replay i konfliktu wersji.

Kolejny konkretny etap to ciągłe nagranie od początku meczu i anotacja kolejnych
instancji, zwłaszcza złotych kart oraz zasłoniętej ręki. Mechanizm replay już
pozwala sprawdzać takie sekwencje i mierzyć przyrost kompletności bez treningu
PPO. Potem trzeba dodawać potwierdzone obserwacje zdarzeń i tooltipów.

## Uruchamianie

```powershell
# Demo z panelem, bez uruchamiania gry
.\.venv\Scripts\python.exe observe_hearthstone.py --sequence vision_sequences/tracker_demo_v1/sequence.json

# Raport wszystkich klatek do NOWEGO katalogu
.\.venv\Scripts\python.exe observe_hearthstone.py --sequence vision_sequences/tracker_demo_v1/sequence.json --headless --output-root runs/sequences

# Dostarczone screenshoty jako niezależne próbki
.\.venv\Scripts\python.exe observe_hearthstone.py --sequence vision_sequences/user_samples_v1/sequence.json --headless --output-root runs/sequences

# Wygenerowanie innego zestawu syntetycznych klatek (katalog musi być nowy)
.\.venv\Scripts\python.exe make_tracker_demo.py vision_sequences/my_new_demo
```

Manifest ma `schema_version: 1`, tablicę `frames` i opcjonalny `session_id`.
Każda klatka wymaga `id`, `timestamp` z timezone i `image`. Opcjonalne:
`profile`, `review`, `new_session`, `session_id`. Ścieżki są względem manifestu.
W trybie `input_kind: labelled_fixture` można wskazać `observation` z etykietami
schema v2; jest to jawnie raportowane i nie udaje analizy pikseli.

Nie ma odtwarzania checkpointu pamięci po restarcie procesu. Pełny stan i
historia zdarzeń są zapisywane w raportach kolejnych klatek; tę samą pamięć
można odtworzyć, ponownie przetwarzając manifest. W obrębie procesu pamięć
działa ciągle. Nowa sesja zaczyna historię od nowa.

## Testy i ochrona danych

Przeszło **67 testów bez pominięć**: 17 trackera, 5 replay, 13 mostu PPO,
18 obserwatora i 14 katalogu/obrazów. Obejmują zasłonięcia, upływ czasu,
nieznane karty, złote warianty, niepewny OCR, sprzeczności wersji, przejścia
tur, statystyki, pamięć przeciwnika i brak legalnej maski. Panel replay
uruchomiono i zamknięto automatycznie bez błędu.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_tracker.py -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_sequence_replay.py -v
```

Checkpoint best nadal ma SHA-256
`085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`,
identyczne z poprzednią weryfikacją. Nie używano połączeń sieciowych do
aktualizacji danych, nie uruchamiano treningu ani klienta gry. Dotychczasowe
modele, NPZ i screenshoty pozostały nienadpisane.
