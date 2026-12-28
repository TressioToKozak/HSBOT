# Integracja diagnostyczna obserwatora z wykonawcą

Aktualny tryb ciągły, poprawki HUD i wyniki rzeczywistych zakupów/walki są
opisane w [CONTINUOUS_VISION_PL.md](CONTINUOUS_VISION_PL.md). Domyślny profil
diagnostyczny to teraz `live_profile.json`; poniższy raport opisuje poprzedni etap.

Wersja z 2026-11-01. Bez treningu, nowych modeli, pobierania kart i kliknięć
w Hearthstone. Istniejące checkpointy zachowały SHA-256:

- PPO: `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`
- BC+GRU: `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`

## Uruchomienie

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --frames 10
```

Domyślny tryb to teraz `diagnostic`, pojedyncza klatka. W ciągu pięciu sekund
po starcie przełącz na aktywne, niezasłonięte okno Hearthstone. Program nie
przesyła myszy ani klawiatury. Ctrl+C zatrzymuje diagnostykę.
`--mode manual` zachowuje wcześniejszy asystent ręczny. Nie dodano trybu
wysyłającego kliknięcia ani pozornej flagi wykonania na żywo.

```powershell
# Odtwarzanie zapisanych klatek z pamięcią jednej sesji
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --images vision_data/hearthstone_screen.png vision_data/hearthstone_screen.png

# Klatka z metadanymi położenia i logicznej skali okna
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --image runs/live_diagnostic_1793560799198/menu.png --window-metadata runs/live_diagnostic_1793560799198/window.json
```

Zapis trafia do nowego katalogu `runs/first_match/`. Są tam `events.jsonl`,
klatki, raporty JSON oraz panele PNG z ramkami obiektów. Terminal i panel
pokazują nazwy kart, indeksy slotów/statusy, środki obiektów, kalibrację,
rekomendację, przewidywany cel oraz powody blokady. Brak akcji oznacza brak
celu; nie pokazujemy nielegalnego argmax jako propozycji modelu.

## Połączenie komponentów

Obraz → `Observer` → `reconstruct` → `GameStateTracker` → BC+GRU →
`prepare_diagnostic` → konstruktor istniejącego `ActionTransaction`.
Diagnostyka wywołuje rzeczywistą bramkę wykonawcy, ale **nie wywołuje `issue`**
i nie ładuje transportu myszy. Status `would_execute` oznacza wyłącznie, że
plan przeszedł kontrole; nigdy nie oznacza wysłania wejścia ani sukcesu ruchu.
Testy blokują `issue`, żeby wykryć przypadkowe wysyłanie wejścia.

`hs_observer/diagnostic_execution.py` przelicza bbox z kanonicznych obszarów
detektora (także rękę o szerokości kanonicznej 1059, inną niż jej crop 680)
na piksele klienta i logiczne współrzędne ekranu. Uwzględnia rozdzielczość,
położenie oraz różnicę skali logicznej/pikselowej. Niezgodne proporcje,
nieprawidłowe bbox i powtórzone indeksy blokują geometrię. Brak metadanych
położenia nie jest zastępowany `(0,0)`; pozostaje `null`.

Kolejność widocznych konturów nie jest indeksem slotu. Potwierdzony indeks
wymaga osobnego faktu `slot` oraz potwierdzenia obecności. Geometria jest
sprawdzana względem właściwej strefy, a legalność ponownie przez
`visible_actions`; sam napis `ready` w rekomendacji nie wystarcza.
Kupno ma podgląd przeciągnięcia ze sklepu do obszaru ręki. Przyciski mają
podgląd środka regionu z profilu. Sprzedaż, pozycje zagrania i wybory wymagają
dodatkowej kalibracji; nie wpisano przybliżonych punktów jako potwierdzonych.
Poprawna transformacja skali nie dowodzi zgodności całego układu interfejsu.

## Faktycznie wykonane sprawdzenia

- Odczytano okno uruchomionego klienta oraz wykonano przechwyt MSS z programu.
  Rozdzielczość 1920×1080, początek `(0,0)`, skala 1:1. Bez wejścia do meczu.
- Wykryto fałszywe kandydatury kart w ilustracji menu. Dodano nowy lokalny
  wzorzec menu i dwa statyczne regiony odniesienia: nagłówek i napis
  „Klasyfikacja”. Animowany przycisk „Graj” nie jest punktem odniesienia.
  Dwa różne rzeczywiste zrzuty potwierdzają blokadę menu; odrzucone kontury
  są zachowane w surowej diagnostyce, nie trafiają jako karty do modelu.
- Odtworzono dwie zapisane klatki zakupów z rzeczywistym OCR i BC+GRU.
  Historia sieci wzrosła z 1 do 2; wykryto cztery rodziny kart: Glim Guardian,
  Razorfen Geomancer, Glim Guardian, Fortify. Ich sloty nadal są nieznane,
  więc nie wydano ruchu ani nie potwierdzono pełnego składu sklepu.
- Przeszło 115 testów unittest, w tym 11 nowych testów kalibracji i diagnostyki.
  Trzy stare moduły wymagające nieobecnego pytest (`test_batch`, `test_debug`,
  `test_rules`) jawnie wyłączono z tego przebiegu. Po zmianie statycznych
  regionów menu ponownie przeszło wszystkich 11 testów diagnostyki.

Raporty: `runs/diagnostic_regression_20261101_2027.txt`,
`runs/diagnostic_tests_20261101_2030.txt`.
Sekwencja zakupów: `runs/first_match/20261101_202615_b28c97d2/`.
Pierwszy przechwyt live: `runs/first_match/20261101_202736_b458e79b/` —
ujawnił animację błędnego punktu odniesienia, następnie poprawionego.

## Co pozostaje

Sprawdzenie rzeczywistego wyboru bohatera: zapis
`runs/hero_diagnostic_1793561609585/`. Detektor początkowo błędnie traktował
portret Yogg-Sarona jako sklep. Dodano lokalny wzorzec statycznego nagłówka
wyboru oraz blokadę interpretowania portretów, HUD i przycisków jako fazy
zakupów. Rozpoznana faza to `hero_selection`; rekomendacja pozostaje
zablokowana z dokładnym powodem: brak potwierdzonych opcji, blokad i
mapowania `Choose` na sloty klienta. Po tej zmianie przeszło 12 testów
diagnostyki. Nie wykonano wyboru ani kliknięć. Pierwszy poprawiony raport:
`runs/first_match/20261101_203449_09dae0fe/`.

Integracja diagnostyczna działa. Nie jest to autonomiczny klient:
nie uruchomiono meczu i nie przetestowano kliknięć. Potrzebne są potwierdzone
sloty i warunki legalności na rzeczywistej planszy oraz geometria sprzedaży,
zagrywania, wyborów i celowania. Transport `sky_mouse.mjs` pozostaje oddzielny;
obecny tryb świadomie testuje jego bramkę bez wysyłania wejścia.
