# Połączenie obserwatora z PPO — wynik implementacji

Rozszerzenie o pamięć rozgrywki i odtwarzanie sekwencji jest opisane w
[TRACKER_PL.md](TRACKER_PL.md), wraz z oddzielnymi wynikami fixture'ów
i trzech nowych screenshotów użytkownika.

Stan z 1 listopada 2026. Bazy nie pobierano ponownie, nie uruchamiano klienta
Hearthstone, treningu ani sterowania grą. Nie zmieniono checkpointów.

## Co działa

- `hs_observer/schema.py`: dokładne nazwy 3227 cech i 124 indeksów kart,
  kontrola natywnego `layout()` oraz wersji 36.6.3.253932 / 36.6.3.
- `knowledge.py`: fakty `confirmed` (potwierdzona), `uncertain` (niepewna),
  `unknown` (nieznana), z pochodzeniem i dowodem. Nie podaje fikcyjnych procentów.
- `observer.py`: próbuje odczytu bohatera, sklepu, planszy i ręki, kolejności
  widocznych kandydatów, statystyk, cen przycisków i fazy. Korzysta wyłącznie
  z lokalnej bazy. Nie wykrywa pewnie wszystkich zasłoniętych kart ręki.
- `adapter.py`: mapuje tylko potwierdzone pola, dokładne tożsamości i sloty;
  kontroluje warianty złote oraz indeksy w zainstalowanym silniku.
- `legal.py`: trójwartościowe warunki akcji — legalna, nielegalna, nieznana;
  porównanie rozstrzygniętej części z natywną maską. Niezgodność blokuje PPO.
- `review.py`: jawna korekta odczytu związana z SHA-256 pikseli jednej klatki.
  Nie pozwala importować wektorów ani maski symulatora do obrazu.
- Panel ma podgląd i przewijaną diagnostykę: nazwy, statusy, sloty, warianty,
  znane wartości, brakujące grupy oraz powód niewywołania sieci.

Pełna integracja z pojedynczego prawdziwego screena **nie jest gotowa**.
W obecnym prototypie nie wygenerowano rekomendacji PPO dla prawdziwego ekranu.

## Dokładne wejście modelu

Model korzysta z osobnych wejść: `float32[3227]` i indeksów kart `int64[124]`.
Embedding ma rozmiar 4096×8. Po połączeniu wejście aktora ma 4219 wartości,
a warstwy 4219→256→128→245. W checkpointcie istnieje także krytyk,
niepotrzebny do rekomendacji. Normalizacja jest pobierana z lokalnego nauczyciela
v2, bo starszy checkpoint PPO nie przechowuje jej samodzielnie.

Tak jak w treningu: surowe cechy symulatora są obcinane do [-10,10],
normalizowane mean/std i obcinane do [-5,5]. Wcześniej odrzucane są braki.
Nie stosujemy `nan_to_num` do niepełnego wejścia ani modulo do nieznanych ID.
Maska 245 akcji jest nakładana na logity przed argmax.

Indeks 0 oznacza rzeczywiście pusty slot, a nie nierozpoznaną kartę.
Nieznane cechy pozostają NaN, indeksy -1, nieznana pełna maska to None.
Brak detekcji nie potwierdza pustej planszy. Dopiero jawne potwierdzenie
pełnego pokrycia strefy i jej liczby obiektów pozwala wpisać zera pustych slotów.

### Pozycje cech — zakresy półotwarte

| Grupa | Zakres | Liczba |
|---|---|---:|
| Wartości globalne i typy lobby | [0,53) | 53 |
| Zadania | [53,59) | 6 |
| Rodzaj oczekującego wyboru | [59,68) | 9 |
| Plansza | [68,285) | 217 |
| Ręka | [285,685) | 400 |
| Sklep | [685,1005) | 320 |
| Opcje wyboru | [1005,1645) | 640 |
| Publiczne podsumowania przeciwników | [1645,1708) | 63 |
| Zapamiętane plansze przeciwników | [1708,3227) | 1519 |

Każda jednostka ma 31 pól: obecność, atak, aktualne i maksymalne HP, tier,
złoty wariant, liczba przyłączeń, trafienia osłony, 12 flag słów kluczowych
i 11 flag typów. Przedmiot w ręce/sklepie ma dodatkowo 9 pól nagłówka.
W przypadku zaklęć część ładunku ma inne znaczenie — np. pole odpowiadające
atakowi jednostki jest danymi instancji zaklęcia, nie jego „atakiem”.

