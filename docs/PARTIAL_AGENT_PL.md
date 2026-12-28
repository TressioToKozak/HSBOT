# Osobny agent dla niepełnych obserwacji — prototyp BC

Zaimplementowano i wytrenowano nowy komponent. Nie wymaga odtworzenia
3227 cech ani 124 indeksów starego modelu. **Działa technicznie, ale gra
wyraźnie słabiej od nauczyciela i nie jest gotowy do doradzania w meczu.**

Dotychczasowe modele i dane zachowano. Nie pobierano ponownie bazy.
Nie uruchamiano oficjalnego klienta ani automatycznego klikania.

## Nowy kontrakt obserwacji

Kod: `partial_agent/observation.py`, `model.py`, `inference.py`.

Jedna obserwacja:

- 44 tokeny: bohater, dwie moce, 8 miejsc sklepu, 7 planszy, 10 ręki,
  16 opcji wyboru. Nierozpoznany ID nie jest mapowany przez modulo.
- ID tokenu **0 = potwierdzony pusty slot**, **1 = nieznana karta**,
  pozostałe to stabilne indeksy lokalnego katalogu z przesunięciem +2.
- Przy karcie: obecność, atak, aktualne zdrowie, złoty wariant, poziom i pozycja.
  Każda liczba ma osobno wartość, maskę dostępności i znacznik potwierdzenia.
  Tożsamość ma osobne znaczniki dostępności i potwierdzenia.
- Pozycja wykryta tylko jako kolejność kandydatów jest niepewna; nie udaje
  potwierdzonego slotu akcji. Niejednoznaczna rodzina ilustracji też jest niepewna.
- Pola globalne: złoto, HP, pancerz, poziom karczmy, tura, ceny odświeżenia
  i ulepszenia oraz zarezerwowane wolne odświeżenia. Ostatnie pole nie jest
  obecnie wiarygodnie odczytywane i pozostaje brakujące w projektorze treningowym.
- Faza: nieznana, wybór bohatera, zakupy, wybór opcji, walka, koniec meczu.
- Dla 245 akcji para bitów: czy legalna i czy w ogóle rozstrzygnięta.
  Nieznana legalność jest innym stanem niż potwierdzony zakaz.

Wektor liczbowy ma 1400 wartości, lista tokenów 44 ID. Sieć ma embeddingi
8-wymiarowe, warstwę 1752→128, GRU 64 i głowę 245 akcji, ok. 310 tys.
parametrów. Przetwarza **trzy ostatnie obserwacje**. Długość historii jest
jawna; dopełnienie po ostatniej ważnej klatce nie wpływa na wynik.

Zero jest dozwolone jako techniczny payload brakującej liczby **wyłącznie
wraz z maską braku**. Potwierdzone 0 złota ma kod `[0,1,1]`, brak złota
`[0,0,0]`. Test sprawdza nie tylko różnicę kodowania, ale również różne logity
wytrenowanej sieci dla obu przypadków. Nie twierdzimy, że sieć potrafi dzięki
temu poznać brakującą wartość.

Statusy są kategoriami, nie procentami poprawności. Historia ma ograniczenie
trzech obserwacji, bez jawnego modelu nierównych odstępów czasu.

## Dane: projekcja ekranu, nie losowe kasowanie starego wektora

`project_game()` korzysta z białej listy publicznych informacji z obserwacji
TavernGym: własne widoczne karty, wartości na kartach, podstawowe liczniki,
bohater, moce i opcje modalnego wyboru. Nie podaje RNG, stanu przeciwników,
kolejek, ukrytych liczników, maksymalnego HP ani listy niewidocznych efektów.

Widoczność jest modelowana grupami:

- wachlarz ręki zasłania tożsamość/statystyki trzech końcowych kart;
- przycięcie usuwa ciągły prawy fragment sklepu i planszy;
- animacja odświeżenia czasowo zasłania całą strefę sklepu;
- modalny wybór zasłania strefy za oknem;
- niejednoznaczna ilustracja nie potwierdza wariantu złotego;
- zasłonięty HUD ukrywa całe grupy liczników.

Scenariusz jest powiązany z turą i położeniem strefy; nie jest niezależnym
losowym maskowaniem 3227 współrzędnych. Nadal to **syntetyczna projekcja**,
nie skalibrowany model rzeczywistych błędów OCR. Nie symuluje jeszcze wszystkich
fałszywych pozytywnych rozpoznań, animacji, skinów, tooltipów i pominiętych ruchów.

Natywny Game nie dostarcza osobnych klatek animowanej walki. Obserwacje
decyzyjne w zbiorze pochodzą z wyborów i zakupów; nie ma dowodu wytrenowania
modelu na prawdziwych obrazach walki. Odstępy między decyzjami także różnią
się od częstotliwości screenshotów. To istotna luka domeny obrazu.

## Wykonany trening

