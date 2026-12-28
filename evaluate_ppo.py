import os
import json
import numpy as np
import torch
import torch.nn as nn
import taverngym
from collections import Counter

GAMES = int(os.getenv("EVAL_GAMES", "200"))
if GAMES <= 0:
    raise ValueError("EVAL_GAMES musi byc dodatnie")
SEED_BASE = int(os.getenv("EVAL_SEED_BASE", "70000"))
torch.set_num_threads(1)

checkpoint = torch.load(
    "hearthstone_teacher_v2.pt",
    map_location="cpu",
    weights_only=False
)

class HearthstoneAI(nn.Module):
    def __init__(self, num_features, num_cards,
                 num_actions, card_vocab, embed_size):
        super().__init__()
        self.embedding = nn.Embedding(
            card_vocab, embed_size
        )
        self.network = nn.Sequential(
            nn.Linear(
                num_features + num_cards * embed_size,
                256
            ),
            nn.ReLU(),
            nn.Linear(256, 128),
            nn.ReLU(),
            nn.Linear(128, num_actions)
        )
        self.value = nn.Sequential(
            nn.Linear(
                num_features + num_cards * embed_size,
                128
            ),
            nn.ReLU(),
            nn.Linear(128, 1)
        )        

    def forward(self, features, cards):
        embedded = self.embedding(cards)
        combined = torch.cat(
            [features, embedded.flatten(start_dim=1)],
            dim=1
        )
        return self.network(combined)


model = HearthstoneAI(
    checkpoint["num_features"],
    checkpoint["num_cards"],
    checkpoint["num_actions"],
    checkpoint["card_vocab"],
    checkpoint["embed_size"]
)

ppo_checkpoint = torch.load(
    os.getenv(
        "PPO_CHECKPOINT",
        "hearthstone_ppo_v1.pt"
    ),
    map_location="cpu",
    weights_only=True
)

model.load_state_dict(ppo_checkpoint["model"])
model.eval()

print(
    "Testujemy PPO po partii:",
    ppo_checkpoint["episode"]
)

mean = checkpoint["feature_mean"]
std = checkpoint["feature_std"]

results = Counter()
action_counts = Counter()

print("=== TEST NOWEGO AI ===", flush=True)
print("Model z epoki:", checkpoint["epoch"])

with torch.inference_mode():
    for game_id in range(GAMES):
        game = taverngym.Game(seed=SEED_BASE + game_id)

        steps = 0

        while not game.is_over():
            for seat in range(game.num_players):
                if not game.needs_action(seat):
                    continue

                if seat != 0:
                    action = int(game.bot_action(seat))
                else:
                    raw_features, raw_cards = game.observe(seat)

                    features = np.frombuffer(
                        raw_features, dtype="<f4"
                    ).copy()

                    cards = np.frombuffer(
                        raw_cards, dtype="<i4"
                    ).astype(np.int64)

                    cards = np.where(
                        cards >= 0,
                        cards % checkpoint["card_vocab"],
                        0
                    )

                    features = np.nan_to_num(
                        features, nan=0.0,
                        posinf=10.0, neginf=-10.0
                    )

                    features = np.clip(features, -10, 10)
                    features = np.clip(
                        (features - mean) / std, -5, 5
                    )

                    x = torch.tensor(
                        features, dtype=torch.float32
                    ).unsqueeze(0)

                    c = torch.tensor(
                        cards, dtype=torch.long
                    ).unsqueeze(0)

                    mask = np.frombuffer(
                        game.legal_mask(seat),
                        dtype=np.uint8
                    ).astype(bool)

                    if not mask.any():
                        raise RuntimeError(
                            "Brak legalnych akcji"
                        )

                    logits = model(x, c)[0]
                    logits = logits.masked_fill(
                        ~torch.from_numpy(mask), -1e9
                    )

                    action = int(logits.argmax().item())
                    action_counts[
                        taverngym.action_name(action)
                    ] += 1

                game.step(seat, action)
                steps += 1

                if steps > 20000:
                    raise RuntimeError(
                        "Przekroczono limit akcji"
                    )

        place = int(game.placements()[0])
        results[place] += 1

        if (game_id + 1) % 10 == 0:
            print(
                f"Partie: {game_id + 1}/{GAMES}",
                flush=True
            )

average = sum(
    place * count for place, count in results.items()
) / GAMES

top4 = sum(results[p] for p in range(1, 5))

print("\n=== WYNIKI NOWEGO AI ===")

for place in range(1, 9):
    print(f"Miejsce {place}: {results[place]}")

print(f"Srednie miejsce: {average:.2f}")
print(f"Top 4: {top4 / GAMES * 100:.1f}%")

print("\n=== NAJCZESTSZE AKCJE ===")
for name, count in action_counts.most_common(12):
    print(f"{name}: {count}")

print("METRICS_JSON=" + json.dumps({
    "games": GAMES, "seed_base": SEED_BASE,
    "average_place": average, "top4_percent": top4 / GAMES * 100,
    "placements": dict(results), "policy": "greedy", "seat": 0
}, sort_keys=True))
