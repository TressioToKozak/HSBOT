# Stan wykonania autonomicznego — 2026-11-01

Nowsza integracja diagnostyczna z `first_hs_match.py` jest opisana w
[DIAGNOSTIC_EXECUTION_PL.md](DIAGNOSTIC_EXECUTION_PL.md). Poniższy raport
opisuje wcześniejszy etap, przed podłączeniem bramki wykonawcy.

Użytkownik doprecyzował: zwykły oficjalny klient Ustawki, osiem osób online.
Nie wskazano oddzielnego trybu testowego. Automatyzacja pozostaje sprzeczna
z zasadami Blizzarda bez wyraźnej autoryzacji. Nie zmieniano zabezpieczeń.

Sprawdzenie okien przez `computer-use` nie zwróciło okna Hearthstone.
Nie uruchamiano meczu ani nie wykonywano wejścia w innych oknach.

Dodane elementy:

- `hs_observer/sky_mouse.mjs`: kliknięcie/przeciągnięcie przez oficjalne API
  narzędzia Computer Use, na aktualnym obiekcie okna i identyfikatorze zrzutu.
  Po wejściu pobiera nowy stan. Współrzędne muszą pochodzić z potwierdzonej
  geometrii aktualnego okna; nie wpisano przybliżonych punktów na stałe.
- `hs_observer/action_execution.py`: jednorazowa transakcja ruchu; blokada
  starej klatki, ręcznej maski i oracle; kontrola efektu kupna/sprzedaży/
  zagrania stronnika/ulepszenia oraz przejścia zakupów do walki. Sama animacja
  lub zmiana pikseli nie potwierdza sukcesu. Niepotwierdzone wejście nie jest
  ponawiane. Pozostałe efekty pozostają niezweryfikowane.
- `autonomous_loop`: obserwacja → decyzja → wykonanie → weryfikacja →
  następna decyzja, bez pytań do użytkownika. Przy braku potwierdzonej akcji
  zatrzymuje się z przyczyną. Wymaga podłączenia transportu i percepcji;
  nie jest samodzielnym programem gotowym na cały prawdziwy mecz.

Testy: 10 Python + 4 Node przeszły. Transport był atrapą; nie poruszano myszą
w prawdziwej grze. Syntetyczna sekwencja zakupów → walki → końca potwierdza
działanie pętli bez człowieka, ale nie dowodzi ukończenia prawdziwej partii.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_action_execution.py
node --test tests/test_sky_mouse.mjs
```

Brakujące elementy do rzeczywistej autonomicznej partii:

1. Uruchomiony i dostępny klient oraz walidacja geometrii jego okna.
2. Obserwator nadal nie potwierdza slotów, pełnej ręki i legalności ruchów.
   Obecny BC analizuje obraz częściowy, ale nie wystawia wtedy legalnej akcji.
3. Mapowanie potwierdzonej akcji na punkty myszy musi zostać sprawdzone na
   bieżącym układzie klienta, łącznie z wyborem bohatera i celów.
4. Trzeba podłączyć transport Computer Use do procesu obserwatora i sprawdzić
   skutki na kliencie. Dziś `first_hs_match.py` nadal ma tryb ręczny; nie dodano
   pozornej flagi autonomii, która i tak zatrzymywałaby się na pierwszej klatce.

Nie zmieniono modeli, nie uruchomiono treningu i nie pobrano bazy kart.
