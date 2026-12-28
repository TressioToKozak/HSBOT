
import taverngym
import time
from collections import Counter

LICZBA_PARTII = 100
wyniki = Counter()
start = time.time()

for numer in range(1, LICZBA_PARTII + 1):
    game = taverngym.Game(seed=numer)

    while not game.is_over():
        for seat in range(game.num_players):
            if game.needs_action(seat):
                game.step(seat, game.bot_action(seat))

    miejsca = list(game.placements())

    # Obserwujemy wyniki gracza na miejscu 0.
    wyniki[miejsca[0]] += 1

    print(f"Partia {numer}/{LICZBA_PARTII} | Miejsce: {miejsca[0]}")

print("\n=== WYNIKI ===")
for miejsce in range(1, 9):
    print(f"Miejsce {miejsce}: {wyniki[miejsce]} razy")

srednia = sum(
    miejsce * liczba
    for miejsce, liczba in wyniki.items()
) / LICZBA_PARTII

top4 = sum(wyniki[i] for i in range(1, 5))

print(f"\nSrednie miejsce: {srednia:.2f}")
print(f"Top 4: {top4}%")
print(f"Czas: {time.time() - start:.1f} sekund")
