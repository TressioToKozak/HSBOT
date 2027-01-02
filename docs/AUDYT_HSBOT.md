# Audyt HSBOT na Windows

## Pomiar obrazu

Ten sam komputer, model BC+GRU, profil i sześć plików wejściowych w tej samej kolejności. Każda sesja startowała jako nowy proces. Porównano sumy SHA-256 zapisanych PNG. Dwie klatki przedstawiają wybór bohatera, cztery zakupy. Próbka mierzy również koszt pierwszego odczytu. P95 jest percentylem interpolowanym. Czasy zależą od obciążenia komputera. To porównanie dwóch przebiegów, bez oszacowania zmienności między uruchomieniami.

| Pomiar | Przed | Po |
|---|---:|---:|
| Mediana wieku przy sprawdzeniu planu | 10.381 s | 4.011 s |
| P95 wieku przy sprawdzeniu planu | 12.709 s | 5.431 s |
| Klatki poniżej 1 s | 0/6 | 1/6 |
| Klatki poniżej 5 s | 1/6 | 5/6 |
| Klatki poniżej 7 s | 1/6 | 6/6 |

Nowy pomiar od pobrania obrazu do zbudowania planów UI ma medianę 4.040 s i P95 5.461 s. Obejmuje późną walidację, przed zapisem nakładek i raportu. Dla wcześniejszej wersji dostępny jest tylko pomiar wieku przy sprawdzeniu planu. Cel jednej sekundy pozostaje otwarty.

| Etap | Mediana przed [s] | Mediana po [s] |
|---|---:|---:|
| image_read | 0.0510 | 0.0342 |
| detection_hud_and_phase | 3.8993 | 1.0400 |
| fast_geometry_and_changes | 0.2380 | 0.1293 |
| card_previews_and_motion_detection | 2.4119 | 0.9279 |
| detection_slots | 0.0056 | 0.0039 |
| card_recognition | 0.3876 | 0.1668 |
| client_ui_validation | 0.3091 | 0.0584 |
| ai_inference | 0.0017 | 0.0007 |
| ai_validation_and_ranking | 0.0239 | 0.0051 |
| tracking_and_encoding | 0.1638 | 0.1115 |
| plan_validation | 0.0012 | 0.0004 |
| shop_buy_observation | 0.0187 | 0.0141 |

Zgodność wyników sprawdzono funkcją `confirmed_facts` z istniejącego benchmarku. Obejmuje ona fazę, pola HUD, reguły i pola kart. Na wszystkich sześciu klatkach wartości potwierdzone oraz końcowa propozycja rankingu pozostały zgodne. Pozycja 31 wskazała portret na drugim obrazie. W czterech fazach zakupów agent wybrał oczekiwanie. Liczba zatwierdzeń starszej bramki wyniosła 0 w obu przebiegach. Porównanie sprawdza zgodność z poprzednią wersją na tych obrazach. Dokładność na nowych partiach wymaga osobnego materiału.

## Naprawy

- Ranking buduje kontrakty UI raz dla bieżącej obserwacji. Duplikat indeksu nadal uniemożliwia użycie kontraktu. Gotowy, zweryfikowany aktywny ruch może zastąpić wstępne oczekiwanie. Freeze pozostaje poza takim zastępstwem.
- OCR ponownie wykorzystuje odczyty identycznych tabliczek bohaterów i przycisku. Pamięć podręczna uwzględnia konfigurację OCR. Obserwator pomija odczyt nieaktywnego HUD na rozpoznanych ekranach wyboru i zakończenia. Referencyjne wycinki kalibracyjne są przechowywane z informacją o wersji pliku. Zmiana wzorca powoduje ponowny odczyt.
- Rozpoznawanie kart wykorzystuje ponownie deskryptory SIFT dokładnie tej samej ilustracji przy zmianie listy kandydatów. Obserwator kopiuje stan stref raz przed analizą grupy kart. Brak lokalnego katalogu grafik daje brak rozpoznania. Inferencja nadal używa dotychczasowych wag i trybu `torch.inference_mode()`.
- Po luce przechwytywania ciągła diagnostyka odbudowuje bieżące dowody, historię trackera i serie potwierdzeń. Dziennik zachowuje wcześniejszy przebieg. Błędy OCR nazwy lub przycisku zwracają brak dowodu. Kontrola fokusu, tożsamość okna, STOP, limit 7 s i oczekiwanie na skutek ruchu pozostają aktywne.
- Utrata etykiety, zmiana wyglądu lub timeout OCR przerywa serię potwierdzeń przycisku. Profil może podać `hero_accept_references` z polem `image` i jawnym `reviewed_active: true`. Obserwator wymaga etykiety, wyglądu i powtarzalnego ścisłego dopasowania. Referencję musi stanowić zweryfikowany obraz rzeczywiście aktywnego przycisku.

## Materiał i ograniczenia

Przeszukano lokalne runs, vision_data i tests/fixtures oraz archiwum pierwotnego projektu. Z raportów wyboru wyodrębniono trzy różne wycinki szarego przycisku. Dodatkowe automatyczne przeszukanie 1105 klatek w obsługiwanej geometrii nie wskazało barwnego odpowiednika etykiety. To wynik wyszukiwania kandydatów. Do kalibracji rzeczywistej akceptacji potrzebna jest sekwencja pokazująca zaznaczenie konkretnego portretu, aktywny przycisk i ten sam portret po akceptacji. Pozytywną ścieżkę wzorca sprawdzono kontrolowanym testem. Profil produkcyjny nie zawiera sztucznego wzorca.

