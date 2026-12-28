# Ciągła diagnostyka prawdziwej Ustawki

Aktualizacja: diagnostyczne propozycje BC niezależne od bramki wykonania
oraz wyniki slotów opisuje [AI_PROPOSALS_PL.md](AI_PROPOSALS_PL.md).

Wersja z 2026-11-01. Nie uruchamiano treningu, nie zmieniano checkpointów,
nie pobierano kart i nie wysyłano kliknięć ani klawiszy do Hearthstone.

## Jedna komenda

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1
```

To maksymalnie 30 minut, także przez przejścia między fazami; bez `--duration`
działa do Ctrl+C. Po starcie masz 5 sekund na przełączenie do aktywnego,
niezasłoniętego okna Hearthstone. Utrata aktywności okna w trybie ciągłym
zapisuje przyczynę i powoduje ponawianie przechwytu, zamiast zakończenia.
`--interval` jest przerwą **po** analizie, nie gwarancją jednej klatki/sekundę.
Analiza OCR trwa kilka sekund. Nie uruchamiaj jednocześnie wielu obserwatorów.

Nowy katalog `runs/first_match/...` zawiera samoodświeżający `panel.html`,
`latest_panel.png`, `latest.json`, raport każdej klatki i `events.jsonl`.
Panel HTML można oglądać na drugim ekranie; przeniesienie innego okna przed
Hearthstone wstrzyma wiarygodny przechwyt. Zamknięcie panelu HTML nie kończy
procesu — zatrzymuje go Ctrl+C lub limit czasu. Po końcu procesu panel
pokazuje ostatnią zapisaną klatkę, nie aktualny ekran.

## Co zmieniono

- Osobny `hs_observer/live_profile.json`, dostosowany do rzeczywistego
  klienta 1920×1080. Starszy profil pozostał dostępny przez `--profile`.
- Białe cyfry złota i pancerza są izolowane od ozdobnego tła, odszumiane
  i sprawdzane w trzech wariantach OCR. Wymagane są co najmniej dwa zgodne
  wyniki z dostateczną pewnością OCR i brak sprzecznego wiarygodnego wyniku.
- Poziom karczmy jest odczytywany z rozłącznych gwiazdek odznaki.
  Nie zgadujemy poziomu na podstawie tury ani liczby kart sklepu.
- `TemporalVision` potwierdza aktualny odczyt HUD dopiero po kolejnych
  zgodnych klatkach. Zmiana wartości/fazy, zasłonięcie lub brak odczytu
  resetuje potwierdzenie. Pamięć trackera może zachować poprzednią wartość
  jako niepewną historyczną, ale nie jako aktualny pewny fakt.
- Skalibrowano wzorce zakupów, walki, wyboru bohatera oraz okna ozdób.
  Nieznana scena pozostaje nieznana. Do zakupów używane są statyczne
  fragmenty ramki/przycisku, a nie animowana twarz karczmarza. Podczas
  walki górny rząd nie jest przekazywany jako sklep; podczas okien wyboru
  portrety i opcje nie są udawanymi stronnikami sklepu.
- Poprawiono ograniczenia szerokości/wysokości konturów ręki: crop jest
  skalowany do szerokości 1059, więc poprzedni limit szerokości odrzucał
  rzeczywistą pojedynczą kartę. Detekcja nadal jest częściowa.
- Szybki profil pomija OCR statystyk kart i jawnie oznacza je jako nieznane.
  Dopasowuje ilustracje z istniejącej bazy; nie potwierdza w ten sposób
  wariantu złotego ani pełnej tożsamości i indeksu slotu.
- Aktywny przycisk Freeze ma lokalny wzorzec wraz z widocznym kosztem 0.
  Potwierdzenie wymaga zgodnego wzorca, bieżącego zielonego obrysu,
  potwierdzonej fazy zakupów i stabilnego kosztu. Sam kolor nie wystarcza.
  Daje to dowód jednej akcji UI, a nie fikcyjną pełną maskę TavernGym.
- Panel podaje potwierdzoną akcję i jej cel niezależnie od rekomendacji
  BC. Nielegalny lub niepotwierdzony argmax sieci nie jest pokazywany jako ruch.
- `recognition_failure` wskazuje nieznane pola/sloty, przyczynę oraz pełną
  klatkę. Nieudane regiony złota/pancerza/poziomu mają osobne pliki
  `*_failure_*.png`. Błędy OCR w trybie ciągłym zapisują klatkę i są pomijane.

## Rzeczywiste wyniki

Zebrano 24 klatki prawdziwego meczu co około 5 sekund. Obejmują zakupy,
wybór ozdoby i walkę. Na tej konkretnej sekwencji wzorce rozpoznały fazę
w 23/24 klatek; jedna klatka okna ozdób została bezpiecznie nieznana.
To pomiar lokalnej kalibracji, nie deklaracja skuteczności na innych motywach,
proporcjach, językach, tooltipach i przyszłych patchach.

Na dwóch różnych kolejnych klatkach zakupów:

- faza zakupów: potwierdzona;
- złoto: **0/9**, potwierdzone po drugiej klatce;
- pancerz: **5**, potwierdzony po drugiej klatce;
- karczma: **4**, potwierdzona po drugiej klatce;
- sklep: 4 wykryte obiekty, nadal bez dowodu pełnego pokrycia i dokładnych slotów;
- plansza: 3 wykryte kontury z 6 widocznych jednostek — **niepełna**;
- ręka: 1 wykryty obiekt, bez potwierdzenia pełnego pokrycia;
- podstawowy legalny ruch: **Freeze (2)**; podgląd celu `(1238.5,176)`
  w pikselach klienta, wewnątrz skalibrowanego regionu Freeze.

Wcześniejsza klatka karczmy 3 miała poprawny odczyt **0/8**. Przejście do
walki usuwa potwierdzenie aktualnego złota i sklepu. Żadnego braku nie
zastąpiono zerem ani pustą potwierdzoną planszą.

Raport dwóch kolejnych klatek:
`runs/first_match/20261101_205252_f7d0aa7e/`.
Uruchomiono również dwuminutową diagnostykę live: **14 klatek**,
`runs/first_match/20261101_205444_3413ea94/`; zakończyła się limitem czasu,
nie po dwóch klatkach. Wszystkie raporty mają `input_sent:false`.

Ten pierwszy dłuższy przebieg ujawnił nowy wariant późnego zamrożonego
sklepu: pierwotnie wszystkie 14 faz były nieznane, mimo 13 potwierdzonych
odczytów złota. Zapisane błędy posłużyły do dodania osobnej lokalnej
kalibracji tego wariantu. Po poprawce rozpoznawane jest 11/14 tych klatek;
trzy pozostają nieznane. Nie dopisujemy brakujących faz z historii.
Na kolejnej parze klatek potwierdzono **0/11 złota**, **karczmę 6** i akcję
UI Freeze. Raport: `runs/first_match/20261101_210120_29a1457a/`.

Końcowa regresja dostępnych modułów: **131 testów OK**
(`runs/live_vision_regression_final_20261101_2100.txt`). Po dodaniu
wariantu późnego sklepu przeszło **16 testów modułu live vision**
(`runs/live_vision_tests_frozen_20261101.txt`), w tym sprawdzenie kolejnej
rzeczywistej klatki niewykorzystanej jako wzorzec.

Ostatni minutowy przebieg live zapisał 8 klatek
(`runs/first_match/20261101_210221_7622b418/`). Klient wrócił już do menu
Ustawki. Ten wariant menu nie dopasował się do wcześniejszego wzorca:
program zgłosił nieznaną fazę i brak złota oraz zablokował ruchy. Nie
przedstawiamy tego przebiegu jako ośmiu rozpoznanych klatek zakupów.
Proces zakończył się limitem czasu i nie działa dalej w tle.

Testy obejmują OCR na rzeczywistych obrazach, fazy, kolejne klatki,
nieznane wartości kontra prawdziwe zero, utratę widoczności, zmianę tury,
brak promocji samego koloru przycisku, cel Freeze oraz ciągłą pracę
i odzyskanie przechwytu po utracie aktywności okna. Trzy stare moduły
pytest nadal wymagają nieobecnej zależności i nie należą do regresji unittest.

## Co nadal blokuje pełną partię

Nie potwierdzamy całej planszy/ręki, indeksów kart i wszystkich slotów.
Nie znamy pełnej maski legalnych ruchów, celów zaklęć ani zgodności wersji
klienta z kontraktem modelu. Istniejąca bramka BC może więc blokować
rekomendację mimo osobno potwierdzonego przycisku Freeze. Zamrożenie jest
zweryfikowaną podstawową akcją UI, a nie dowodem gotowości autonomicznej gry.
Program nadal nie przesyła wejścia; do pierwszej autonomicznej partii
potrzebne są dalsze sprawdzenia percepcji i mapowania akcji.
