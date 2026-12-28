# Wynik diagnostyki rzeczywistej partii — 4 listopada 2026

Późniejsza aktualizacja: ogólne odrzucanie Duetów zastąpiono opcjonalną analizą wspólnych własnych akcji. Poniższy opis dotyczy pierwotnego przebiegu; jego log jest teraz użyteczny także do oceny Buy/Sell/Play. Wyniki i ograniczenia: [wspólne akcje Duetów](SHARED_ACTIONS_DUOS_2026-11-04.md).

## Zapis

Sesja: `runs/live_log_20261104_3d904697/20261104_122312_df881a2b`.

Zapisano 214 oryginalnych klatek z raportami, panelami i rankingiem. Pierwsza klatka: 12:23:22, ostatnia: 12:53:14 czasu polskiego. Proces zakończył zapis po około 30 minutach, bez wysłania wejścia. Po wiadomości użytkownika dodano plik STOP; proces był już zakończony. Nie oznacza to zapisu kompletnego meczu: ostatnia klatka pokazuje walkę, nie ekran wyniku.

Rozpoznane fazy: 94 zakupy, 97 walka, 5 dodatkowy wybór, 18 nieznanych. Liczba raportów z potwierdzonym odczytem: złoto 23, HP 34, pancerz 80, poziom karczmy 59. Są to statusy programu, nie ręcznie oznaczona dokładność OCR. W walce złoto i karczma są celowo oznaczane jako nieznane.

## Dlaczego integracja logowa nie proponowała aktywnych ruchów

Dzisiejszy log zawiera **GT_BATTLEGROUNDS_DUO**. Obejrzana ostatnia klatka także pokazuje pary graczy i kartę przekazywania. To rzeczywista partia Duetów, a nie obsługiwany przez nasz kontrakt tryb solo.

Audyt istniejącego logu: 856 929 wierszy, 319 pakietów odrzuconych przez filtr trybu, zero przyjętych pakietów solo. Raport: `runs/power_options/bg_options_d4b9aab2d9/report.json`. Log początkowo miał 0 bajtów, ale później urósł do ponad 114 MB — nie był pusty przez cały test.

W zarejestrowanych raportach powód blokady logowej to 204 razy `no_post_start_complete_option_packet` i 10 razy odczyt zaległych danych. Komunikat nie odróżniał braku pakietu od odrzuconego trybu. Nie wolno na tej podstawie wnioskować, że klient nie zapisywał opcji.

Wybór z samego obrazu ograniczał się do oczekiwania/obserwacji lub braku rekomendacji. Ścieżka log + obraz nie wybrała żadnej akcji. Żadnych kliknięć nie wysłano. Nie jest to autonomicznie rozegrany mecz.

## Poprawka po analizie

`PowerLogTail` raportuje teraz wykryty tryb oraz liczbę odrzuconych/niekompletnych pakietów. Dla Duetów podaje wprost `unsupported_game_mode_GT_BATTLEGROUNDS_DUO`. Nie włączono Duetów przez usunięcie filtra: wymagałyby obsługi innego kontraktu, współgracza, przekazywania i wspólnych zasobów.

Testy po poprawce: **34 testy modułów live_log i power_options zaliczone**, 15,52 s. Dodano regresję, która wymaga jawnego komunikatu o Duetach i braku kandydatów. Poprzednia pełna regresja przed tą poprawką: 419 testów i 20 podtestów; nie przedstawiamy jej jako ponownego przebiegu po zmianie.

## Następny krok

Zapis nadaje się do dalszych poprawek wykrywania obrazu offline, ale nie do potwierdzenia zgodności agenta solo z aktualną partią. Następny test dotychczasowej integracji należy przeprowadzić w zwykłej Ustawce solo. Zachowano wszystkie zebrane klatki, dane i modele. Nie zmieniano konfiguracji klienta ani nie trenowano modelu.
