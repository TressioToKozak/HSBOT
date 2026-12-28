
import numpy as np
import taverngym
from collections import Counter
from pathlib import Path

GAMES = 1000
OUTPUT = Path("teacher_data.npz")

features_data = []
cards_data = []
masks_data = []
actions_data = []
game_ids = []

placements = Counter()

print("=== ZBIERANIE DANYCH NAUCZYCIELA ===", flush=True)

for game_id in range(GAMES):
    game = taverngym.Game(seed=100000 + game_id)
    steps = 0

    while not game.is_over():
        for seat in range(game.num_players):
            if not game.needs_action(seat):
                continue

            action = int(game.bot_action(seat))

            # Zapisujemy decyzje gracza 0.
            if seat == 0:
                raw_features, raw_cards = game.observe(seat)

                features = np.frombuffer(
                    raw_features, dtype="<f4"
                ).copy()

                cards = np.frombuffer(
                    raw_cards, dtype="<i4"
                ).copy()

                mask = np.frombuffer(
                    game.legal_mask(seat),
                    dtype=np.uint8
                ).astype(bool)

                if len(features) != taverngym.OBS_FLOATS:
                    raise RuntimeError("Zly rozmiar features")

                if len(cards) != taverngym.OBS_CARDS:
                    raise RuntimeError("Zly rozmiar cards")

                if len(mask) != taverngym.N_ACTIONS:
                    raise RuntimeError("Zly rozmiar maski")

                if not mask[action]:
                    raise RuntimeError(
                        f"Nauczyciel wybral nielegalna akcje: {action}"
                    )

                features_data.append(features)
                cards_data.append(cards)
                masks_data.append(mask)
                actions_data.append(action)
                game_ids.append(game_id)

            game.step(seat, action)
            steps += 1

            if steps > 20000:
                raise RuntimeError("Limit akcji przekroczony")

    place = int(game.placements()[0])
    placements[place] += 1

    if (game_id + 1) % 10 == 0:
        print(
            f"Partie: {game_id + 1}/{GAMES} | "
            f"Przyklady: {len(actions_data)}",
            flush=True
        )

np.savez_compressed(
    OUTPUT,
    features=np.stack(features_data).astype(np.float32),
    cards=np.stack(cards_data).astype(np.int32),
    masks=np.stack(masks_data),
    actions=np.array(actions_data, dtype=np.int64),
    game_ids=np.array(game_ids, dtype=np.int32)
)

average_place = sum(
    place * count for place, count in placements.items()
) / GAMES

top4 = sum(placements[p] for p in range(1, 5))

print("\n=== GOTOWE ===")
print("Partie:", GAMES)
print("Przyklady decyzji:", len(actions_data))
print("Srednie miejsce nauczyciela:", round(average_place, 2))
print("Top 4:", f"{top4 / GAMES * 100:.1f}%")
print("Zapisano:", OUTPUT.resolve())
