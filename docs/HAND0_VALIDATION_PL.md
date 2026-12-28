# Weryfikacja Play { hand: 0, pos: 6 }

2026-11-01. Bez treningu, pobierania bazy i wysyłania wejścia do klienta.

## Wynik na rzeczywistych klatkach

Nie jest to jedna karta we wszystkich nagraniach.

| Sekwencja | Ręka 0 | Typ | Wynik Play(0,6) |
|---|---|---|---|
| runs/live_samples_20261101_2039/0009–0012.png | Skrzynia / Lockbox, BG36_520t, hsbg 132766 | spell | Nielegalne: Unplayable, dodatkowo zaklęcia TavernGym mają kanoniczne pos=0 |
| live_frozen_shop, live_frozen_shop_next, frame_00003 z sesji 205444 | Spiżowy strażnik / Bronze Warden, rodzina BGS_034, hsbg 60558 | minion | Nielegalne: siedem jednostek na planszy |

Pierwsza sekwencja ma sześć jednostek: indeks 6 oznaczałby wstawienie
z prawej strony dla zwykłego stronnika. Nie stanowi celu zaklęcia.
Skrzyni nie można zagrać także na pos=0. Jej otwieranie jest efektem
odliczania. Baza podaje koszt 2, ale nie jest to potwierdzona cena
legalnego zagrania. Aktualny licznik, koszt zagrania i niewidoczne
modyfikatory pozostają nieznane. Dla odrzuconego ruchu cel wykonawczy
pozostaje null.

Spiżowy strażnik: rodzina rozpoznana, dokładny wariant normalny/złoty
pozostaje nieznany. Normalny BGS_034 ma indeks natywny 3279, złoty
TB_BaconUps_149 ma 3917. Skrzynia ma indeks 2925. Indeksy sprawdzono
przez card_info istniejącego silnika, a nie przez założenie zgodności bazy.

## Implementacja

`hs_observer/hand_cards.py` używa istniejącego globalnego wyszukiwania
kandydatów i dokładniejszej weryfikacji SIFT + homografii na fizycznych
proporcjach wycinka ręki. Wymaga co najmniej 12 zgodnych punktów,
przewagi nad drugim kandydatem, pokrycia ilustracji i dwóch kolejnych
dopasowań. Sprawdza SHA grafiki referencyjnej; nie dopasowuje SHA klatki.
Nazwy nie są wybierane z listy screenshotów. Obecny prototyp obejmuje slot 0.

Na końcowych klatkach Skrzynia ma 54 zgodne punkty, a Spiżowy strażnik
172. To dowody dopasowania, nie skalibrowane prawdopodobieństwa.
`play_validation.py` dostarcza niezależnych dowodów nielegalności;
brak dowodu nielegalności nie jest dowodem legalności. Maska legalności
i ActionTransaction odrzucają potwierdzone nielegalne Play, nawet przy
błędnie oznaczonej decyzji ready. Panel pokazuje powody i null zamiast
fikcyjnego celu. Propozycja surowa modelu pozostaje oddzielona od bramki.
Po poprawie wejścia argmax może się zmienić: odpowiednio Play(0,4)
i Choose(2). Nie wymuszamy dawnej propozycji 52; jej audyt jest osobny.

## Zgodność wersji i źródła

Silnik: 36.6.3.253932, build zgodny z lokalnymi źródłami. Globalna wersja
prawdziwego klienta pozostaje nieznana; wersja pliku exe jest wersją Unity.

- https://hsbg.cards/card/lockbox potwierdza Unplayable.
- https://news.blizzard.com/en-us/article/24290432/36-2-patch-notes potwierdza mechanikę Skrzyń.
- https://taverntier.com/minions potwierdza Bronze Warden tier 2, 2/1, Divine Shield/Reborn.
- Slug hsbg.cards/card/bronze-warden wskazuje starszy wpis tier 3; nie nadpisano nim aktualnej lokalnej rodziny.
- Oficjalna biblioteka kart nie dostarczyła w tej sesji odczytywalnej aktualnej odpowiedzi dla obu identyfikatorów. Nie deklarujemy pełnej weryfikacji bieżącego patcha klienta.

## Dowody i odtwarzanie

- runs/first_match/20261101_221008_ede3cd7a/: cztery rzeczywiste klatki, raporty i panel Skrzyni.
- runs/first_match/20261101_221320_b9aa7eef/: trzy klatki i panel Spiżowego strażnika.
- runs/native_hand_validation_66386b84/report.json: osiem lokalnych scenariuszy, każdy zawiera maskę, stan przed/po i odpowiedź silnika.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_hand_play_validation.py
.\.venv\Scripts\python.exe verify_native_hand_actions.py
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --images runs/live_samples_20261101_2039/0009.png runs/live_samples_20261101_2039/0010.png runs/live_samples_20261101_2039/0011.png runs/live_samples_20261101_2039/0012.png
```

Scenariusze silnika: Skrzynia pos6 i pos0 odrzucone; zwykły stronnik na
planszy sześciu jednostek przyjęty; przy siedmiu odrzucony; Freeze, Buy,
Sell i Refresh przyjęte w przygotowanych stanach. Fixture wyłącza
automatyczne triple przez próg 99 i sprawdza rozmiar ręki/planszy.
Nie dowodzi to legalności Buy/Sell/Refresh na dowolnym prawdziwym ekranie.
Na zapisanych ekranach nadal dostępne są wcześniej potwierdzane
zachowania UI WaitUntilCombat i Freeze, gdy spełnione są ich warunki.
Wait oznacza brak wejścia, a nie kliknięcie przycisku końca tury.

Wynik końcowy: 166 testów unittest zaliczonych (78,483 s), w tym 10
testów nowej walidacji. Log: runs/hand0_regression_20261101.log.
Pełne discover obejmuje dodatkowo trzy moduły oparte na pytest
(test_batch, test_debug, test_rules), których nie można zaimportować,
bo pytest nie jest zainstalowany. Te trzy moduły nie są zaliczone;
wykluczono je jawnie z końcowego uruchomienia unittest. Nie instalowano
nowych zależności. Sprawdzono niezmienność SHA256 obu checkpointów.

Nie mamy jeszcze pierwszego legalnego, w pełni zweryfikowanego aktywnego
zagrania modelu na prawdziwym ekranie. Dla innych kart nadal potrzeba
dokładnych wariantów, aktualnych blokad/kosztów/celów oraz dowodu
skutku wykonania. Nie dodano żadnego obejścia tych wymagań.
