
import numpy as np
import torch
import torch.nn as nn
import taverngym

torch.set_num_threads(4)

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

print("Wczytano model z partii:",
      checkpoint["episode"])


def evaluate(mode, games=100):
    rewards = []
    rng = np.random.default_rng(123)

    with torch.no_grad():
        for i in range(games):
            env = taverngym.BattlegroundsEnv(
                seed=10000 + i
            )
            obs, info = env.reset()
            done = False
            total_reward = 0.0

            while not done:
                legal = np.flatnonzero(
                    obs["action_mask"]
                )

                if mode == "random":
                    action = int(rng.choice(legal))
                else:
                    features = np.asarray(
                        obs["features"],
                        dtype=np.float32
                    )
                    features = np.nan_to_num(
                        features,
                        nan=0.0,
                        posinf=10.0,
                        neginf=-10.0
                    )
                    features = np.clip(
                        features, -10, 10
                    )

                    x = torch.from_numpy(features)
                    logits = model(x)

                    mask = torch.as_tensor(
                        obs["action_mask"],
                        dtype=torch.bool
                    )

                    logits = logits.masked_fill(
                        ~mask, -1e9
                    )

                    action = int(
                        logits.argmax().item()
                    )

                obs, reward, terminated, truncated, info = (
                    env.step(action)
                )

                total_reward += float(reward)
                done = terminated or truncated

            rewards.append(total_reward)

    print(
        f"{mode}: "
        f"srednia nagroda = {np.mean(rewards):.3f}"
    )

    return rewards


print("\n=== TEST 100 PARTII ===")
evaluate("model")
evaluate("random")
