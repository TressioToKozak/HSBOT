# Dynamiczne sloty zamiast hashy screenshotów

2026-11-01. Nie uruchamiano treningu, nowych modeli, pobierania kart ani
automatycznego wejścia do klienta. Checkpointy pozostają bez zmian.

## Uruchomienie

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1
```

Domyślnie działa teraz `DynamicSlots`, a nie `SlotReviews`. Historyczny
`--slot-reviews` jest opcjonalnym trybem wyłącznie offline. Nowy mechanizm
nie ładuje czterech ręcznych adnotacji i nie porównuje hashy obrazów.
Panel i `latest.json` pokazują `dynamic_slots`, współrzędne zajętych
obiektów, statusy pozycji i zajętości, puste indeksy logiczne oraz propozycje
BC. Pusty logiczny slot nie otrzymuje wymyślonego prostokąta karty.

## Mechanizm

`hs_observer/dynamic_slots.py` oddziela geometrię od tożsamości:

- Sklep: bieżące odznaki poziomu są niezależnymi kotwicami. Potwierdzenie
  wymaga zwartego, wycentrowanego rzędu zgodnego ze znaną geometrią.
  Dodatkowy test owalnych ramek poza skrajnymi odznakami wykrywa pominięte
  obiekty. Obsługiwane są zarówno odznaki stronników, jak i zaklęć.
- Plansza: analizowana jest orientacja gradientu wzdłuż owalnych ramek.
  Porównywane są układy 1–7 jednostek i małe przesunięcia. Używane są
  różne promienie, także dla złotych ramek i osłon. To nie klasyfikacja
  ilustracji ani odczyt nazwy. Zbyt słaba ramka lub niejednoznaczna liczba
  jednostek odbiera potwierdzenie całemu układowi.
- Ręka: analizowana jest aktualna zmiana struktury względem znanego
  pustego tła interfejsu (`hearthstone_screen.png`), po normalizacji jasności
  i kontrastu. Korelacja kolumn usuwa zmiany oświetlenia tła. Wykrywane są
  rzeczywiste zakresy zajęte przez obrysy kart. To **nie jest porównanie
  dokładnych pikseli ani hashy**; karta może się przesuwać. Złączony fan,
  powiększony podgląd lub niewidoczne tło pozostają niepewne.

Pustej planszy nie dowodzi brak konturu: wymagane jest także pozytywne
rozpoznanie widocznego drewnianego tła. Pustej ręki nie dowodzi brak
segmentu: musi pasować struktura widocznego tła. Czarne zasłonięcie daje
nieznany stan, nie zera. Nowy motyw lub układ tła może wymagać kalibracji.

Współrzędne są liczone po normalizacji do 1920×1080 i przekazywane do
dotychczasowej kalibracji klienta/ekranu. Obrazy o niezgodnych proporcjach
nie otrzymują potwierdzenia. Przetestowano także poprawność granic
współrzędnych po skalowaniu; główny pomiar jakości dotyczy 1920×1080.

## Stabilizacja i znaczenie statusów

Pierwsza klatka daje niepewne pozycje. Dwa zgodne, kompletne układy z
przesunięciem boksów nie większym niż 12 pikseli w geometrii referencyjnej
potwierdzają indeksy, obecność i liczbę. Wtedy indeksy poza zwartym rzędem
są potwierdzonymi pustymi slotami logicznymi.

Zmiana liczby, przesunięcie, brak pokrycia lub zmiana fazy natychmiast
odbiera potwierdzenie. Nie ma przenoszenia znanej pozycji przez zasłonięcie.
Tracker może osobno przechować historyczne fakty, ale nie dowodzą one
aktualnej zajętości. Potwierdzenie geometrii nie potwierdza ID, nazwy,
wariantu złotego, kosztu, blokad karty ani legalności.

Gdy strefa jest niepełna, program zapisuje wycinek `*_failure_shop.png`,
`*_failure_board.png` lub `*_failure_hand.png` i przyczynę w dzienniku.

## Pomiar na nowych rzeczywistych klatkach

Manifest: `vision_sequences/dynamic_slots_v1/heldout.json`.
Detektor i jego parametry ustalono na czterech wcześniejszych klatkach
rozwojowych; tych obrazów nie ma w teście. Etykiety testowe zawierają tylko
ręcznie sprawdzone liczby i przybliżone środki obiektów. Nie są ładowane
przez kod detekcji ani przez agenta.

Wybrano **15 innych klatek jednego meczu**: wcześniejszą turę z jednym
stronnikiem, późniejsze klatki karczmy 4 i późny zamrożony sklep.
Test izoluje geometrię przy zadeklarowanej fazie zakupów. Nie jest to
pomiar poprawności całego klasyfikatora faz. Osobno wykonano rzeczywistą
pełną pętlę na trzech nowych klatkach bez podawania etykiet fazy/slotów.

| Pomiar | Wynik |
|---|---:|
| Oczekiwane obserwacje zajętych slotów | 171 |
| Poprawna pozycja i indeks kandydata, tolerancja 25 px w X i Y | **168** |
| Błędne niepewne przypisania kandydatów | 2 |
| Potwierdzone poprawne zajęte sloty po stabilizacji | **125** |
| Błędnie potwierdzone zajęte sloty | **0** |
| Potwierdzone poprawne puste sloty | **161** |
| Błędnie potwierdzone puste sloty | **0** |

Po odjęciu pierwszej klatki każdej z trzech sekwencji dostępnych było
139 zajętych slot-obserwacji do potwierdzania. Potwierdzono 125; 14
pozostało niepewnych. Jedna słabo widoczna jednostka w późnym układzie
spowodowała pominięcie oraz przesunięcie dwóch niepewnych indeksów.
Cały niekompletny układ został odrzucony jako dowód; kolejna poprawna
klatka również wymagała ponownego ustabilizowania. Nie dostrajano
parametrów detektora do tych błędów testowych.

To pomiar na jednym nagranym meczu, z wczesnymi, późnymi i zamrożonymi
układami. Nie dowodzi bezbłędności na wszystkich bohaterach, motywach
ani animacjach. Rzeczywiste ręce w tym zbiorze mają **0 lub 1 kartę**.
Nakładający się wielokartowy fan jest obsługiwany jako niepewny;
nie deklarujemy potwierdzania dowolnej ręki do 10 kart.

Pełny wynik: `runs/dynamic_geometry_eval_e76486f8/evaluation.json`.

## Pełna integracja z modelem

Nowe klatki `0009.png`, `0010.png`, `0011.png` przeszły przez rzeczywisty
OCR, klasyfikację faz, dynamiczne sloty, stabilizację, tracker, istniejący
BC+GRU i bramkę legalności. Nie korzystano z ręcznych review:
`slot_review.applied:false`, `requires_exact_pixels:false`.

Po drugiej klatce:

- sklep: 4 potwierdzone zajęte sloty, 4 puste logiczne;
- plansza: 6 zajętych, 1 pusty;
- ręka: **1 zajęty slot 0**, 9 pustych;
- tożsamość karty ręki może nadal być nieznana, mimo znanej pozycji;
- surowa propozycja BC: `Play { hand: 0, pos: 6 }`, nadal niezweryfikowana;
- blokada `zones.hand.slot[0].confirmed_position` znika; pozostają m.in.
  koszt, rodzaj i blokada karty oraz oczekujący wybór/semantyka akcji.

Raporty: `runs/first_match/20261101_214729_1f56d198/`.
Wiarygodny podstawowy podzbiór pozostaje: **oczekiwanie do walki** i
potwierdzony aktywny **Freeze**. Znajomość pozycji nie jest pozwoleniem
na kupowanie czy zagrywanie nieznanej karty. Nie dodano żadnego wysyłania
wejścia do klienta.

## Testy i odtwarzanie

```powershell
.\.venv\Scripts\python.exe evaluate_dynamic_slots.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_dynamic_slots.py
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --images runs/live_samples_20261101_2039/0009.png runs/live_samples_20261101_2039/0010.png
```

Przeszło **156 testów regresji**, w tym **13 nowych testów**: rzeczywiste
nowe klatki, niezależność od hashy, rozdzielenie pozycji/ID, puste strefy
kontra zasłonięcie, zmiana liczby, przejście do walki, niewłaściwe proporcje,
różne liczby kart, ruch, złączony fan, skalowanie, jakość na held-out i
domyślna integracja bez review oraz wejścia do klienta.
Jak poprzednio, trzy stare moduły wymagające brakującego pytest nie są
częścią tej regresji unittest. Log: `runs/dynamic_slots_regression_20261101.txt`.

Pierwszą autonomiczną partię nadal blokują: niepotwierdzone właściwości
i cele kart, szersza legalność i zgodność semantyki klienta oraz pełna
obsługa trudniejszych rąk i animacji. Pozycja pojedynczej karty w ręce
nie jest już blokadą w sprawdzonych nowych sekwencjach.
