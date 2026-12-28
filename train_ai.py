
import numpy as np
import torch
import torch.nn as nn
from torch.distributions import Categorical
import taverngym

# Konfiguracja
EPISODES = 200
LEARNING_RATE = 0.0001
torch.set_num_threads(4)
torch.manual_seed(42)
np.random.seed(42)

device = torch.device("cpu")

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


def features_to_tensor(obs):
    features = np.asarray(
        obs["features"], dtype=np.float32
    )
    features = np.nan_to_num(
        features, nan=0.0, posinf=10.0,
        neginf=-10.0
    )
    features = np.clip(features, -10, 10)

    return torch.from_numpy(features).to(device)


env = taverngym.BattlegroundsEnv(seed=42)
obs, info = env.reset()

input_size = len(obs["features"])
action_size = len(obs["action_mask"])

model = BattlegroundsAI(
    input_size, action_size
).to(device)

optimizer = torch.optim.Adam(
    model.parameters(), lr=LEARNING_RATE
)

baseline = 0.0
results = []

print("=== HEARTHSTONE AI TRAINER ===")
print("Cechy:", input_size)
print("Akcje:", action_size)
print("Rozpoczynam trening...\n")

for episode in range(1, EPISODES + 1):
    if episode > 1:
        obs, info = env.reset()

    log_probs = []
    total_reward = 0.0
    done = False
    steps = 0

    while not done:
        state = features_to_tensor(obs)

        mask = torch.as_tensor(
            obs["action_mask"],
            dtype=torch.bool,
            device=device
        )

        if not mask.any():
            raise RuntimeError(
                "Brak legalnych akcji"
            )

        logits = model(state)
        logits = logits.masked_fill(
            ~mask, -1e9
        )

        distribution = Categorical(logits=logits)
        action = distribution.sample()

        log_probs.append(
            distribution.log_prob(action)
        )

        obs, reward, terminated, truncated, info = (
            env.step(int(action.item()))
        )

        total_reward += float(reward)
        done = terminated or truncated
        steps += 1

        if steps > 10000:
            raise RuntimeError(
                "Przekroczono limit akcji"
            )

    # Uczymy na podstawie wyniku partii.
    advantage = total_reward - baseline

    loss = -torch.stack(log_probs).sum() * advantage

    optimizer.zero_grad()
    loss.backward()

    torch.nn.utils.clip_grad_norm_(
        model.parameters(), 1.0
    )

    optimizer.step()

    baseline = (
        0.95 * baseline + 0.05 * total_reward
    )

    results.append(total_reward)

    if episode % 10 == 0:
        avg = float(np.mean(results[-10:]))

        print(
            f"Partia {episode}/{EPISODES}"
            f" | Srednia nagroda: {avg:+.3f}"
            f" | Akcje: {steps}"
        )

        torch.save({
            "model": model.state_dict(),
            "input_size": input_size,
            "action_size": action_size,
            "episode": episode
        }, "hearthstone_ai.pt")

print("\nTrening zakonczony!")
print("Model zapisany: hearthstone_ai.pt")