### Pozycje indeksów kart

| Grupa | Zakres |
|---|---|
| Bohater | [0,1) |
| Moce | [1,3) |
| Bóstwo i źródło wyboru | [3,5) |
| Zadania i nagrody | [5,14) |
| Sekrety | [14,19) |
| Plansza | [19,26) |
| Ręka | [26,36) |
| Sklep | [36,44) |
| Wybory | [44,60) |
| Ozdoby | [60,68) |
| Bohaterowie przeciwników | [68,75) |
| Zapamiętane jednostki przeciwników | [75,124) |

Pełne nazwy wszystkich pól są w wygenerowanym `runs/bridge/.../schema.json`.
Każdy raport obrazu zawiera dokładne `missing_feature_names` i `missing_card_names`.

## Faktyczny wynik na zapisanej Ustawce

Automatycznie: 3/3 złota, 30 zdrowia, 16 pancerza, karczma 1, faza zakupów;
kandydat bohatera **Greybough**, cztery rodziny kart: Glim Guardian,
Razorfen Geomancer, Glim Guardian, Fortify. Bohater jest niepewny.
Rodzina ilustracji nie potwierdza dokładnego wariantu ani slotu.

To nadal 6 potwierdzonych cech modelu, 0 indeksów kart. Próby OCR cen
przycisków nie dały pewnego wyniku i pozostały nieznane.

Osobna adnotacja `vision_annotations/hearthstone_screen_review_v1.json`
powstała po jawnej wizualnej inspekcji zapisanej klatki przez asystenta.
Nie jest wynikiem w pełni automatycznego klasyfikatora. Potwierdza cztery
widoczne sloty sklepu i ich tożsamości, normalne ramy trzech stronników,
widoczne 1/4, 2/1, 1/4, odznaki poziomu 1, koszt Fortify 1, ceny przycisków
1 i 5 oraz pustą odblokowaną wizualnie planszę. Nie potwierdza ręki, bohatera,
maksymalnego HP, wszystkich słów kluczowych ani modyfikatorów.

Po tej kontroli adapter uzyskał **411/3227 cech i 15/124 indeksów**.
15 obejmuje znane puste sloty planszy i sklepu. Nadal brak 2816 cech
i 109 indeksów; PPO nie zostało wywołane.

Pozostałe braki w tej wersji:

| Grupa | Nieznane cechy |
|---|---:|
| Globalne | 44 |
| Zadania | 6 |
| Oczekujący wybór | 9 |
| Ręka | 400 |
| Zajęte sloty sklepu | 135 |
| Opcje wyboru | 640 |
| Przeciwnicy i pamięć ich plansz | 1582 |

Automatyczny raport: `runs/observer/20261101_170620_224c3063/`.
Raport po kontroli obrazu: `runs/observer/20261101_170956_a8c2cedb/`.
Poprawiony podgląd to `panel_verified.png`. Pliki pierwotne zachowano.

## Legalność: co naprawdę porównujemy

Zakresy akcji pochodzą z kodu i natywnego layout(), nie z nieprecyzyjnych
komentarzy nagłówkowych: EndTurn 0, Refresh 1, Freeze 2, Upgrade 3,
moce [4,6), DarkGift 6, Cancel 7, Buy [8,16), Sell [16,23),
Activate [23,30), Choose [30,46), Play [46,126), Magnetize [126,196),
Move [196,245).

Zielony obrys przycisku daje tylko kandydata UI — nie dowodzi legalności.
Moduł rozstrzyga m.in. blokadę zwykłych akcji podczas wyboru, brak akcji
w zakończonej grze, potwierdzone puste sloty, dopuszczalne przestawienia
i zagrania odblokowanych stronników przy znanej pojemności planszy.

Nie udajemy pełnego odtworzenia reguł dla zniżek, płacenia zdrowiem,
specjalnych zdolności, limitów użyć, celów zaklęć czy wyborów.
Dla rzeczywistego screena wszystkie 245 akcji pozostaje nierozstrzygnięte;
porównanie z natywną maską ma status `unavailable`. Nie tworzymy losowej
partii symulatora, żeby pożyczyć jej maskę do obrazu.

