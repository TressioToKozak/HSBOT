# Baza i rozpoznawanie wyłącznie Battlegrounds

Implementacja z 1 listopada 2026. Nie uruchamia treningu, nie zmienia silnika,
checkpointów PPO, istniejących NPZ ani obrazów w vision_data.

## Źródła i zakres

Główne dane pochodzą z publicznego API https://hsbg.cards/api-docs,
`GET /api/v1/cards?pool=current&limit=200&offset=...`.
Pobierane są wszystkie strony, kontrolowana jest liczba rekordów i duplikaty.
Zachowujemy surowe odpowiedzi, nagłówki, daty, identyfikatory i SHA-256.

Źródła dodatkowe:

- Oficjalna biblioteka https://hearthstone.blizzard.com/en-us/battlegrounds/:
  jej anonimowy endpoint `/en-us/api/cards` z `gameMode=battlegrounds`.
  Każdy pobrany rekord musi zawierać metadane `battlegrounds`.
- https://taverntier.com/minions, /heroes, /spells: pełne artykuły list kart,
  identyfikatory z odnośników do ilustracji oraz dostępne bazowe statystyki.
  Ograniczona do 100 wpisów lista JSON-LD nie jest traktowana jako pełna lista.
- Nie importujemy ogólnego katalogu standardowego Hearthstone z HearthstoneJSON.
  Jego identyfikatory pojawiają się pomocniczo w odnośnikach grafik Tavern Tier.

`current` hsbg.cards nie oznacza „można kupić w sklepie”. Zawiera też tokeny,
towarzyszy, obiekty Timewarp, moce bohaterów i inne elementy Ustawki. Zachowujemy
kategorie i relacje. `purchasable` pozostaje nieznane. Duos i Solos mają osobne
flagi; nie mieszamy Duos ze zdolnościami solo w masce akcji.

API listy nie podaje numeru patcha. `upstream_patch` jest null, a nie numerem
wymyślonym z daty. `fetched_at` i daty aktualizacji źródła nie dowodzą zgodności
z patchem uruchomionego klienta. Trzeba także uwzględnić cache serwisów źródłowych.

## Faktyczny wynik pobrania

Snapshot: `bg_data/snapshots/20261101T151913198776Z_aeccefb5b7d5/`.

| Rodzaj rekordu głównego | Liczba |
|---|---:|
| Stronnicy, wraz z obiektami pomocniczymi | 564 |
| Zaklęcia, wraz z generowanymi i specjalnymi | 317 |
| Bohaterowie | 122 |
| Moce bohaterów | 140 |
| Ozdoby | 247 |
| Anomalie | 31 |
| Zadania | 11 |
| Nagrody | 38 |
| Razem | 1470 |

Wśród 564 stronników źródło oznaczyło 288 jako `tavern`, 122 jako `timewarped`,
112 jako `buddy`, 31 jako `heroPower`, 10 jako `token`, 1 jako `darkmoon`.
Po uwzględnieniu wariantów otrzymaliśmy 2138 wpisów. Wariant złotego obrazu
bohatera bez osobnego identyfikatora gry jest oznaczony jako wariant wizualny
o nierozstrzygniętej tożsamości; nie otrzymuje zgadywanego embeddingu.

Pobrano i zdekodowano 3119 pozycji grafik, obejmujących rendery normalne,
złote i dostępne wycinki ilustracji Blizzarda. To 3052 unikalne pliki,
151697924 bajtów. 0 błędów pobrania. Kolejna synchronizacja wykorzystała
3119 pozycji z cache i wykazała 0 dodanych, 0 usuniętych, 0 zmienionych rekordów.

## Mapowanie i rozbieżności

`externalId` oraz jawne DBF ID służą do połączenia z niezmienionym
`crates/taverngym/data/cards.json` (36.6.3). ID hsbg.cards jest oddzielnym polem;
nie uznajemy każdego numeru z obcego API automatycznie za DBF ID.

Wynik dla wariantów:

- 1981 dopasowanych bez różnic w porównanych dostępnych polach;
- 38 dopasowanych z różnicami — zapisano pola i obie wartości;
- 119 bez pewnego mapowania, m.in. złote portrety bez osobnego ID karty gry;
- 2019 indeksów embeddingów potwierdzono wywołaniem `taverngym.card_info(index)`.

Zgodność indeksu z zainstalowanym silnikiem nie potwierdza zgodności implementacji
efektu. Nawet identyczny tekst nie jest dowodem zgodności mechaniki.
Legacy checkpoint PPO nie zapisuje hasha katalogu, dlatego historyczna zgodność
katalogu modelu pozostaje osobnym warunkiem do weryfikacji.

