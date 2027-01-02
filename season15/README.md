# Agent do symulatora, sezon 15 (37.2.2)

Gra wyłącznie w TavernGym. Nie przechwytuje ekranu i nie steruje myszką. Korzysta z pełnej
obserwacji silnika (3497 cech, 124 karty) i natywnej maski 245 akcji, więc nie jest modelem
do odczytu obrazu.

## Silnik

Kod z [PR nr 5 AutoTavern](https://github.com/MCG-NJU/AutoTavern/pull/5), commit `4dcbdc8`,
zbudowany w sąsiednim folderze `AutoTavern-37.2.2`. Silnik jest nieoficjalny. `contract.py`
porównuje układ cech, akcje, wersję i skrót źródeł. Przy różnicy program się nie uruchomi.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install numpy==2.5.4 torch==2.15.0 pytest==9.2.0
.\.venv\Scripts\python.exe -m pip install --no-deps (Get-Item ..\AutoTavern-37.2.2\dist\*.whl)
```

## Polecenia

```powershell
.\.venv\Scripts\python.exe -m pytest -q -c NUL --rootdir . -p no:cacheprovider season15/tests
.\.venv\Scripts\python.exe -m season15.train clone --minutes 12
.\.venv\Scripts\python.exe -m season15.train ppo --init runs\season15\<sesja>\agent.pt --minutes 60
.\.venv\Scripts\python.exe -m season15.evaluate runs\season15\<sesja>\agent.pt --games 200
```

Utworzenie pliku `runs\STOP_TRAINING` kończy trening i zapisuje model. Usuń go przed kolejnym startem.

## Weryfikacja ruchów

`session.VerifiedMatch` sprawdza legalność, skutek zapisany niezależnie od kodu silnika oraz
zgodność z przewidzianym stanem. Po niezgodności partia się zatrzymuje bez ponawiania ruchu.
Stop jest sprawdzany przed ruchem, tuż przed jego wykonaniem i między ruchami botów.

Ocena i walidacja mają osobne zakresy seedów. Przeciwnikami są boty skryptowe, więc wynik nie
mówi o poziomie gry przeciwko ludziom.

## Bot na ekranie

`START_BOT.bat` otwiera lokalny symulator na pełnym ekranie i rozgrywa partie fizyczną myszką, aż do zatrzymania.

- **ESC** zatrzymuje awaryjnie, także w trakcie przeciągania. Drugie naciśnięcie zamyka okno.
  Plik `runs\STOP_BOT` też zatrzymuje.
- **Spacja** wstrzymuje i wznawia. Po utracie fokusu bot czeka, a po 5 zakłóconych gestach sam wchodzi w pauzę.
- Opcje: `START_BOT.bat --speed 2 --games 3 --seed 500`. `--windowed` to zwykłe okno, a `--no-mouse` ukryty przebieg testowy.
- Model: `runs\season15\best_agent.pt` (poza gitem). Dzienniki: `runs\season15_games`.

Gest staje się ruchem dopiero, gdy okno odczyta ze współrzędnych tę samą akcję, którą wybrał model.
Stan gry pochodzi z symulatora, nie z obrazu. Mysz przyjmuje wyłącznie okno tego procesu.
