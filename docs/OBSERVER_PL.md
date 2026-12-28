# Obserwator Hearthstone — pierwsza wersja

Najnowsza warstwa rekonstrukcji, porównania legalności i połączenia z PPO:
[BRIDGE_PL.md](BRIDGE_PL.md). Zawiera też rozróżnienie wyników automatycznych
od jawnej kontroli jednej zapisanej klatki.

Aktualizacja: podłączono pobraną bazę wyłącznie Battlegrounds i dopasowanie
rodzin kart po ilustracjach. Aktualny opis źródeł, synchronizacji i wyników:
[BG_DATA_PL.md](BG_DATA_PL.md). Poniższy opis pierwszej wersji dokumentuje
również jej wcześniejsze ograniczenia; dokładny wariant karty nadal jest nieznany.

Uruchamiaj z katalogu AutoTavern, w istniejącym `.venv`. Nie wymaga pytest.

## Panel na zapisanym screenshotcie

```powershell
.\.venv\Scripts\python.exe observe_hearthstone.py --image vision_data/hearthstone_screen.png
```

Raport JSON i panel PNG zamiast okna (każde uruchomienie tworzy nowy katalog):

```powershell
.\.venv\Scripts\python.exe observe_hearthstone.py --image vision_data/hearthstone_screen.png --headless --check-model
```

`--check-model` sprawdza rekomendację na osobnym stanie symulatora. Ta akcja
nie jest rekomendacją dla screenshotu i nigdy nie jest przenoszona do panelu gry.

## Panel na żywo

```powershell
.\.venv\Scripts\python.exe observe_hearthstone.py --live
```

Po uruchomieniu przełącz się do Hearthstone. Program przechwytuje wyłącznie
widoczny obszar klienta aktywnego okna o tytule zawierającym Hearthstone.
Nie czyta pamięci procesu, nie wysyła kliknięć ani klawiszy. Po utracie aktywności
okna usuwa poprzednią klatkę i rekomendację z panelu. Zamknięcie panelu kończy
pętlę. Do wygodnego podglądu przyda się drugi monitor albo tryb okienkowy.

`--headless --live` wykonuje tylko jedną próbę. Gdy okno jest nieaktywne,
zapisuje raport błędu i kończy się kodem 1. OCR trwa kilka–kilkanaście sekund
na klatkę; `--interval 2` oznacza przerwę po przetworzeniu, nie 2 klatki/s.

## Co rzeczywiście działa i co jest prototypem

- Odczyt obrazów, kontrola geometrii 16:9, przechwytywanie okna przez MSS.
  Przechwytywanie live sprawdzono na ścieżce odmowy przy nieaktywnym oknie;
  nie potwierdzono jeszcze odczytu klatki z aktywnej rozgrywki.
- OCR zdrowia i pancerza: zgodne warianty z kontrolą formatu i pewności OCR.
  To nie jest skalibrowane prawdopodobieństwo poprawności.
- Złoto: OCR oraz osiem istniejących wzorców ze ścisłym progiem odrzucenia.
  Regresja na tych samych wzorcach nie mierzy generalizacji.
- Karczma: wzorzec odznaki poziomu 1 z istniejącej klatki. Brakuje wzorców 2–6.
  Zastosowano odznakę poziomu, nie koszt ulepszenia.
- Faza zakupów: wzorzec fragmentu Boba i przycisków z zapisanej klatki.
  Wybór bohatera, walka i koniec: reguły słów OCR, wyłącznie status `candidate`.
  Brakuje niezależnych screenshotów tych faz i testów ich pełnego rozpoznawania.
- Sklep: kandydaci obiektów na podstawie odznak, obejmują również zaklęcia.
  Na klatce referencyjnej znaleziono 4 obiekty. Plansza: eksperymentalne
  kontury koloru. Brak konturów nigdy nie oznacza potwierdzonej pustej planszy.
- Statystyki kart: przygotowany OCR kandydatów; obecne odczyty pozostają
  nieznane. Nie zastępujemy ich bazowymi statystykami z katalogu.
- Identyfikacja kart: opcjonalne jawnie oznaczone wzorce, weryfikacja ID
  w lokalnym katalogu. Brak dostarczonych oznaczonych wzorców kart oznacza
  nieznane identyfikatory. Nie identyfikujemy kart po samych statystykach.

Profil `hs_observer/profile.json` jest oddzielny od istniejącego regions.json.
Współrzędne odnoszą się do klienta 1920×1080 i są skalowane dla 16:9.
Inna proporcja jest odrzucana, a inny układ UI wymaga nowej kalibracji.
Obrazy ze starej kalibracji monitora mogą wymagać przycięcia do obszaru klienta.

Można dodać `card_references` do własnej kopii profilu (wybieranej przez
`--profile`). Każdy wpis wymaga prawdziwego `card_id`, `verified: true`, `image`
(ścieżka względem projektu) i opcjonalnego `rect: [x,y,width,height]` względem
pełnej klatki 1920×1080. Wzorzec powinien odpowiadać całemu wycinkowi kandydata.
Nie dodawaj przykładowych identyfikatorów do rzeczywistych obrazów.

## Dlaczego PPO czasem nie proponuje ruchu

Istniejący PPO nie był trenowany na niepełnych obserwacjach. Adapter mapuje
potwierdzone złoto, zdrowie, pancerz, poziom i flagi fazy pod indeksy sprawdzone
w `crates/taverngym/src/obs.rs`. Pozostałe cechy to NaN, karty to -1,
a maska akcji to None. Nieznana karta nie jest pustym slotem.

Model dostaje dane dopiero po uzyskaniu pełnej obserwacji i legalnej maski.
Na referencyjnej klatce znanych jest 6 z 3227 cech, 0 z 124 slotów kart,
nie znamy legalnej maski — rekomendacja jest zablokowana. To ograniczenie
obecnego połączenia vision→PPO, nie błąd wczytywania checkpointu.

Checkpoint best ładuje się ściśle; dołączone metadane i normalizacja pochodzą
z lokalnego nauczyciela v2. Starszy format nauczyciela wymaga pickle:
korzystaj wyłącznie z zaufanych lokalnych plików.

## Testy i wyniki

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_observer_*.py' -v
```

16 testów przeszło: geometria i zapisany obraz, odrzucanie nieznanych wzorców,
sprzeczny OCR, adapter i blokada brakujących danych, regresja znanej klatki,
osiem wzorców złota, reguły faz, walidacja referencji kart, rzeczywisty model
i legalna akcja z symulatora, render panelu. Osobno uruchomiono i automatycznie
zamknięto okno Tkinter bez błędu.

Na zapisanej klatce: 3/3 złota, 30 zdrowia, 16 pancerza, poziom 1,
zakupy, 4 kandydatów obiektów sklepu. Test modelu: legalne `Choose(1)`
na początkowym stanie osobnego symulatora. Nie odtwarza to stanu prawdziwej gry.

`gold_ocr_v3.py` nie znaleziono w projekcie w momencie implementacji.
Stare moduły pozostawiono nietknięte; mogą zawierać nadpisujące zapisy,
dlatego używaj nowego punktu wejścia `observe_hearthstone.py`.

Nie uruchamiano treningu, nie zmieniano modeli ani istniejących NPZ i zdjęć.
Następny krok: niezależne klatki z aktywnej gry i kalibracja odczytów oraz
wzorców kart, zanim możliwa będzie wiarygodna maska legalnych ruchów.
