# Obserwator + przyrostowy Power.log + BC/GRU

## Co działa

`first_hs_match.py --power-log ...` uruchamia dodatkową ścieżkę diagnostyczną. Czyta istniejący plik, nie zmienia konfiguracji Hearthstone i nie ma transportu wejścia. Pozostała analiza obrazu działa tak jak wcześniej. Panel i `ranking.html` rozróżniają wynik samego obrazu od wyniku log + ekran.

`hs_observer/live_log.py` zawiera:

- `PowerLogTail`: ograniczony odczyt przyrostowy, kontekst od początku pliku, bez traktowania wpisów sprzed startu jako świeżych. Nagłówek nowego pakietu musi zaczynać się po początkowym EOF. EOF nie domyka pakietu ani urwanej linii. Zmiana pliku, prefiksu lub skrócenie resetuje kontekst. Niepełny odczyt, brak pliku, nowa niekompletna opcja i unieważniony pakiet blokują propozycję.
- `LogScreenBridge`: zgodność aktualnej potwierdzonej fazy zakupów, minimum dwóch bieżących ID/rodzin na potwierdzonych pozycjach oraz brak sprzeczności liczebności. Nie korzysta z zatrzymanych w pamięci tożsamości jako świeżego dowodu. Zasłonięty ekran i przejściowa interakcja blokują propozycję.
- Ranking 245 akcji z dotychczasowego BC+GRU. Wybrany kandydat musi występować w obsługiwanej opcji klienta oraz mieć potwierdzoną obecną kartę, pozycję i mapowanie geometrii. Log może dostarczyć dokładne ID zgodne z rozpoznaną rodziną; wtedy raport wyraźnie oznacza wariant jako niepotwierdzony wizualnie. Nie zmienia to odczytu obrazu na sztucznie potwierdzony.
- Przeliczenie kanonicznych współrzędnych strefy na piksele okna przez istniejące `Calibration`, `slot_geometry` i `preview`. Położenie względem pulpitu pozostaje nieznane bez odpowiednich metadanych. Nie wolno interpretować lokalnego bbox karty jako współrzędnych całego ekranu.
- Brak ponawiania propozycji z tego samego pakietu lub niezmienionego obrazu. Po propozycji wymagany jest pasujący aktor, cel i przejście encji. Inne nowe opcje bez potwierdzonego skutku powodują zatrzymanie. Przekroczenie czasu nie uruchamia ponowienia. Zgodny skutek nie jest przypisywany botowi — diagnostyka nie wysyła wejścia.

Świeżość jest ograniczona lokalnym czasem odebrania pakietu (15 s), czasem analizy klatki (15 s) i kolejnością przechwytywania. Pakiet odebrany dopiero po rozpoczęciu przechwytywania wymaga następnej klatki. To nie jest potwierdzenie aktualności zegara serwera ani uprawnienie do wykonania akcji. Ręczny dopisek lub opóźniony zrzut archiwalnego logu nie może służyć jako dowód autonomii.

## Faktyczne sprawdzenia

1. Istniejący rzeczywisty log `Hearthstone_2026_11_03_00_59_30/Power.log`: czytnik odczytał 29 pakietów, doszedł do EOF i zwrócił `no_post_start_complete_option_packet`. Stary zapis nie został uznany za bieżące polecenie.
2. Odtworzenie 34 rzeczywistych klatek i wcześniej ustalonego powiązania historycznego: jedna propozycja **Buy(1), akcja 9, BGS_119, encja 401**, klatka źródłowa 2688 (89,6 s). Rodzina karty pochodzi z obrazu, dokładne ID z powiązanego logu. Źródło i cel zakupu mają mapowanie geometryczne. Wykonanie pozostaje wyłączone.
3. Pozostałe klatki: 20 niejednoznacznych synchronizacji, 2 zasłonięcia/interakcje przejściowe, 9 bez dwóch aktualnych kotwic ID, 1 oczekiwanie na zdarzenie i skutek, 1 zatrzymanie po nowych opcjach bez zgodnego skutku. Program nie podmienił oczekiwanej akcji ani nie zamroził sklepu awaryjnie.
4. Tożsamość wariantu nie jest wyprowadzana z grafiki wbrew jej statusowi. Złoto i ceny nie są uzupełniane wymyślonymi wartościami. Niewspierane akcje nie stają się legalne przez wysoką ocenę modelu.

