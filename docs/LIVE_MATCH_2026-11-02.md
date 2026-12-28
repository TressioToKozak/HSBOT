# Diagnostyka rzeczywistej partii — 2026-11-02

Zapis zatrzymano plikiem STOP po zgłoszeniu końca partii. Dziennik głównej
sesji potwierdza session_end, input_sent=false, frames=232. Nie wysyłano
kliknięć; wynik partii nie jest wynikiem autonomicznej gry modelu.

## Pokrycie

| Sesja | Klatki | Czas lokalny Europe/Warsaw | Uwagi |
|---|---:|---|---|
| 20261102_120758_bf2c72c4 | 13 | 12:08:05–12:09:02 | Zatrzymana po pięciu utratach aktywnego okna |
| 20261102_121037_d8c9ef82 | 232 | 12:10:44–12:32:56 | Proces w tle, zakończony po STOP |

Łącznie 245 przeanalizowanych screenshotów. To nie film ani ciągły zapis:
między sesjami jest przerwa, a dzienniki zawierają odpowiednio 5 i 70
nieudanych prób przechwycenia z powodu nieaktywnego/niewidocznego okna.

Ostatni obraz `frame_00283.png` pokazuje **„1. miejsce!”**. Zakończenie
i miejsce potwierdzono przez bezpośrednią inspekcję obrazu przez asystenta.
Automatyczny obserwator tego ekranu nie potwierdził jako game_over.
Nie dopisano ręcznej oceny do jego rozpoznanych faktów ani maski legalności.

## Wyniki głównej sesji, 232 klatki

- Potwierdzona faza shopping: 66; combat: 6; niepotwierdzona: 160.
- Potwierdzony odczyt złota: 120; zdrowia: 53; pancerza: 24; poziomu: 39.
- Cena refresh potwierdzona na 43 klatkach; upgrade na 7; freeze na 70.
- Kontrakt Freeze potwierdzony na 25 klatkach. Brak pełnego potwierdzenia
  Buy, Play, Sell, Refresh lub Upgrade w tej sesji.
- Końcowy selektor: WaitUntilCombat 66 razy, ObserveCombat 6 razy,
  brak potwierdzonego wyboru na 160 klatkach. Potwierdzony Freeze nie był
  wymuszany jako uniwersalny ruch awaryjny.
- Mediana analizy obrazu: 3,03 s; maksimum: 9,39 s. Na 51 klatkach
  bramka wskazała wiek obrazu powyżej 5 sekund.
- Cykl: 57 nowych propozycji diagnostycznych, 30 niezmienionych stanów,
  139 wstrzymań przy niepewności, 6 obserwacji walki. Żaden z tych liczników
  nie oznacza wykonanej akcji w kliencie.
- 222 klatki miały co najmniej jeden brak rozpoznania. To liczba klatek
  z brakami, nie liczba całkowicie bezużytecznych obrazów.

W pierwszej sesji rozpoznano fazę wyboru bohatera na 6 klatkach,
a selektor 5 razy wskazał Choose(1), z OCR nazwy „Mistrz Nguyen” oznaczonym
jako niepewny. Nie potwierdza to faktycznego wyboru/akceptacji przez model.

## Wniosek

Mamy nowy rzeczywisty materiał od wyboru bohatera do ekranu wyniku, choć
z przerwami w przechwytywaniu. Nie mamy jeszcze działającego agenta
wykonującego pełną partię: w głównej sesji model nie uzyskał potwierdzonego
aktywnego wyboru zamiast oczekiwania/obserwacji.

Najpilniejsze dalsze poprawki na tym materiale:

1. Uogólnienie faz: 160/232 klatki bez potwierdzenia fazy blokują dalszą analizę.
2. Rozpoznawanie ekranu miejsca i game_over — mamy już rzeczywisty pozytywny obraz.
3. Analiza przejść Buy/Play/Sell i warunków ich kontraktów, z oddzieleniem
   widocznych faktów od nieznanych wymagań; bez oznaczania całej partii
   jako poprawnej na podstawie samego końcowego ekranu.
4. Zachowanie części tej nowej partii do oceny regresji, z jawnym oznaczeniem
   wspólnego epizodu; nie rozdzielać podobnych klatek jako niezależnych gier.

## Dowody

- Statystyki: `runs/live_match_analysis_20261102/summary.json`.
- Główna sesja: `runs/first_match/20261102_121037_d8c9ef82/`.
- Finał: `runs/first_match/20261102_121037_d8c9ef82/frame_00283.png`.
- Wcześniejszy wybór bohatera: `runs/first_match/20261102_120758_bf2c72c4/`.
- Log procesu w tle: `runs/diagnostic_20261102_1f92a286/` (stderr pusty).

W tej analizie nie uruchamiano treningu, nie zmieniano modeli, źródłowych
obrazów ani istniejących raportów obserwatora. Zapisano wyłącznie nowe podsumowanie.
