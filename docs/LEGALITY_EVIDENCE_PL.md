# Dowody legalności w AutoTavern

Obserwator zapisuje fakty z aktualnych pikseli oraz hipotezy rozpoznawania. Kontrakt konkretnej interakcji UI i maska TavernGym mają oddzielne znaczenie. Rekomendacja w trybie DRY_RUN przechodzi istniejącą bramkę świeżości, legalności, zgodności wersji oraz geometrii.

| Warunek | Dowód dostępny z obrazu | Dane brakujące lub wymagające silnika |
|---|---|---|
| Faza i modal | Napis walki, nagłówek wyboru, przyciski sklepu i odznaki mogą potwierdzić scenę. Widoczna karta poza slotem może zablokować interakcję. | Brak wykrytego modalu nie potwierdza pustej kolejki wyborów. |
| `rules.needs_action` | Faza i potwierdzony aktywny przycisk pozwalają opisać pojedynczą interakcję UI. | TavernGym wylicza flagę z fazy, życia gracza, końca tury oraz stosu oczekujących wyborów. |
| `rules.pending` | Rozpoznany modal lub podgląd jest odrębnym dowodem wizualnym. | Typ, kolejność i brak oczekujących wyborów lub celów wynikają ze stosu `Player.pending`. |
| `rules.action_cap_reached` | Brak zwalidowanego odczytu HUD. | `actions_this_turn`, `uncapped` oraz `RulesConfig.turn_action_caps`. |
| `rules.skipping` | Przycisk może być nieaktywny z wielu powodów. | Flaga `Player.skipping` zależy od efektu bohatera i tury. |
| Złoto, koszt i przyciski | Zgodny OCR HUD, aktualna cyfra kosztu i skalibrowany aktywny przycisk. Refresh oraz Upgrade wymagają też potwierdzenia dostępnych środków. Freeze wymaga potwierdzonego kosztu 0. | Niewidoczne modyfikatory ceny, darmowe użycia i nieodczytane blokady pozostają nieznane. Cena katalogowa nie jest ceną bieżącą. |
| Zakup i sprzedaż | Potwierdzony slot, typ obiektu, geometria i widoczny aktualny koszt, jeśli występuje. Przy zakupie potrzeba także miejsca w ręce i środków. | Sam obrys nie potwierdza, że konkretną kartę można kupić lub sprzedać. Potrzebny jest bezpośredni dowód dla interakcji. |
| Play | Potwierdzona liczebność planszy pozwala odrzucić pozycję wstawienia poza zakresem. Dla zwykłego stronnika przy pięciu jednostkach zakres to 0–5. | Tożsamość rodziny nie rozstrzyga wariantu, blokady, grywalności, ceny ani wymagań celu. Zgodna geometria nie wystarcza do zatwierdzenia ruchu. |
| Wybór bohatera lub karty | Widoczne dostępne opcje i ich aktualna geometria mogą dać kontrakt wyboru opcji UI. | Kolejność natywnych opcji, wymagane potwierdzenia i skutek wyboru wymagają osobnego dowodu. |
| Czekanie | Obserwacja zakupów lub walki może uzasadnić polecenie `wait`. | Czekanie nie potwierdza dostępności natywnej akcji EndTurn. |
| Geometria i świeżość | Aktualny rozmiar okna, kalibracja, identyfikator klatki oraz współrzędne w jej granicach. | Sam poprawny punkt na obrazie nie potwierdza legalności. Limit wieku klatki live wynosi 5 s. |

Na ośmiu klatkach sesji `20261106_104700_9843bd6d` wszystkie cztery flagi silnika pozostały nieznane. Diagnostyka logowa może dostarczyć dowód konkretnej opcji klienta po powiązaniu go z bieżącym obrazem. Taki dowód nie odtwarza natywnych flag TavernGym.

Implementacja kontraktów jest w `hs_observer/client_actions.py`, częściowej maski w `hs_observer/legal.py`, a źródeł flag silnika w `crates/taverngym/src/actions.rs`.