| Ruch | Co nadal rozstrzyga o gotowości |
|---|---|
| Buy | Bieżący koszt, złoto, typ, pojemność ręki, odsłonięty cel i trasa. Na referencji buy_full/5.png ręka i widoczność pozostają niepotwierdzone. |
| Play | Grywalność i wymagania konkretnej karty, właściwy cel oraz legalny indeks wstawienia. |
| Sell | Dowód dostępności sprzedaży konkretnego stronnika, geometria i późniejsza zgodna zmiana stanu. |
| Refresh | Aktywna kontrolka, aktualna cena i odpowiedni budżet. Potwierdzenie skutku wymaga zmiany oferty. |
| Freeze | Dostępność kontrolki i stan zamrożenia. Sprawdzenie skutku wymaga zaobserwowania zmiany stanu sklepu. |
| Upgrade | Aktywna kontrolka, cena i budżet. Skutek wymaga potwierdzenia poziomu karczmy i wydatku. |

## Zgodność i odtwarzanie

Pełna regresja na Windows z Pythonem 3.13 i opcją `--require-local-fixtures` zakończyła się wynikiem 577 zaliczonych testów i 29 podtestów w 229,31 s. Log znajduje się w `runs/audit_final_win313.log`. Demonstrator headless zweryfikował 8 z 8 kroków. Niezależne odtworzenie dziennika TavernGym potwierdziło wszystkie 138 akcji i zakończenie meczu.

Na każdej z sześciu klatek wszystkie 245 indeksów akcji i ich logity były identyczne przed zmianami i po nich. W sumie porównano 97 potwierdzonych odczytów, liczonych osobno dla każdej klatki. Jedyny przygotowany plan wyboru bohatera wskazał punkt (1150, 500).

Windows, Python 3.10.11 i 3.12.10 – na każdym interpreterze 65 testów ukierunkowanych i 5 podtestów zaliczonych. Na każdym ukończono lokalną partię TavernGym z ziarnem 1701, wykorzystując istniejący model BC+GRU. Każda rozgrywka miała 138 zweryfikowanych decyzji, 0 nielegalnych akcji, 47 pominiętych pierwszych propozycji i czwarte miejsce. Żaden z tych przebiegów nie wysyłał wejścia do klienta gry.

Instrukcja uruchomienia znajduje się w README, w sekcji „Odtworzenie sesji i regresje na Windows”.

Lokalne katalogi porównania:

- `runs/perf_before/20261229_201026_877bf3dc`
- `runs/perf_final/20261230_191300_379251d1`

## Wynik ponownego odtworzenia

Dziennik `runs/agent_case_final/20270102_124459_c4c6ec9b` obejmuje dwie obserwacje wyboru bohatera i cztery klatki zakupów. Na drugiej obserwacji wyboru model wskazał akcję 31, która odpowiadała fizycznemu portretowi o indeksie 2. Na klatkach zakupów 4–6 obserwator dopasował ten sam portret do HUD gracza. Zapisane obrazy pozwalają sprawdzić zgodność portretów. Do przypisania tej zmiany działaniu agenta potrzebny jest również zapis wykonania.

| Klatka | Złoto | Pierwsza propozycja | Pozycja Wait | Pozycja potwierdzonego planu Freeze |
|---|---|---|---:|---:|
| 3 | 0/9 | Buy(0), niepotwierdzony slot i zakup | 33 | brak potwierdzonej ceny |
| 4 | 0/9 | Play(0,0), karta z cechą Unplayable | 41 | 243 |
| 5 | 0/11 | Choose(0), brak ekranu wyboru | 33 | 240 |
| 6 | 0/11 | Choose(2), brak ekranu wyboru | 60 | 226 |

Na tych czterech obrazach agent wybrał Wait. W trzech przypadkach mógł zaplanować Freeze i odnotował je jako alternatywę. Aktualny koszt zakupu lub jego dostępność pozostały niepotwierdzone. Zero złota samo w sobie nie wyklucza darmowej oferty. Refresh i Upgrade wymagają potwierdzonej dostępności przycisku i aktualnej ceny.

W TavernGym przy ziarnie 1702 agent ukończył mecz na ósmym miejscu w 11. turze. Symulator potwierdził 101 decyzji, w tym 39 po pominięciu pierwszej propozycji. Wykonano 14 zakupów, 34 zagrania, 6 sprzedaży, 3 odświeżenia i 4 ulepszenia. Liczba nielegalnych wykonanych akcji wyniosła zero. Dziennik `runs/autonomous_demo_e69e2cbd5482.jsonl` przeszedł niezależne odtworzenie. Freeze przeszedł w osobnym scenariuszu `--headless`, razem z wyborem bohatera, Buy, Play, Sell, Refresh, Upgrade i Wait. Potwierdzono efekty wszystkich ośmiu kroków.

Kontrolowany test akceptacji używa atrapy transportu. Sprawdza powiązanie z właściwym oknem, zgodność portretu między obserwacjami, pojedynczą akceptację i późniejsze potwierdzenie w HUD. Do walidacji na pikselach rzeczywistej gry nadal potrzebna jest pozytywna referencja zaznaczonej ramki i aktywnego przycisku. Limit świeżości obrazu wynosi 7 s.

Pełna końcowa regresja Windows z Pythonem 3.13 i wymaganymi lokalnymi materiałami: 584 testy i 29 podtestów zaliczonych w 256,75 s. Końcowe odtworzenie sześciu obrazów zapisano w `runs/agent_case_verified/20270102_125143_14946890`.