Oficjalna biblioteka zwróciła 1087 obiektów Battlegrounds. Dla 1482 wpisów
wariantów znaleziono powiązanie rodziny przez numer i zgodną nazwę.
W 27 porównaniach wykryto różnice bazowych pól. Dane obu źródeł zachowano;
nie zastępują one aktualnych statystyk odczytanych z ekranu.

Pełna weryfikacja Tavern Tier:

| Lista | Wpisy | Dopasowane ID do hsbg current | Różnice porównanych statystyk |
|---|---:|---:|---:|
| Stronnicy | 303 | 280 | 0 |
| Bohaterowie | 123 | 121 | 0 |
| Zaklęcia karczmy | 76 | 76 | 0 |

Brakujące w primary 23 stronniki i 2 bohaterów są wyszczególnione w
`verification.json`. Nie połączono automatycznie rozbieżnych list w rzekomo
pewną pulę sklepu. Przykłady: Lava Lurker, Shell Collector, Lady Vashj.

## Aktualizowanie

Jednorazowo — dane, grafiki, mapowanie, raport zmian i indeks ilustracji:

```powershell
.\.venv\Scripts\python.exe update_bg_catalog.py
```

Automatyczne sprawdzanie co 6 godzin, do Ctrl+C:

```powershell
.\.venv\Scripts\python.exe update_bg_catalog.py --watch
```

Nie zainstalowano zadania systemowego ani usługi. Pętla działa, gdy uruchomiony
jest powyższy proces. Nie istnieje potwierdzony webhook patchy; aktualizacja
wykrywa zmiany treści podczas kolejnego sprawdzenia. API ma ogranicznik tempa,
obsługę ponowień i Retry-After. Niekompletne snapshoty nie są wybierane jako bieżące.

Każda synchronizacja tworzy nowy katalog snapshotu. Nie nadpisuje poprzedniej
bazy. Pliki grafik są adresowane hashem treści i otwierane wyłącznie do nowego
zapisu. Cache URL ma godzinny okres ważności — ten sam URL po patchu może
otrzymać nową zawartość, która trafi do nowego pliku.

Indeks deskryptorów jest ponownie używany, jeżeli sygnatura danych i grafik
jest identyczna. Przy zmianie powstaje nowy indeks. Deskryptory SIFT nie są
treningiem modelu PPO ani nową siecią neuronową.

Obserwator odczytuje najnowszy kompletny snapshot i pasujący indeks przy starcie.
Po aktualizacji uruchom ponownie panel, aby korzystał z nowych danych.

## Rozpoznawanie obrazu i testy

Indeks obejmuje 1003 rodziny stronników, bohaterów i zaklęć, 180613 deskryptorów
SIFT wyciętych z ilustracji. Dopasowania są filtrowane ilorazem odległości,
geometrią RANSAC, liczbą i rozrzutem zgodnych punktów oraz odstępem od konkurenta.
Kolejność referencji i seed OpenCV są ustalone dla powtarzalności.

Na rzeczywistym `vision_data/hearthstone_screen.png` wskazano cztery rodziny:

| Obiekt | Rodzina | ID rodziny | ID w TavernGym |
|---|---|---:|---|
| Sklep 1 | Glim Guardian | 113346 | BG29_888 |
| Sklep 2 | Razorfen Geomancer | 70143 | BG20_100 |
| Sklep 3 | Glim Guardian | 113346 | BG29_888 |
| Sklep 4 | Fortify | 103791 | BG28_503 |

To wyniki `candidate`, nie potwierdzone pełne karty. Wariant normalny/złoty
pozostaje nieznany. Bazowe atak i zdrowie z API nie zastępują OCR statystyk.
Dokładne `card_id` do obserwacji PPO pozostaje null. Adapter nadal blokuje
rekomendacje przy niepełnym stanie i nieznanej masce legalnych akcji.

Testy odrzuciły obraz złota, zdrowia i pusty obraz jako nieznane. Nie wykonano
benchmarku na wielu niezależnych meczach — nie raportujemy procentowej
skuteczności detektora ani potwierdzonego rozpoznawania bohaterów na ekranie.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_bg_*.py' -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_observer_*.py' -v
.\.venv\Scripts\python.exe observe_hearthstone.py --image vision_data/hearthstone_screen.png --headless
.\.venv\Scripts\python.exe observe_hearthstone.py --live
```

Pierwszy zestaw wymaga pobranego indeksu do testów integracyjnych obrazów;
bez niego zostaną wyraźnie pominięte. Podczas końcowej weryfikacji żaden
test nie został pominięty. Wyniki: 14 testów katalogu i obrazów oraz
16 testów obserwatora. Panel i JSON z całej ścieżki zapisano w
`runs/observer/20261101_162310_aea6f306/`.
