# HSBOT

> **Aktualna wersja: sezon 15 (37.2.2).** Agent dla lokalnego symulatora, z pełnoekranowym oknem
> i plikiem `START_BOT.bat`. Opis modelu, danych wejściowych, sterowania i uruchomienia:
> [season15/README.md](season15/README.md). Reszta tego pliku dotyczy starszego agenta BC+GRU dla 36.6.3.

Agent BC+GRU do lokalnych rozgrywek w TavernGym. Projekt bazuje na
[AutoTavern](https://github.com/MCG-NJU/AutoTavern). Model ocenia 245 akcji,
a symulator sprawdza ich legalność i rozstrzyga walki.

## Start w Windows PowerShell

Do kompilacji rozszerzenia TavernGym potrzebujesz Pythona 3.13, Rust z rustup
i narzędzi kompilacji MSVC. Uruchom w katalogu repozytorium.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . torch opencv-python pytesseract mss
.\.venv\Scripts\python.exe .\autonomous_demo.py --gym --seed 1701
```

Ta komenda rozgrywa partię w DRY_RUN. Model znajduje się w
`runs/partial_agent/20261101_184721_b0395294/student.pt`.
Do testu z fizycznym kursorem wyłącznie we własnym oknie AutoTavern użyj
`--gym --sendinput --seed 1701`. Zatrzymanie działa przez Escape lub plik
`runs/STOP_AUTONOMOUS_DEMO`. Hearthstone nie jest wymagany.

Obserwator obrazu jest osobnym trybem diagnostycznym. Pełne testy wizyjne
wymagają lokalnych zrzutów, sesji, katalogu grafik i OCR. Te dane oraz
pozostałe modele są pominięte w repozytorium.

### Odtworzenie sesji i regresje na Windows

W przygotowanej lokalnej kopii z katalogiem kart i zrzutami uruchom z PowerShella:

```powershell
.\.venv\Scripts\python.exe .\first_hs_match.py --mode diagnostic --images vision_data\diagnostic_hero_selection_20261101.png runs\hero_diagnostic_1793561609585\selection.png vision_data\live_shopping_t4_20261101.png vision_data\live_shopping_t4_next_20261101.png vision_data\live_frozen_shop_20261101.png vision_data\live_frozen_shop_next_20261101.png --output-root runs\audit_replay
.\.venv\Scripts\python.exe -m pytest -q --require-local-fixtures tests
```

Odtwarzacz zapisuje raport JSON dla każdej klatki w nowym katalogu sesji. Pole
`timings_seconds` podaje czas etapów w sekundach, a `frame_age_seconds` wiek obrazu
przy sprawdzeniu planu. Limit świeżości dla wykonawcy wynosi 7 s.
Do uruchomienia regresji zainstaluj zależności przez
`.\.venv\Scripts\python.exe -m pip install -e ".[test]"` i udostępnij Tesseract z językiem polskim.
[Wyniki audytu i ograniczenia](docs/AUDYT_HSBOT.md).

## Eksperymentalna integracja wejścia live (Windows)

Domyślna diagnostyka i tryb lokalnego TavernGym pozostają bez zmian.
Flaga `--live-input` włącza osobnego wykonawcę widocznego okna klienta.
Właściciel konta odpowiada za zgodność z zasadami gry; automatyzacja
oficjalnego klienta bez autoryzacji może skutkować blokadą konta.

```powershell
.\.venv\Scripts\python.exe .\first_hs_match.py --live-input --continuous --delay 8 --stop-file runs/STOP_LIVE
```

Po wystartowaniu skryptu przejdź do aktywnego okna Hearthstone. Jeżeli
plik `runs/STOP_LIVE` istnieje ze starszej sesji, usuń go **przed** startem
kolejnej. Zatrzymanie: Ctrl+C, utworzenie pliku STOP, utrata aktywnego
okna przy kontroli przed wejściem, Escape podczas gestu lub brak
potwierdzenia jego skutku. Nie kieruje wejścia do niewidocznego okna.
Nie zmienia konfiguracji klienta i nie modyfikuje pamięci gry.

Wykonawca korzysta z istniejącego pełnego rankingu BC+GRU oraz niezależnie
potwierdzonych planów Buy/Play/Sell/Freeze. Dla Refresh/Upgrade i wyborów
wymagany jest dotychczasowy pełny kontrakt i zgodny bieżący kontrakt UI.
`wait` nie wysyła kliknięcia. Archiwalne obrazy, tryb ręczny, atrapy,
shadow-cycle i Duety nie mogą aktywować wejścia. Po wysłaniu polecenia
następne wejście wymaga potwierdzonego skutku; po 15 sekundach bez takiego
dowodu sesja zatrzymuje się. Nie ponawia niepewnego gestu.
Po potwierdzonym przełączeniu zamrożenia kolejne przełączenie jest
zablokowane do zaobserwowania walki. Jeśli obserwator pominie walkę,
blokada pozostanie aktywna. Wybór czekania przez model nie uruchamia
zastępczego kliknięcia. Utrata obrazu okna kończy sesję live.

W katalogu sesji `runs/first_match/` znajdują się `events.jsonl`,
`latest.json` i `summary.json` (pole `live_execution`). Rozróżniają próbę
wysłania, wysłanie i zweryfikowany efekt. Zapis planu diagnostycznego
sam w sobie nie jest wysłaniem wejścia.

**Status:** integracja eksperymentalna, testowana jednostkowo na
atrapach transportu. Nie potwierdzono autonomicznej rozgrywki w
oficjalnym kliencie. Stare klatki (>7 s), nieznane sloty/interakcje, brak
geometrii lub dowodu skutku nadal blokują ruch. W szczególności nie
poprawiono w tej zmianie czasu analizy obrazu ani brakujących danych OCR.
Historyczne raporty w `docs/` dokumentują poprzedni stan diagnostyczny.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_mouse_controller.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_live_execution.py
```

## Automated tests and local recordings

GitHub Actions runs Rust and Python tests on a clean checkout, installs Tesseract OCR,
and reports skipped integration tests with their missing prerequisites.
Private recordings, screenshots, artwork indexes and checkpoints are intentionally
excluded by .gitignore. Tests requiring them are listed in
`tests/local_fixture_requirements.json` and run when the corresponding files exist.
No failed test is silently converted into a pass.

To require all local prerequisites (for a full integration regression on a machine
with the recordings and checkpoints), run `python -m pytest -q -rs --require-local-fixtures`.
A missing prerequisite fails that strict run. Tesseract is resolved from PATH,
`TESSERACT_CMD`, or the existing Windows installation.

## Dokumentacja źródłowa AutoTavern

<a name="top"></a>

<p align="center">
  <img src="docs/assets/autotavern-banner.png" alt="AutoTavern: fantasy tavern, tactical battlefield and AI decision trees" width="100%">
</p>

<h3 align="center">TavernGym &amp; TavernBench</h3>

<p align="center">
  A fast simulator and a decision benchmark for Hearthstone Battlegrounds.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-cb963e?style=flat-square" alt="License: MIT"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3572a5?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.10 or newer"></a>
  <a href="rust-toolchain.toml"><img src="https://img.shields.io/badge/Rust-1.98-995c3c?style=flat-square&amp;logo=rust&amp;logoColor=white" alt="Rust 1.98"></a>
  <a href="tavernbench/data"><img src="https://img.shields.io/badge/TavernBench-960_tasks-237f89?style=flat-square" alt="TavernBench: 960 tasks"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#taverngym">TavernGym</a> ·
  <a href="#tavernbench">TavernBench</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#citation">Citation</a>
</p>

## Overview

AutoTavern brings the decisions of Battlegrounds into a reproducible environment for AI
research: simulate complete games, connect a learning algorithm, or evaluate a model's
judgment against a fixed set of tasks.

| [TavernGym](docs/TAVERNGYM.md) | [TavernBench](docs/TAVERNBENCH.md) |
| :--- | :--- |
| A deterministic simulator for complete eight-player games. | A benchmark for reasoning about game decisions and rules. |
| 978 game objects from patch 36.6.3, with [content coverage](docs/CONTENT.md). | 960 tasks in 40 scenarios across eight categories. |
| Rust engine, Python bindings, single-seat and batched environments. | Prompts, labels, saved states, model answers, scoring and tool-use evaluation. |

This is the code and data release for *Build, Don't Play: Self-Improving LLM Research Agents
Develop a Hearthstone Battlegrounds AI That Rivals Top Players*, by Changlian Ma and Limin
Wang, Nanjing University and Shanghai AI Laboratory.

The release includes TavernGym and TavernBench. The trained TavernAgent, its weights and
training code, and the benchmark item generators are not included.

## Quick start

```bash
git clone https://github.com/MCG-NJU/AutoTavern.git
cd AutoTavern
```

### Run a game

Install with Python 3.10 or newer and a [Rust toolchain](https://rustup.rs). The version in
[`rust-toolchain.toml`](rust-toolchain.toml) is installed automatically by rustup.

```bash
pip install .
```

```python
import taverngym

game = taverngym.Game(seed=1)
while not game.is_over():
    for seat in range(game.num_players):
        if game.needs_action(seat):
            game.step(seat, game.bot_action(seat))

print(list(game.placements()))
```

This plays a full eight-player game with the included scripted bots. Replace a bot's action
with your own legal action to control a seat.

### Score the released answers

From the repository root:

```bash
cd tavernbench
python -m tavernbench.report --set data/eval --runs results/eval \
    --systems tavernagent,gpt-6-astra,claude-opus-5.5,jev
```

This scores released answers against the labels. It needs only Python's standard library: no
simulator build, model access or API key is required.

## TavernGym

TavernGym reproduces solo Battlegrounds for client **36.6.3.253932**, server rules **36.6.3**.
It exposes the player-visible state, an exact legal action mask, and seeded save and restore.

| Interface | Use it for |
| :--- | :--- |
| `Game` | Drive any seat, inspect a game, or branch from a saved state. |
| `BattlegroundsEnv` | Connect one learning seat against seven scripted bots. |
| `BatchEnv` | Step many games together, with any set of controlled seats, including self-play. |

The learning interface provides 245 discrete actions, 3,227 numeric features and 124 card
indices per observation. Rules and lobby settings can be configured explicitly.

[Environment guide](docs/TAVERNGYM.md) · [Architecture](docs/ARCHITECTURE.md) ·
[Implemented cards](docs/CONTENT.md) · [Timewarp rules](docs/TIMEWARP.md)

## TavernBench

TavernBench tests combat predictions, warband arrangements, target choices and turn plans
with a shared prompt format and common scoring code.

| Category | Examples |
| :--- | :--- |
| Combat | Predict outcomes, damage and lethal risk. |
| Positioning | Arrange a warband against shields, cleave and deathrattles. |
| Ordering | Sequence plays, spells and triggers. |
| Targets | Choose a spell, Hero Power or minion target. |
| Selection | Choose a hero, trinket, discovery or play. |
| Strategy | Choose a turn plan: upgrade, buy, refresh or save the Gold. |
| Economy | Reason about Gold, purchases and upgrade costs. |
| Rule execution | Apply game rules to concrete actions. |

The **368-task evaluation set** is released alongside all **960 tasks**. Saved simulator
states cover the 30 play scenarios; the ten rule-execution scenarios need no state. The
released answers include TavernAgent, ten language models, Jev, and five tool-use runs.

To evaluate your own model, install the optional runners from the repository root:

```bash
pip install ".[bench]"
```

[Benchmark guide](docs/TAVERNBENCH.md) · [Task data](tavernbench/data) ·
[Released answers](tavernbench/results) · [Scoring code](tavernbench/tavernbench/score.py)

## Documentation

| Guide | Contents |
| :--- | :--- |
| [TavernGym](docs/TAVERNGYM.md) | Game APIs, batched environments, observations, actions, configuration and speed. |
| [TavernBench](docs/TAVERNBENCH.md) | Dataset layout, labels, scoring, model runners, tool use and reproduction notes. |
| [Architecture](docs/ARCHITECTURE.md) | Engine structure, interfaces and how the components fit together. |
| [Content coverage](docs/CONTENT.md) | Implemented minions, heroes, spells, trinkets and other game objects. |
| [Timewarp](docs/TIMEWARP.md) | The Timewarped Tavern (off by default in 36.6.3; two heroes still visit it). |

For development, run `pip install -e ".[test]"` and `pytest`. The Rust crate also works on its
own with `cargo test --release`.

## Citation

If you use TavernGym or TavernBench in your research, please cite:

```bibtex
@misc{ma2026build,
  title  = {Build, Don't Play: Self-Improving {LLM} Research Agents Develop a Hearthstone
            Battlegrounds {AI} That Rivals Top Players},
  author = {Ma, Changlian and Wang, Limin},
  year   = {2026},
  url    = {https://github.com/MCG-NJU/AutoTavern}
}
```

## License

Code, documentation and the TavernBench tasks, labels, states and results are released under
the [MIT License](LICENSE). Third-party game content retains its original rights; see
[NOTICE](NOTICE).

This is an independent, non-commercial research project, unaffiliated with Blizzard
Entertainment. Hearthstone and Hearthstone Battlegrounds are Blizzard trademarks. No game
client files or official game artwork are distributed, and TavernGym does not connect to
Blizzard's services. The AutoTavern banner and emblem are original generated illustrations.

<p align="center">
  <a href="#top"><img src="docs/assets/autotavern-emblem.png" alt="AutoTavern emblem" width="76"></a>
  <br>
  <a href="#top">Back to the tavern</a>
</p>



## Odtworzenie decyzji i wyboru bohatera

Uruchom w PowerShell z katalogu `HSBOT - Test`. Pierwsza komenda rozgrywa pełny mecz BC+GRU w lokalnym TavernGym. Druga sprawdza kontrolowany scenariusz ośmiu ruchów. Trzecia odtwarza dwie obserwacje wyboru bohatera i cztery obserwacje sklepu. Wszystkie działają przy zamkniętym Hearthstone.

```powershell
.\.venv\Scripts\python.exe autonomous_demo.py --gym --seed 1702
.\.venv\Scripts\python.exe autonomous_demo.py --headless
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --offline-ui-plans --images vision_data\diagnostic_hero_selection_20261101.png runs\hero_diagnostic_1793561609585\selection.png vision_data\live_shopping_t4_20261101.png vision_data\live_shopping_t4_next_20261101.png vision_data\live_frozen_shop_20261101.png vision_data\live_frozen_shop_next_20261101.png --output-root runs\agent_case_final
.\.venv\Scripts\python.exe -m pytest -q --require-local-fixtures --tb=short tests
```

W plikach `frame_*_report.json` pole `offline_decision.alternatives` zawiera potwierdzone plany obrazu i dopuszczalne oczekiwanie w kolejności rankingu modelu. `only_wait_confirmed` oznacza brak aktywnego planu. `wait_outranks_available_plan` oznacza, że model wyżej ocenił czekanie.

Wybór portretu i potwierdzenie przycisku mają osobne wyniki `hero_option_plan` i `hero_accept_plan`. Do potwierdzenia zaznaczenia profil potrzebuje zweryfikowanego zrzutu aktywnego przycisku w `hero_accept_references`, indeksu fizycznego portretu `selected_slot` (0–3) oraz `selection_marker_xywh`. To ostatnie pole opisuje fragment zaznaczonej ramki w lokalnych współrzędnych portretu. Obserwator porównuje ten region ze wszystkimi czterema portretami i wymaga jednego zaznaczenia. Profil bez zweryfikowanej referencji pozostawia akceptację niepotwierdzoną. Po zatwierdzeniu kontroler czeka na zgodny portret w HUD zakupów.

Jeśli obraz wygaśnie podczas zapisu dziennika przed wysłaniem gestu, kontroler odrzuca ten plan i ponownie obserwuje ekran. Po wysłaniu gestu brak potwierdzenia skutku w wyznaczonym czasie zatrzymuje wykonawcę.
