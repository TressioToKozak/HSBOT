# Gotowość offline do pierwszego meczu Battlegrounds

Najnowsza aktualizacja 2026-11-04: wspólne własne akcje Duetów można analizować z jawnym `--shared-duos`; nie odrzuca się całej partii z powodu trybu. Dotyczy to diagnostyki, nie pełnej obsługi Duetów ani wykonania na żywo. Usunięto fałszywe zgłoszenia ilustracji sklepu/ręki jako kart poza slotami. **447 testów i 20 podtestów zaliczonych**. Wyniki rzeczywistego logu, ponownej analizy klatek i atrap: [wspólne akcje Duetów](SHARED_ACTIONS_DUOS_2026-11-04.md).

Aktualizacja 2026-11-04: podłączono przyrostowy odczyt istniejącego Power.log do diagnostyki `first_hs_match.py`, kontrolę zgodności z klatką, ranking BC+GRU, kalibrację geometrii i blokadę ponawiania do czasu zgodnego skutku. Końcowa regresja: **419 testów i 20 podtestów zaliczonych**. Bez uruchamiania gry, treningu lub kliknięć. Propozycje nadal są diagnostyczne; nie potwierdzono pełnej autonomicznej partii. Komenda live, wyniki rzeczywistego odtworzenia i ograniczenia: [raport integracji logu](LIVE_LOG_BRIDGE_2026-11-04.md).

Aktualizacja 2026-11-03: sprawdzono także ograniczenia automatyzacji oficjalnego klienta. Bez wyraźnej autoryzacji Blizzarda nie ma podstaw do traktowania zwykłej ośmioosobowej Ustawki jako środowiska dopuszczającego zewnętrznego bota. Wykonawca klienta pozostaje wyłączony zgodnie z wcześniejszym warunkiem użytkownika. Szczegóły i źródła: [zakres automatyzacji](CLIENT_AUTOMATION_SCOPE_2026-11-03.md). Poniższe wyniki offline nie stanowią potwierdzenia możliwości automatycznej gry w usłudze.

Stan po sesji 2026-11-01. **Gotowy jest rozszerzony tryb diagnostyczny;
nie deklarujemy pierwszej autonomicznej partii w oficjalnym kliencie.**
Nie uruchamiano Hearthstone, treningu, pobierania bazy ani sterowania
klientem. Wszystkie uruchomienia korzystały z plików, atrap lub TavernGym.

## 1. Co zaimplementowano

### Rozpoznawanie i legalność

- Dokładniejsza identyfikacja obejmuje teraz wszystkie potwierdzone sloty
  ręki, sklepu i planszy, nie tylko hand[0]. Każda para strefa/slot ma
  oddzielną historię. Zniknięcie slotu lub nieudane dopasowanie wycofuje
  wcześniejsze potwierdzenia tego rozpoznawacza.
- Pozycja, rodzina karty, dokładny wariant i bieżący koszt nadal są
  oddzielnymi faktami. Nie zgadujemy złotego wariantu ani modyfikatorów.
- Sklep obsługuje kontrakt zakupu stronnika **i zaklęcia**. Nie jest to
  automatyczny dowód dostępności każdego zakupu: bieżąca cena, miejsce
  w ręce i bezpośrednie dowody dostępności pozostają wymagane.
- Cena zaklęcia jest czytana z jego widocznej odznaki, po wyznaczeniu
  złotego komponentu geometrycznego. Katalogowy koszt nie zastępuje ceny UI.
- Opcje bohatera są rozpoznawane z geometrii, tabliczek i obszarów blokad.
  Faza wyboru ma też ścieżkę OCR nagłówka + cztery widoczne tabliczki,
  bez wymagania zgodności ze ścisłym wzorcem referencyjnym.
- Rozpoznawana jest etykieta, geometria i **szary nieaktywny Akceptuj**.
  Barwny kandydat aktywnego przycisku pozostaje niepewny: brak rzeczywistych
  pozytywnych klatek. Nie dopisano fikcyjnej możliwości zatwierdzenia.
- Wybrany portret można potwierdzić w późniejszym HUD przez SIFT/homografię.
  To obserwacja wyboru, nie dowód kliknięcia przez model ani dokładnego ID.
- Sprzeczność OCR ceny i wzorca przycisku blokuje potwierdzenie. Kolejny
  czytnik nie może jej po cichu zamienić na potwierdzoną wartość.

### Skutki ruchów i cykl

- Weryfikacja Buy/Sell/Play wymaga nie tylko liczników, ale też zmiany
  liczebności **konkretnej rozpoznanej karty** w odpowiednich strefach.
  Niespójna liczba kart/lista, nieznane ID, zmiana tury albo walka nie
  stanowią dowodu wykonania aktywnego ruchu.
