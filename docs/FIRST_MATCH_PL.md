# Pierwsza partia z ręcznym wykonaniem ruchów

Aktualizacja: domyślny start jest teraz diagnostyczny, bez pytań i bez
kliknięć. Integrację opisuje [DIAGNOSTIC_EXECUTION_PL.md](DIAGNOSTIC_EXECUTION_PL.md).
Poniżej zachowano instrukcję starszego trybu ręcznego.

`first_hs_match.py` łączy obecny obserwator, Game State Tracker i istniejący
student BC + GRU `runs/partial_agent/20261101_184721_b0395294/student.pt`.
Nie trenuje, nie pobiera bazy, nie zmienia modeli, nie uruchamia gry.

## Zasady i tryb testowy

Nie wskazano konkretnego trybu testowego ani zgody Blizzarda na automatyzację.
[Oficjalna EULA](https://www.blizzard.com/en-us/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement)
(sprawdzona 2026-11-01, ograniczenia licencji, bots) zabrania programów do
automatycznego sterowania bez wyraźnej autoryzacji. Nie uznajemy prywatnego
lobby ani nazwy „testowy” za taką zgodę. Program ma wyłącznie przechwyt ekranu
i obsługę terminala. Nie implementuje klikania, klawiszy ani dostępu do procesu.
To ustalenie nie jest zapewnieniem, że Blizzard zatwierdził ten asystent.

## Start

W katalogu projektu:

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode manual
```

1. Samodzielnie uruchom Hearthstone i rozpocznij Ustawkę. Domyślny profil
   wymaga pełnego, nieprzyciętego obszaru klienta w proporcji 16:9, najlepiej
   1920×1080. Inny układ wymaga istniejącego zgodnego profilu przez `--profile`.
2. Enter w terminalu rozpoczyna pięciosekundowe odliczanie. Przełącz się na
   widoczne aktywne okno Hearthstone. Po pobraniu klatki wróć do terminala.
   Program nie aktywuje okna sam. Nie zakrywaj go innymi oknami podczas przechwytu.
3. Przeczytaj stan i sprawdź grę. Wpisz indeksy **obecnie legalnych** ruchów,
   np. `0,1,8`. To tylko przykład; nie jest uniwersalnie legalną listą.
   Wszystkie sloty liczone od zera, od lewej. Pełne nazwy są w `actions.json`
   nowego katalogu sesji. Musisz sprawdzić koszty, pełną rękę/planszę,
   oczekujący wybór, dostępność przycisków i znaczenie każdego slotu.
4. Program wyświetli znaczenie każdego wpisanego indeksu. Dopiero `TAK`
   potwierdza legalność oraz zgodność slotów na niezmienionym ekranie.
   Model szereguje tylko ten podzbiór. Nie przedstawiamy go jako pełnej maski.
   Potwierdzenie jest jednorazowe, związane z numerem i hashem klatki,
   wygasa po 20 sekundach od wyświetlenia listy ruchów.
5. Samodzielnie wykonaj sugerowany ruch, jeśli nadal jest możliwy. Wpisz
   `wykonano` lub `odrzucono`. Każdy kolejny ruch wymaga nowej klatki.
   `EndTurn` oznacza tu poczekanie do końca zakupów, bez klikania licznika.
   Dodatkowe cele zaklęć, mocy i okrzyków wybierasz ręcznie; ten prototyp
   nie rekomenduje oddzielnie takich celów. Nie wpisuj ich jako zwykłych
   `Choose`, dopóki rzeczywisty wybór nie odpowiada semantyce symulatora.
6. Podczas walki nie potwierdzaj ruchów. Poczekaj i pobierz następną klatkę.
   Po zakończeniu meczu wpisz `koniec 8` (właściwe miejsce 1..8).
   `q` lub Ctrl+C kończy sesję bez deklarowania ukończenia meczu.

Pusta lista oznacza brak dowodu legalności, więc rekomendacja pozostaje
zablokowana. Konflikt trackera, potwierdzona niezgodność wersji lub znany
zakaz ruchu również blokują wybór. Nieznana wersja pozostaje nieznana:
w trybie ręcznym dowodem jest wyłącznie bieżąca kontrola legalności i
semantyki konkretnego ruchu przez użytkownika, nie założenie zgodności patchy.
Model otrzymuje istniejący format częściowy z maskami braków, nie stary
wektor 3227 cech. Nie dopisujemy wymyślonych kart ani historii.

## Test bez gry

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --smoke-test
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_first_hs_match.py
```

Smoke test używa `vision_data/hearthstone_screen.png` i **syntetycznych**
potwierdzeń operatora. Nie potwierdza legalności w aktualnym kliencie.
Przykład interaktywny offline: `--image vision_data/hearthstone_screen.png`.

## Rzeczywista weryfikacja

Przeszło 8 nowych testów: ograniczenie wyboru do potwierdzonego podzbioru,
odrzucenie wygasłego/innego/użytego potwierdzenia, walka, konflikt, wersja,
walidacja indeksów, rzeczywiste wnioskowanie studenta z brakami, odrębne
dzienniki oraz pełna ścieżka screenshot → OCR → tracker → BC → potwierdzenie
operatora → decyzja → zapis panelu. Test integracyjny nie przechwytuje klienta.

Szerokie `unittest discover -s tests -p test_*.py` wykonało 94 testy poprawnie;
3 moduły starszych testów (`test_batch`, `test_debug`, `test_rules`) nie mogły
się zaimportować z powodu brakującego `pytest`. Nie instalowano zależności.
Pełny zapis: `runs/first_match_regression_20261101_1931.txt`.

Uruchomienie CLI offline zapisano w
`runs/first_match/20261101_193020_ec046ed9/`. Rozpoznano złoto 3/3, HP 30,
pancerz 16 i karczmę 1. Nazwy czterech kart są niepewne, 39 tokenów kart
pozostaje nieznanych. Bez dowodu operatora wybór jest zablokowany. Po
syntetycznym potwierdzeniu `[0,1]` model wybrał `0 EndTurn`; ruch odrzucono
w teście. Nie rozegrano prawdziwej partii.

## Zapis i pozostałe blokady

Każdy start tworzy nowy katalog `runs/first_match/`: `events.jsonl` z pełnymi
obserwacjami, potwierdzeniami, decyzjami, błędami i wynikiem zgłoszonym przez
operatora; oryginalne klatki; raport i panel dla każdej klatki; panel decyzji.
Zapis wykonania oraz miejsca jest deklaracją człowieka, nie automatyczną
weryfikacją przebiegu gry. Nie łączymy oddzielnych meczów w jednej sesji.

Do pierwszej rzeczywistej partii potrzebny jest człowiek przy kliencie,
zgodny profil przechwytu i ręczne potwierdzanie legalnych ruchów/slotów oraz
wykonywanie wszystkich akcji. Obserwator nie ustala pewnie całej ręki,
wariantów kart, celów i dostępności akcji; to nadal ogranicza samodzielność.
Nie jest potrzebny kompletny dawny stan PPO. Brak zgody na automatyczne
sterowanie blokuje autonomiczną partię; nie blokuje technicznego działania
tego ręcznego prototypu. Jakość modelu nie była poprawiana.
