
import numpy as np
import torch
import torch.nn as nn
import taverngym
from collections import Counter

torch.set_num_threads(1)

class BattlegroundsAI(nn.Module):
    def __init__(self, inputs, actions):
        super().__init__()
        self.network = nn.Sequential(
            nn.Linear(inputs, 128),
            nn.ReLU(),
            nn.Linear(128, 128),
            nn.ReLU(),
            nn.Linear(128, actions)
        )

    def forward(self, x):
        return self.network(x)


checkpoint = torch.load(
    "hearthstone_ai.pt",
    map_location="cpu",
    weights_only=True
)

model = BattlegroundsAI(
    checkpoint["input_size"],
    checkpoint["action_size"]
)
model.load_state_dict(checkpoint["model"])
model.eval()

licznik = Counter()
nagrody = []
zakonczenia = Counter()

with torch.no_grad():
    for nr in range(1):
        env = taverngym.BattlegroundsEnv(
            seed=30000 + nr
        )
        obs, info = env.reset()
        done = False
        reward_sum = 0.0

        steps = 0
        while not done:
            features = np.asarray(
                obs["features"], dtype=np.float32
            )
            features = np.nan_to_num(
                features,
                nan=0.0,
                posinf=10.0,
                neginf=-10.0
            )
            features = np.clip(features, -10, 10)

            mask = torch.as_tensor(
                obs["action_mask"], dtype=torch.bool
            )
            logits = model(
                torch.from_numpy(features)
            )
            logits = logits.masked_fill(
                ~mask, -1e9
            )       

            action = int(logits.argmax().item())
            licznik[action] += 1

            obs, reward, terminated, truncated, info = (
                env.step(action)
            )

            reward_sum += float(reward)
            done = terminated or truncated

        steps += 1

        if steps % 100 == 0:
            print(f"Wykonano {steps} akcji...", flush=True)

        if steps >= 1000:
            print("Przerwano po 1000 akcjach.")
            break

        nagrody.append(reward_sum)
        zakonczenia[
            "truncated" if truncated else "terminated"
        ] += 1

print("\n=== NAJCZESTSZE AKCJE AI ===")
for action, count in licznik.most_common(15):
    print(
        f"{taverngym.action_name(action)}: "
        f"{count} razy"
    )

print("\n=== PODSUMOWANIE ===")
print("Srednia nagroda:", round(np.mean(nagrody), 3))
print("Liczba akcji:", sum(licznik.values()))
print("Zakonczenia:", dict(zakonczenia))