Na 36 wygenerowanych lokalnych stanach porównano 7740 rozstrzygniętych
warunków z maską silnika: **0 niezgodności**. Model uruchomiony na pełnych
natywnych obserwacjach tych stanów podał **36 legalnych rekomendacji**.
Nie są to rekomendacje dla screenshotu ani dowód pełnego niezależnego
implementowania wszystkich reguł gry.

## Dlaczego pojedynczy screenshot nie wystarcza i konkretne rozwiązanie

1. **Bohater, skin, warianty, zasłonięta ręka i aktualne efekty.** Potrzebne są
   niezależne klatki z ręcznym odsłonięciem/tooltipem kart oraz adnotacje regionów
   i ID. Obsłużona już korekta przypisana do pikseli umożliwia testowanie tych
   faktów bez wymyślania danych. Nie kopiować bazowych statystyk zamiast buffów.
2. **Pamięć poprzednich walk — 1519 cech jednostek przeciwników.** Potrzebny jest
   rejestr kolejnych klatek od początku meczu, z identyfikacją przeciwnika i
   zapisem ostatniej faktycznie widzianej planszy. Wartość „nigdy nie widziano”
   może zostać zakodowana dopiero przy potwierdzonym początku obserwacji;
   screenshot ze środka meczu nie uzasadnia zerowania pamięci.
3. **Kolejki, opóźnione efekty, liczniki hero power, zaklęcia i klejnoty.** Potrzebna
   jest historia potwierdzonych zdarzeń oraz odczyt dostępnych tooltipów.
   Po pominiętej lub niejednoznacznej akcji powiązane pola muszą pozostać nieznane.
   Nie każdy licznik da się wiarygodnie odzyskać wyłącznie z jednego obrazu.
4. **Pełna legalna maska.** Wymaga zgodnego i kompletnego stanu reguł,
   z uwzględnieniem wyjątków skryptów. Najpierw należy doprowadzić do odtworzenia
   kontrolowanego początku meczu na wspieranej wersji i porównać znane reguły;
   przy niepełnym stanie używać tylko diagnostyki kandydatów, bez PPO.
5. **Zgodność wersji.** Numer wersji rzeczywistego klienta trzeba potwierdzić
   osobno, np. przez ręczną kalibrację na podstawie ekranu wersji. Nie pochodzi
   on z napisu `current` w bazie. Inny patch lub karta nieobsługiwana przez
   symulator blokują transfer. Legacy checkpoint nie zapisuje historycznego
   hasha katalogu — to dodatkowe ograniczenie wiarygodności pochodzenia modelu.

To jest ścieżka do użycia istniejącego modelu bez PPO treningu. Jeżeli części
wejścia okażą się trwale niedostępne, nie ma uczciwej zamiany ich na zera lub
średnie. Wtedy trzeba zmienić kontrakt przyszłego modelu na częściowe obserwacje
albo zdobyć kompletne potwierdzone dane. W tej implementacji tego nie robimy.

## Uruchamianie i testy

```powershell
# Automatyczny odczyt bez uruchamiania klienta
.\.venv\Scripts\python.exe observe_hearthstone.py --image vision_data/hearthstone_screen.png --headless --export-review

# Ten sam screen z jawną kontrolą wizualną
.\.venv\Scripts\python.exe observe_hearthstone.py --image vision_data/hearthstone_screen.png --review vision_annotations/hearthstone_screen_review_v1.json

# Oddzielne lokalne testy pełnego wejścia PPO, bez treningu
.\.venv\Scripts\python.exe verify_hs_bridge.py

.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_bridge.py -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_observer_*.py' -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_bg_*.py' -v
```

Przeszło **45 testów**: 13 nowej warstwy integracji, 18 obserwatora,
14 katalogu i dopasowania obrazów. Bez pominięć. Sprawdzono nieznane karty,
złote warianty, niepełną planszę, duplikaty slotów, niezgodność wersji,
niezgodność masek i brak wywołania sieci przy blokadzie. Test celowo nadający
nielegalnej akcji najwyższy logit nadal zwrócił akcję legalną.

Nowe okno z przewijaną diagnostyką uruchomiono i automatycznie zamknięto
bez błędu. Oddzielnie sprawdzono prezentację pustej potwierdzonej planszy
i nieznanej ręki. Nie testowano tego na uruchomionym kliencie Hearthstone.

Raport testów 36 stanów: `runs/bridge/20261101_170625_c01f5ef9/verification.json`.
SHA-256 best przed i po teście identyczne:
`085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`.
