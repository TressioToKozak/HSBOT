# Agent do symulatora, sezon 15 (37.2.2)

Agent sam rozgrywa całe partie Battlegrounds w lokalnym symulatorze TavernGym, przeciwko siedmiu
botom skryptowym. Nie łączy się z Hearthstone, nie czyta ekranu i klika tylko we własnym oknie.

## Przepływ jednej decyzji

```text
TavernGym ── 3497 cech + 124 karty ──> Agent ── 245 ocen ──> maska legalności + NoRepeat ──> akcja
    ▲                                                                                         │
    └── VerifiedMatch <── odczytana akcja <── zdarzenia okna <── gest myszy <── gestures ─────┘
```

| Plik | Rola |
|---|---|
| `contract.py` | Oczekiwany układ danych i wersja silnika; przy różnicy program się nie uruchomi |
| `model.py` | Sieć, zapis i wczytanie modelu |
| `session.py` | `VerifiedMatch` (sprawdzanie ruchów), `NoRepeat` (ochrona przed pętlą) |
| `gestures.py` | Układ okna; akcja → gest oraz niezależnie gest → akcja |
| `app.py` | Okno, sterowanie myszą, podgląd decyzji, kolejne partie |
| `train.py`, `evaluate.py` | Trening i ocena |
| `model_config.json` | Konfiguracja modelu, format wejścia i wyjścia, SHA-256 wag |
| `weights/`, `evaluation.json` | Gotowe wagi i wyniki ich oceny |

Poza tym katalogiem używany jest `mouse_controller.py` (wysyłanie zdarzeń myszy).

**Stan gry** agent dostaje bezpośrednio z silnika (`observe()` w `app.py` i `Game.observe`). Starsze moduły
odczytu obrazu (`hs_observer/`, `hearthstone_vision.py`) są w repozytorium, ale dotyczą wersji 36.6.3
i nie są połączone z tym agentem.

## Dane wejściowe

Jedna obserwacja to dwa wektory z `Game.observe(seat)`, little-endian:

- `features`: 3497 × `float32`, już przeskalowane przez silnik (np. atak / 10, złoto / 10, tura / 20),
- `cards`: 124 × `int32`, indeks karty + 1, a `0` oznacza puste miejsce. Słownik ma 4288 pozycji.

Cechy, w kolejności zapisu:

| Blok | Rozmiar | Zawartość |
|---|---:|---|
| `global` | 68 | Tura, faza, zdrowie, pancerz, złoto, poziom i ceny tawerny, moce bohatera, premie, rasy w lobby, questy, rodzaj oczekującego wyboru |
| `board` | 7 × 34 | Obecność, atak, życie, maks. życie, poziom, złota wersja, dołączone karty, tarcze, słowa kluczowe, rasy, misja |
| `hand` | 10 × 43 | 9 cech nagłówka (m.in. koszt, blokada, zamrożenie) + 34 cechy jednostki |
| `shop` | 8 × 43 | Jak wyżej |
| `choice` | 16 × 43 | Opcje otwartego wyboru, jak wyżej |
| `opponent` | 7 × 9 | Życie, pancerz, poziom, liczba jednostek, miejsce, ostatni i następny przeciwnik |
| `opponent_board` | 49 × 34 | Plansze przeciwników z ostatniej walki z nimi |

Karty: `misc` 19 (bohater, 2 moce, bóstwo, źródło wyboru, 9 na questy i nagrody, 5 sekretów), `board` 7,
`hand` 10, `shop` 8, `choice` 16, `trinket` 8, `opponent` 7, `opponent_board` 49.

Obserwacja nie zawiera ukrytych informacji, takich jak ręce przeciwników.

## Akcje