Nauczycielem był niezmieniony `hearthstone_ppo_best.pt`. Wygenerowano:

- 120 partii treningowych, **14766 decyzji**, seedy od 2100000;
- 24 osobne partie walidacyjne, **3001 decyzji**, seedy od 3100000;
- historia jest resetowana przy każdej partii; podział nie miesza decyzji
  jednego meczu między treningiem i walidacją.

Wytrenowano i zachowano trzy osobne eksperymenty:

1. `runs/partial_agent/20261101_184011_36046a43/student.pt`: 10 epok,
   tylko masked CE. Walidacja 66,48% zgodności, lecz surowy argmax bardzo
   często wybierał akcje nielegalne — klasy zawsze wyłączone przez maskę
   praktycznie nie otrzymywały właściwego sygnału obniżającego ocenę.
2. `runs/partial_agent/20261101_184541_12223343/student.pt`: 15 epok,
   masked CE + 0,35 × unmasked CE, nowy katalog bez nadpisania pierwszego.
3. **Wariant końcowy:** `runs/partial_agent/20261101_184721_b0395294/student.pt`.
   20 epok, masked CE + 0,15 × unmasked CE, inicjalizacja embeddingów kart
   kopiami z nauczyciela. Nauczyciel nie jest aktualizowany.

Warianty 2–3 ponownie użyły tych samych zapisanych danych — nie zbierano
nowych partii do dostrajania na zbiorze testowym. Wybór epoki następuje według
najmniejszej walidacyjnej cross entropy. Końcowy wariant miał stratę 1,1237,
zgodność treningową 73,51% i walidacyjną **63,75%**. Nie wybrano go na
podstawie wyniku końcowych partii testowych.

Natywna maska ogranicza treningową stratę i wyjście w symulatorze, ale **nie
jest cechą wejściową ucznia**. Jako wejście otrzymuje on tylko trójwartościowe
warunki wynikające z częściowej obserwacji.

Nie uruchamiano RL. BC ujawniło duży spadek siły gry i lukę między danymi
nauczyciela a stanami odwiedzanymi przez ucznia. Następny sensowny eksperyment
to agregacja danych na trajektoriach ucznia (DAgger), dopiero potem porównanie
z RL na częściowych obserwacjach. Obecny wynik nie uzasadnia przedstawiania
prototypu jako skutecznego gracza.

## Niezależne partie — faktyczne wyniki

Ostateczna ocena użyła nowych seedów od **5100000**, po ustaleniu wariantu
końcowego. 40 tych samych seedów na każdy profil i dla nauczyciela.

| Wejście ucznia | Partie | Średnie miejsce | Top 4 |
|---|---:|---:|---:|
| Czytelna projekcja ekranu | 40 | 6,800 | 5,0% |
| Zasłonięcia podobne do ekranu | 40 | 6,275 | 20,0% |
| Przycięty kadr | 40 | 6,600 | 12,5% |
| Minimalne informacje | 40 | 7,375 | 2,5% |
| Nauczyciel PPO — pełne wejście | 40 | 5,025 | 40,0% |

Nie ma monotonicznej poprawy z większą ilością danych. 40 partii na profil to
mała próba, a różnice trajektorii potęgują błędy BC. Uczeń przegrywa z
nauczycielem. Wynik 20% nie jest skutecznością na prawdziwym Hearthstone.

W 160 grach ucznia było **12739 decyzji i 0 nielegalnych wyjść po bramce**.
Ocena gry używała jednak natywnej maski jako jawnej wyroczni legalności.
Bez niej surowy argmax był nielegalny w 6491 decyzjach. Bezpieczeństwo wynika
z bramki, a nie z niezawodnego nauczenia się reguł przez sieć.

W użytej projekcji warunków widocznych nie dało się potwierdzić żadnej
samodzielnej akcji: `visible_only_covered_decisions = 0`. Nie wolno więc
przenieść tych wyników na rzeczywisty ekran, gdzie tej wyroczni nie mamy.

Raport: `evaluation_20261101_185037_abaef9.json` w katalogu wariantu końcowego.
Pierwszy eksperyment oceniono na innych seedach, od 4100000; jego wyników
nie traktujemy jako bezpośrednio sparowanego porównania z końcowym wariantem.

## Wpływ informacji na tych samych stanach

Osobny test: 20 nowych partii nauczyciela, seedy od **6100000**, 2099
identycznych stanów dla każdego profilu. Tu porównujemy decyzje, nie wyniki
partii rozgrywanych przez ucznia.

| Profil | Średnio nieznanych tokenów | Zgodność z nauczycielem |
|---|---:|---:|
| Czytelny | 0,00 | 66,22% |
| Zasłonięcia | 6,05 | 65,36% |
| Przycięty | 13,59 | 67,27% |
| Minimalny | 41,00 | 57,88% |