- Refresh wymaga właściwego wydatku i zmiany znanego sklepu; Upgrade —
  wydatku i zmiany poziomu; Freeze — potwierdzonego przełączenia stanu.
  Efekty nietypowe/triple, których te dowody nie obejmują, pozostają nieznane.
- `ObservationGuard` oddziela propozycję od wykonania. Identyczny obraz
  ani sama animacja nie emitują ponownie tej samej aktywnej propozycji.
  Oczekująca propozycja bez dowodu skutku przechodzi w bezpieczne wstrzymanie;
  diagnostyka nadal może zbierać klatki i rejestrować walkę/koniec meczu.
- Zgodna zmiana zaobserwowana bez wysłania wejścia ma atrybucję
  `unknown_no_input_sent`, nigdy `executed=true`.
- Istniejący wykonawca na atrapach odrzuca potwierdzenie na identycznych
  pikselach, cofający się zegar oraz ponowne użycie transakcji. W przypadku
  stanu z kontraktami klienta używa zaostrzonej weryfikacji skutków.

### Tryb pierwszego meczu

- Standardowym wejściem pozostaje `first_hs_match.py --mode diagnostic`:
  obserwator → stabilizacja → sloty → karty → kontrakty → tracker →
  BC+GRU → ranking → diagnostyka. Żaden transport myszy nie jest wywoływany.
- Każda sesja zapisuje `session.json`, SHA checkpointu i profilu, raporty,
  surowe klatki, panel, pełny ranking, błędy i stan cyklu.
- `--replay-session KATALOG` odtwarza oryginalne `frame_NNNNN.png` do
  **nowego katalogu**, odbudowując pamięć i historię modelu. Pomija panele
  i wycinki błędów; nie wczytuje fikcyjnego ukrytego stanu gry.
- Manifest nowej sesji pozwala sprawdzić checkpoint; inny checkpoint blokuje
  wznowienie. Zmieniony profil jest jawnie raportowany. Starsza sesja bez
  manifestu jest oznaczana jako legacy, a nie jako dokładnie odtworzona.
- Ctrl+C oraz plik STOP zatrzymują diagnostykę. Domyślny STOP znajduje się
  w wypisanym katalogu nowej sesji; można wskazać własny przez `--stop-file`.
  Plik jest sprawdzany pomiędzy klatkami. Limit kolejnych błędów przechwycenia
  lub analizy zapobiega nieskończonemu ponawianiu.
- Błędy inicjalizacji również trafiają do dziennika, zanim nastąpi capture.
- Rejestrowany jest wiek obrazu po analizie. Klatka live starsza niż 5 s
  nie przechodzi bramki wykonania, niezależnie od wyniku rankingu.

## 2. Testy i dane

**Końcowy wynik: 276 testów oraz 20 podtestów przeszło, bez pominięć.**
Log: `runs/offline_readiness_final_tests.log` — 116,26 s.
Uruchamiano także testy po kolejnych większych zmianach; wcześniejsze
niepowodzenia diagnozowano i poprawiano przed finalnym uruchomieniem.

Nowe testy obejmują m.in. oddzielne historie slotów, wycofywanie faktów,
przycisk akceptacji, koszty zaklęć, sprzeczne ceny, duplikaty obrazu,
niepotwierdzone skutki, STOP, limit błędów, inicjalizację i odtwarzanie sesji.
Pełny test przepływu atrap obejmuje bohatera → Buy → Play → Sell → Refresh →
Upgrade → Freeze → czekanie → walkę → następną turę → game_over.
Istniejąca sieć jest testowana także przez pełny mecz TavernGym.

### Rozdział danych rzeczywistych

Manifest: `runs/offline_dataset_f6905c7d/split.json`.

- 62 pliki pełnych obrazów, **53 unikalne obrazy**, cztery grupy.
- Development: 52 unikalne obrazy; test: **jeden** unikalny obraz.
- Całe epizody, identyczne obrazy i bliskie duplikaty są łączone w grupy
  przed podziałem. Pochodne obrazy z naniesionymi wykryciami są wykluczone.
- SHA/pHash służą wyłącznie inwentaryzacji, grupowaniu i blokowaniu powtórzeń,
  nie identyfikowaniu kart ani przyznawaniu im legalności.

To podział **retrospektywny**. Obecne obrazy były już używane we wcześniejszym
rozwoju; nie nazywamy ich nowym ślepym benchmarkiem. Mała liczba epizodów
nie pozwala uczciwie deklarować reprezentatywnej dokładności. Podział nie
certyfikuje niezależności wszystkich starych zasobów kalibracyjnych.
W aktualnym profilu live wyłączono pikselowe wzorce złota; stosowany jest OCR.