Raport odtworzenia: `runs/log_bridge_replays/log_bridge_14ffb1a9df/report.json`. Narzędzie `replay_log_bridge.py` jawnie używa syntetycznego czasu odbioru. Nie potwierdza świeżości live, nie jest niezależną walidacją synchronizacji i nie przedstawia archiwalnego ruchu jako działania bota.

Testy obejmują też rzeczywisty istniejący model na jawnych atrapach oraz pełne podłączenie do `diagnostic_run` z podstawionym przechwytywaniem zapisanego obrazu. Nie wykonywano przechwytywania oficjalnego klienta podczas tych testów. Końcowa regresja: **419 testów i 20 podtestów zaliczonych**, bez błędów, 123,29 s. Dodano 21 testów względem poprzedniego wyniku 398. Log: `runs/live_log_bridge_final_tests_20261104.log`.

Propozycja Buy jest **diagnostyczna, nie w pełni potwierdzona do wykonania**. Zgodność ID, źródła, geometrii i opcji nie uzupełnia brakujących warunków interfejsu, cen lub niepewnego czasu synchronizacji. Pole `accepted` w dodatkowym rankingu oznacza przejście filtra kandydatów tej diagnostyki, nie pełny dowód legalności. Raport zawsze zachowuje `executable=false`, `input_sent=false` i `full_mask_known=false`. Ocenianą klatkę obejrzano: karta źródłowa jest w sklepie, a przeliczenie wskazuje źródło około (959; 396,78) i punkt w obszarze ręki około (858,21; 999,42) w pikselach obrazu. Żaden z tych punktów nie został użyty do sterowania.

## Ograniczenia i następny test

Nie wszystkie akcje mają mapowanie źródła i celu. Samo logowe Play nie wystarcza do potwierdzenia miejsca zagrania lub wymaganych celów. Refresh/Freeze pozostają zablokowane w tej ścieżce, jeśli nie mają powiązania przycisku z aktualnym obrazem. Nie ma automatycznego zamrażania ani wymyślonej akcji końca tury. Wyboru bohatera i ekranów dodatkowych nie uznaje się za fazę zakupów.

Po sprzeczności lub niepotwierdzonej zmianie stanu potrzebna jest nowa bezpieczna sesja diagnostyczna; program nie kasuje blokady po samym upływie czasu. Nowa gra/perspektywa resetuje historię GRU i oczekującą propozycję. Przy nowym katalogu sesji klienta należy ponownie uruchomić komendę, aby wybrała nowy plik. Samej zmiany pliku pod istniejącą ścieżką czytnik pilnuje automatycznie.

Nie rozegrano autonomicznej partii. Do dalszej integracji potrzebny jest test parowania świeżych klatek i pakietów podczas normalnej rozgrywki oraz obsługa brakujących wyborów/celów. Ta wersja nie wysyła żadnych kliknięć i nie przekazuje nowych kandydatów do wykonawcy.

## Jedna komenda późniejszej diagnostyki live

W katalogu projektu, przy już uruchomionym przez użytkownika Hearthstone. Nie uruchamia gry. Wybiera najnowszy istniejący `Power.log`; bez nowego kompletnego pakietu pozostanie zablokowana.

```powershell
.\.venv\Scripts\python.exe first_hs_match.py --mode diagnostic --continuous --duration 1800 --interval 1 --delay 5 --power-log ((Get-ChildItem -LiteralPath 'C:\Program Files (x86)\Hearthstone\Logs' -Filter Power.log -File -Recurse | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName)
```

Zatrzymanie: Ctrl+C albo utworzenie pliku `STOP` w nowym katalogu sesji wypisanym przez program. Tam znajdują się `events.jsonl`, `latest.json`, `panel.html`, `ranking.html`, oryginalne klatki oraz raporty. Każda sesja ma nowy katalog.

Odtworzenie offline (nowy raport, bez klienta):

```powershell
.\.venv\Scripts\python.exe replay_log_bridge.py --alignment runs/synchronized_replays/synchronized_757a2b75d7/report.json
```

Nie trenowano modelu, nie pobierano kart, nie uruchamiano Hearthstone, nie zmieniano konfiguracji ani checkpointów. SHA256 BC+GRU: `fd0d77ecee3f29236a5704ee19219fc0f586a63893eebde20331f1a9900c68b1`; PPO: `085bdb158f35157481f96e2dcd56b95abe25c7f969a63b65f3c1666667dd6ac0`.