Więcej informacji nie daje jeszcze niezawodnej przewagi. Te wartości także
liczono po ograniczeniu wyjścia do legalnych akcji silnika. Surowy argmax
pozostawał często nielegalny, szczególnie w profilu minimalnym (74,94%).

Raport: `paired_visibility_20261101_185343_f4bef6.json`.

## Integracja z obrazem i legalność

`--partial-checkpoint` włącza nowy model w `observe_hearthstone.py` i replay.
Historia jest przypisana do trackera danej sesji, nie do globalnego obiektu
sieci. Nowy mecz zaczyna historię od nowa. Starszy adapter pozostaje jako
diagnostyka porównawcza i **nie blokuje nowego agenta swoją niekompletnością**.

W trybie partial do analizy nie trzeba ładować wag starego PPO ani nauczyciela.
Stary adapter służy tylko do opcjonalnej diagnostyki porównawczej.
Sieć może wykonać analizę niepełnego obrazu. Publiczna rekomendacja pojawia
się tylko wtedy, gdy istnieje co najmniej jedna potwierdzona legalna akcja,
nie ma sprzeczności i zgadza się wymagany kontrakt wersji. Spośród takich
akcji wybierany jest argmax. Akcje niepewne nie są dopuszczane do tego zbioru.

Na prawdziwym zapisanym screenie sieć wykonała analizę z 39 nieznanymi
tokenami. Nie pokazała ruchu: brak potwierdzenia `needs_action`, `pending`,
`action_cap_reached` i `skipping`, a także wersji klienta. To blokada
**legalności**, nie wymóg odzyskania wszystkich cech starego PPO.

Artefakt analizy: `runs/observer/20261101_185007_113af3e8/report.json` i `panel.png`.
Końcowy test samodzielnego runtime: `runs/observer/20261101_190930_ea985e31/`.
Uruchomiono go z celowo nieistniejącymi ścieżkami starego PPO i jego metadanych;
nowy model wykonał analizę i prawidłowo zablokował wyświetlenie niepotwierdzonej akcji.
Replay nowym agentem: `runs/partial_panels/20261101_185004_d9f6b4b5/`.

Pozytywny test panelowy z niepełną obserwacją i natywnie zweryfikowanymi
warunkami zwrócił legalne **EndTurn** przy 41 nieznanych tokenach. Starszy
model był w tym samym raporcie zablokowany. To kontrolowany fixture
symulatora, **nie wykrycie legalności na prawdziwym screenie**; jedyna
potwierdzona akcja nie dowodzi dobrej strategii.
Artefakt: `runs/partial_panels/confirmed_action_b8cdf3ef/`.

## Uruchamianie

Z katalogu projektu:

```powershell
# Prawdziwy zapisany screen + nowy agent
.\.venv\Scripts\python.exe observe_hearthstone.py --image vision_data/hearthstone_screen.png --partial-checkpoint runs/partial_agent/20261101_184721_b0395294/student.pt

# Offline replay z nowym agentem
.\.venv\Scripts\python.exe observe_hearthstone.py --sequence vision_sequences/tracker_demo_v1/sequence.json --partial-checkpoint runs/partial_agent/20261101_184721_b0395294/student.pt

# Nowy trening zapisuje osobny katalog; nigdy nie nadpisuje oryginalnego PPO
.\.venv\Scripts\python.exe train_partial_agent.py --games 120 --validation-games 24 --epochs 20 --unmasked-weight 0.15 --init-teacher-embeddings

# Ocena: użyj nowych, nieużytych wcześniej seedów dla nowego eksperymentu
.\.venv\Scripts\python.exe evaluate_partial_agent.py runs/partial_agent/20261101_184721_b0395294/student.pt --games 40 --seed-base 5100000
.\.venv\Scripts\python.exe analyze_partial_visibility.py runs/partial_agent/20261101_184721_b0395294/student.pt --games 20
```

Tryb `--live` też przyjmuje `--partial-checkpoint`, lecz nie uruchamiano klienta
gry w ramach tej pracy. Brak flagi zachowuje dotychczasowy tryb starego modelu.
Nie ma automatycznej promocji ani zastępowania istniejących checkpointów.

## Testy i zachowanie zasobów

Przeszły **83 testy bez pominięć**: 16 nowego agenta i 67 regresji.
Sprawdzono różnicę między brakiem i zerem, nieznany ID i pusty slot,
niezależność od oracle w wejściu, poprawne dopełnienie historii, konflikty
wersji, brak wycieku nielegalnego argmax i oddzielenie nowej bramki od starego
wektora. Potwierdzono rzeczywistą analizę przez sieć przy zablokowanej akcji.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_partial_agent.py -v
```

Wszystkie rootowe `.pt` sprawdzono SHA-256 przed i po treningach. Dotychczasowy
best nadal ma `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`.
Dane i wagi uczniów są w nowych katalogach `runs/partial_agent/`.
Treningi 2–3 kopiują dane do nowych katalogów, nie zmieniają źródłowych NPZ.