Jednorazowy test odłożonego obrazu:
`runs/first_match/20261101_231845_70802262/` — bez powielania klatki,
**brak potwierdzonego aktywnego ruchu**, wybrane tylko czekanie.
Wymagające stabilizacji fakty pozostały niepewne. To nie błąd maskowany zerami.

### Rzeczywiste sekwencje

- `runs/first_match/20261101_232323_889baa31/`: osiem klatek,
  wybór bohatera → cztery klatki zakupów → dwie walki.
  Po rozgrzaniu rozpoznano rodziny dziewięciu z jedenastu widocznych kart:
  ręka 1, sklep 4, plansza 4. Dwie jednostki planszy pozostały nieznane.
  Jest to liczba automatycznych rozpoznań, **nie niezależnie zmierzona accuracy**.
  Wariantów złotych nie dopowiadano.
- `runs/offline_spell_price_8fca31ff/report.json`: na dwóch różnych klatkach
  cena zaklęcia Might of Stormwind przechodzi z niepewnej 2 do potwierdzonej 2.
  Użyto rzeczywistych pikseli i zapisanej rekonstrukcji tożsamości, bez
  podstawienia ceny z katalogu. Zakup nadal jest zablokowany.
- `runs/first_match/20261101_232324_f62b57f9/`: sprawdzone odtworzenie
  starej sesji do nowego katalogu. Oryginału nie nadpisano.
- `runs/first_match/20261101_233343_36eca6d3/`: ranking wskazuje Refresh
  na zapisanym obrazie z 3/3 złota, po stabilizacji. Powtórzenie tego samego
  screenshotu jest oznaczone `duplicate_frame`, bez nowej emisji ruchu.

### Dodatkowe scenariusze symulatora — osobna kategoria dowodu

| Seed | Decyzje | Odrzucona pierwsza propozycja | Nielegalne wykonania | Zakończony |
|---|---:|---:|---:|---|
| 3401 | 180 | 83 | 0 | tak |
| 3402 | 74 | 32 | 0 | tak |
| 3403 | 53 | 30 | 0 | tak |

Suma: **307 decyzji**, 145 pominięć pierwszej propozycji, zero nielegalnych
wykonań. Dane wejściowe sieci są częściową projekcją `screen_like`;
zewnętrzny weryfikator korzysta z natywnej maski **lokalnego symulatora**.
Nie przenosimy tego dowodu na prawdziwe obrazy i nie deklarujemy autonomii
klienta. Raporty: `runs/ranked_replay_09ae2fd9`, `035969cb`, `27a7df98`.

## 3. Potwierdzane aktywne interakcje na rzeczywistych obrazach

**Dwa typy zakupowe: Refresh i Freeze. Osobno SelectHeroOption.**

| Interakcja | Co rzeczywiście wiadomo |
|---|---|
| SelectHeroOption | Dostępne fizyczne sloty 1 i 2; 0 i 3 zablokowane. Intencja Choose(1) mapuje się na portret 2, środek (1150,500). Nie jest to jednoczesne kliknięcie Akceptuj. |
| Akceptuj | Potwierdzona geometria i nieaktywny szary wygląd. Aktywna wersja nie jest potwierdzona na prawdziwych danych. |
| Wybrany portret | Późniejszy HUD wizualnie odpowiada opcji 2. Nie znamy na tej podstawie dokładnego ID/zdolności ani autora wejścia. |
| Refresh | Zapisany ekran: gold 3/3, koszt 1, aktywny przycisk. Model wybiera Refresh zamiast czekania. Powtarzanie tej samej klatki nie emituje ponownie ruchu. |
| Freeze | Aktywny przycisk i cena 0. Nie jest uniwersalnym fallbackiem; nie potwierdza automatycznie skutku zamrożenia. |
| Buy stronnik/zaklęcie | Kontrakty i geometria działają na atrapach. Na rzeczywistych obrazach nadal brak pełnych dowodów dostępności; odczytana cena zaklęcia 2 nie wystarcza. |
| Play | Sloty i rodziny są czytane; Skrzynia niegrywalna, później plansza pełna. Brak innego kompletnie potwierdzonego przypadku. |
| Sell | Geometria sprawdzona na atrapach. Błękitny obrys stronnika nie jest samodzielnym dowodem legalności sprzedaży. |
| Upgrade | Widzimy koszty; brak obrazu z kompletnie potwierdzoną możliwością ulepszenia. |
| Koniec tury | Oczekiwanie do walki, bez kliknięcia licznika i bez wymyślonego przycisku EndTurn. |