| Indeks | Akcja | Gest |
|---|---|---|
| 0–3 | Koniec tury, odświeżenie, zamrożenie, ulepszenie | Klik przycisku |
| 4–5, 6, 7 | Moce bohatera, mroczny dar, anulowanie | Klik przycisku |
| 8–15 | Kup z miejsca 0–7 | Przeciągnięcie na rękę |
| 16–22 | Sprzedaj z miejsca 0–6 | Przeciągnięcie na tawernę |
| 23–29 | Aktywuj jednostkę | Klik karty |
| 30–45 | Wybierz opcję lub cel 0–15 | Klik opcji lub celu |
| 46–125 | Zagraj kartę `ręka × 8 + pozycja` | Przeciągnięcie na planszę |
| 126–195 | Dołącz `ręka × 7 + cel` | Przeciągnięcie na jednostkę |
| 196 | Następna strona ręki | Klik przycisku |
| 197–244 | Przestaw `196 + źródło × 7 + cel` | Przeciągnięcie na jednostkę |

## Model

Sieć bez pamięci (bez GRU), 902 917 parametrów, dwa wyjścia: ocena 245 akcji i wartość stanu.

1. Cechy przechodzą przez `sign(x) · log(1 + |x|)`, bo statystyki pod koniec partii idą w tysiące.
2. Każda karta ma embedding 24. Jednostka (34 + 24) lub karta (43 + 24) daje token 48. Ręka, sklep
   i wybór mają osobne kodery, a plansze własna i przeciwników wspólny.
3. Plansza, ręka i sklep są łączone z zachowaniem pozycji, opcje wyboru przez maksimum, a plansza każdego
   przeciwnika przez średnią. Dwie warstwy po 256 tworzą kontekst.
4. Kup, sprzedaj, aktywuj, wybierz i zagraj ocenia się z tokenu danego miejsca i kontekstu. Dołączanie
   i przestawianie to iloczyny par tokenów. Pozostałe akcje ocenia sam kontekst.
5. Niedozwolone akcje są maskowane. W grze wybierana jest akcja z najwyższą oceną.

`NoRepeat` nie pozwala powtórzyć akcji w identycznej sytuacji w tej samej turze, a po 150 ruchach
kończy turę, gdy to dozwolone. Bez tego model potrafił bez końca zagrywać i cofać tę samą kartę.

### Trening

- **Klonowanie:** naśladowanie bota skryptowego, entropia krzyżowa, Adam 1e-3, partie danych po 512.
- **PPO:** 32 gry × 128 kroków, 3 epoki, Adam 2,5e-4, γ 0,999, λ 0,95, obcinanie 0,2, entropia 0,005.
  Przez pierwsze 5 iteracji uczy się tylko wyjście wartości. Co 40 iteracji walidacja na 100 partiach.

Używany model pochodzi z 12 minut klonowania: 1 196 032 decyzje, zgodność z botem ok. 0,91.

### Wyniki

800 partii na osobnych seedach, te same dla modelu i bota; im niższe miejsce, tym lepiej:

| Gracz | Średnie miejsce | 95% CI | Top 4 | Wygrane |
|---|---:|---:|---:|---:|
| **Model** | **4,65** | ± 0,15 | 46,2% | 11,0% |
| Bot skryptowy | 4,59 | ± 0,16 | 49,8% | 11,4% |

Różnica 0,05 ± 0,21 mieści się w błędzie: model gra podobnie do bota, którego naśladuje.
Losowe ruchy dają 7,98 (200 partii). Pełne dane: `evaluation.json`.

## Sterowanie i bezpieczeństwo

- Mysz wysyła `SendInput`, a transport odrzuca każde okno spoza własnego procesu.
- Gest staje się ruchem dopiero, gdy okno odczyta ze współrzędnych tę samą akcję, którą wybrał model.
- `VerifiedMatch` sprawdza legalność, skutek ruchu (niezależnie od kodu silnika) i zgodność z przewidzianym
  stanem. Niezgodność zatrzymuje partię bez ponawiania.
- **ESC** zatrzymuje, także w trakcie przeciągania. Drugie naciśnięcie zamyka okno. Plik `runs\STOP_BOT`
  też zatrzymuje; usuń go przed kolejnym startem.
- **Spacja** wstrzymuje i wznawia. Po utracie fokusu bot czeka, a po 5 zakłóconych gestach robi pauzę.

## Instalacja

Potrzebne: Windows, Python 3.13, Rust (rustup) i narzędzia kompilacji MSVC. Silnik to nieoficjalny
[PR nr 5 AutoTavern](https://github.com/MCG-NJU/AutoTavern/pull/5), commit `4dcbdc8`.
Uruchom w katalogu repozytorium:

```powershell
git clone https://github.com/MCG-NJU/AutoTavern ..\AutoTavern-37.2.2
git -C ..\AutoTavern-37.2.2 fetch origin pull/5/head
git -C ..\AutoTavern-37.2.2 checkout 4dcbdc8
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install numpy==2.5.4 torch==2.15.0 pytest==9.2.0 pillow==13.1.0
.\.venv\Scripts\python.exe -m pip wheel --no-deps -w ..\AutoTavern-37.2.2\dist ..\AutoTavern-37.2.2
.\.venv\Scripts\python.exe -m pip install --no-deps (Get-Item ..\AutoTavern-37.2.2\dist\*.whl)
```

### Wagi modelu

Gotowe wagi są w repozytorium: `season15/weights/agent_weights.pt` (3,6 MB, sam `state_dict`). `START_BOT.bat`
używa ich od razu, **trening nie jest potrzebny**. Program przy starcie sprawdza SHA-256 i wersję silnika.

```text
95fc89186a00abff2576198faa60a2deac2f230e9dc1fb8a0f41c6fe390dc7c0
```

Ręczne sprawdzenie i wczytanie:

```powershell
(Get-FileHash season15\weights\agent_weights.pt -Algorithm SHA256).Hash
```

```python
from season15.model import load_published
model, training = load_published()  # wymaga silnika 37.2.2
```

Podobne wagi, ale nie identyczne, można odtworzyć w 12 minut. Nowy plik trafi do `runs\season15`:

```powershell
.\.venv\Scripts\python.exe -m season15.train clone --minutes 12
```

Grafiki kart są opcjonalne. Bez nich okno pokazuje nazwy i statystyki.

## Uruchomienie

Kliknij dwukrotnie `START_BOT.bat` albo:

```powershell
.\START_BOT.bat --speed 2 --games 3 --seed 500
```

`--windowed` otwiera zwykłe okno, `--no-mouse` to ukryty przebieg bez kursora, `--model` wskazuje inny
model. Bez `--games` bot gra do zatrzymania. Dzienniki trafiają do `runs\season15_games`.

Testy, dalszy trening i ocena:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -c NUL --rootdir . -p no:cacheprovider season15/tests
.\.venv\Scripts\python.exe -m season15.train ppo --init season15\weights\agent_weights.pt --minutes 60
.\.venv\Scripts\python.exe -m season15.evaluate season15\weights\agent_weights.pt --games 200
```

Plik `runs\STOP_TRAINING` kończy trening i zapisuje model. Usuń go przed kolejnym startem.

## Stan testów i ograniczenia

- 67 testów przechodzi. Pełne partie w ukrytym oknie, także kilka pod rząd, kończą się bez błędów.
- Fizyczny kursor, pełny ekran 1920×1080: jedna pełna partia, 167 ruchów, 0 powtórzonych gestów, 79 s
  przy `--speed 2.5`. ESC w trakcie przeciągania zwolnił przycisk w ok. 60 ms i nie wykonał ruchu.
- Instalacja według powyższej instrukcji przeszła na świeżej kopii repozytorium, na komputerze z gotowym
  Pythonem, Rustem i MSVC. Kompilacja silnika trwała ok. 6 minut.
- Pełny trening PPO nie został ukończony. Przerwało go zapętlenie, które usuwa `NoRepeat`.
- Zgodność wszystkich kart z prawdziwą grą nie jest potwierdzona. Znany błąd silnika: Efficient Engineer
  i Timewarped Engineer przy Drakkari Enchanter.
- Przeciwnikami są boty skryptowe, więc wyniki nie mówią o grze przeciwko ludziom.