## 4. Naprawione błędy i ryzyka

1. Sztywne ograniczenie identyfikacji do hand[0] i wspólna historia dopasowań.
2. Pozostawianie starych rozpoznań lub ceny po nieudanym bieżącym odczycie.
3. Zbyt szeroki wycinek ceny zaklęcia: bordiura powodowała sprzeczne odczyty
   2/3. Rozwiązanie: geometryczna segmentacja odznaki, bez obniżania progów OCR.
4. Nadpisywanie konfliktu ceny przez dopasowany wzorzec przycisku.
5. Potwierdzanie transferu karty wyłącznie na podstawie liczników.
6. Możliwość uznania zmienionego payloadu stanu za skutek na tym samym obrazie.
7. Brak dziennika błędów inicjalizacji, limitu kolejnych błędów i opcji replay.
8. Zbyt optymistyczna świeżość obrazu po kosztownej analizie.
9. Powielone OCR kosztów oraz dwukrotna identyfikacja kart w starym i nowym
   detektorze. Profil live używa trzech niezależnych pracowników OCR,
   ponownie wykorzystuje odczyty tej samej klatki i identyfikuje karty po
   potwierdzeniu dynamicznych slotów. Nie osłabiono testów sprzecznych cyfr.
10. Dwie atrapy testowe używały nieistniejącego `unused` zamiast pliku
    fikcyjnego loadera; jedna miała zegar zależny od liczby wywołań funkcji.
    Poprawiono izolację atrap, zamiast osłabiać manifest lub bramki produkcyjne.

W testowym uruchomieniu po optymalizacji wiek obrazu wynosił około
**4,2–5,3 s** przy strefach hand/shop; wcześniejsze pełne przebiegi miały
około 6–13 s. To pomiar obliczeń offline, nie obietnica częstotliwości live.
Niektóre klatki nadal przekraczają 5 s: pozostaje to jawną blokadą wykonania.

## 5. Co nadal blokuje pełną prawdziwą partię

- Brak rzeczywistych pozytywnych etapów zaznaczenie → aktywny Akceptuj →
  zatwierdzenie. Późniejszy portret nie dowodzi wykonania przez program.
- Brak pełnych dowodów Buy/Play/Sell i ich obserwowanych skutków na ekranie.
  Nie ustawiono `buy_enabled`, `play_enabled` ani `sell_enabled` na true
  na podstawie samych obrysów. Nie zgadujemy niewidocznych cen/modów/celów.
- Dokładne warianty/ID, reguły nowych kart, wersja klienta i część zdolności
  pozostają nieznane. Interakcja przycisku nie jest pełną zgodnością z TavernGym.
- Brak wystarczających rzeczywistych obrazów ręki z wieloma kartami i
  końcowego ekranu meczu. Obsługa wielu slotów jest sprawdzona na atrapach,
  nie przedstawiana jako walidacja na prawdziwej wielokartowej ręce.
- Za mały niezależny materiał testowy do wiarygodnej oceny uogólniania.
- Część odczytów jest za stara po przetworzeniu do ewentualnego wykonania.
- Automatyczne wejście do oficjalnego klienta pozostaje wyłączone zgodnie
  z zadaniem. **W tej sesji nie rozegrano prawdziwego meczu.**

Wszystkie możliwe tu testy i poprawki wykonano bez proszenia o nowe dane.
Pozostałych faktów nie da się uczciwie wydedukować z dostępnych obrazów.

## 6. Jedna komenda następnego testu live

W katalogu `C:\Users\Kacper\Desktop\HearhstoneAI\AutoTavern`:

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1 --max-errors 5 --card-zones hand shop
```

Program **nie uruchamia gry i nie klika**. Analizuje widoczne, aktywne okno
Hearthstone, zapisuje nową sesję i pokazuje w jej `ranking.html`/panelu
propozycje, blokady i stan cyklu. Identyfikacja rodziny karty obejmuje tutaj
rękę/sklep dla ograniczenia opóźnienia; geometria wszystkich stref jest
zawsze analizowana. Pełną identyfikację planszy można wybrać dodając board.
Zatrzymanie: Ctrl+C lub plik STOP w wypisanym katalogu sesji.

Ponowna analiza plików nie wymaga gry:
`--mode diagnostic --replay-session runs/first_match/NAZWA_SESJI`.

### Integralność modeli

SHA256 zachowane przed/po pracy:

- `hearthstone_ppo_best.pt`: `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`
- BC+GRU `student.pt`: `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`

Istniejących zdjęć, danych i checkpointów nie nadpisano. Nowe wyniki mają
oddzielne katalogi sesji; zmieniano kod, profil diagnostyczny i testy.
