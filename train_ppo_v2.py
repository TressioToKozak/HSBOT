import os
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn
from torch.distributions import Categorical
import taverngym

torch.set_num_threads(1)
torch.manual_seed(123)

# Ustawienia pierwszego eksperymentu
GAMES = 160
GAMES_PER_UPDATE = 8
PPO_EPOCHS = 3
LR = 0.00003
CLIP = 0.2

checkpoint = torch.load(
    "hearthstone_teacher_v2.pt",
    map_location="cpu",
    weights_only=False
)

F = checkpoint["num_features"]
C = checkpoint["num_cards"]
A = checkpoint["num_actions"]
VOCAB = checkpoint["card_vocab"]
EMBED = checkpoint["embed_size"]

mean = checkpoint["feature_mean"]
std = checkpoint["feature_std"]


class AI(nn.Module):
    def __init__(self):
        super().__init__()

        self.embedding = nn.Embedding(VOCAB, EMBED)
        size = F + C * EMBED

        self.network = nn.Sequential(
            nn.Linear(size, 256),
            nn.ReLU(),
            nn.Linear(256, 128),
            nn.ReLU(),
            nn.Linear(128, A)
        )

        self.value = nn.Sequential(
            nn.Linear(size, 128),
            nn.ReLU(),
            nn.Linear(128, 1)
        )

    def encode(self, x, c):
        emb = self.embedding(c).flatten(1)
        return torch.cat((x, emb), dim=1)

    def forward(self, x, c):
        z = self.encode(x, c)
        return self.network(z), self.value(z).squeeze(-1)


model = AI()

# Wczytujemy wytrenowanego nauczycielem aktora.
missing, unexpected = model.load_state_dict(
    checkpoint["model"], strict=False
)

print("Nowe warstwy:", missing)
print("Nieoczekiwane warstwy:", unexpected)

source = Path(
    os.getenv(
        "START_CHECKPOINT",
        "hearthstone_ppo_best.pt"
    )
)

if not source.exists():
    raise FileNotFoundError(source)

previous = torch.load(
    source,
    map_location="cpu",
    weights_only=True
)

model.load_state_dict(previous["model"])

optimizer = torch.optim.Adam(
    model.parameters(), lr=LR
)

if "optimizer" in previous:
    optimizer.load_state_dict(previous["optimizer"])

completed = previous.get(
    "total_episodes",
    previous.get("episode", 80)
)

print(
    f"Wznowiono z {source}, "
    f"laczenie partii: {completed}",
    flush=True
)


def observe(game):
    raw_f, raw_c = game.observe(0)

    f = np.frombuffer(raw_f, dtype="<f4").copy()
    c = np.frombuffer(raw_c, dtype="<i4").copy()

    f = np.nan_to_num(
        f, nan=0.0, posinf=10.0, neginf=-10.0
    )
    f = np.clip(f, -10, 10)
    f = np.clip((f - mean) / std, -5, 5)

    c = np.where(c >= 0, c % VOCAB, 0)

    mask = np.frombuffer(
        game.legal_mask(0), dtype=np.uint8
    ).astype(bool).copy()

    return (
        torch.tensor(f, dtype=torch.float32),
        torch.tensor(c, dtype=torch.long),
        torch.tensor(mask, dtype=torch.bool)
    )


def play_game(seed):
    game = taverngym.Game(seed=seed)
    history = []
    steps = 0

    while not game.is_over():
        for seat in range(game.num_players):
            if not game.needs_action(seat):
                continue

            if seat != 0:
                action = int(game.bot_action(seat))
            else:
                x, c, mask = observe(game)

                with torch.no_grad():
                    logits, value = model(
                        x.unsqueeze(0), c.unsqueeze(0)
                    )
                    logits = logits[0].masked_fill(
                        ~mask, -1e9
                    )
                    dist = Categorical(logits=logits)
                    selected = dist.sample()
                    action = int(selected.item())

                    history.append((
                        x, c, mask,
                        action,
                        float(dist.log_prob(selected).item()),
                        float(value.item())
                    ))

            game.step(seat, action)
            steps += 1

            if steps > 20000:
                raise RuntimeError("Limit akcji przekroczony")

    place = int(game.placements()[0])
    reward = 1.0 - 2.0 * (place - 1) / 7.0

    return history, place, reward


print("=== PPO TRAINING ===", flush=True)
print("Wczytano model z epoki:", checkpoint["epoch"])

all_places = []
batch = []

for episode in range(1, GAMES + 1):
    seed_base = int(
        os.getenv("TRAIN_SEED_BASE", "110000")
    )

    history, place, reward = play_game(
        seed_base + episode
    )
    all_places.append(place)

    for x, c, mask, action, logp, value in history:
        batch.append((
            x, c, mask, action, logp,
            value, reward
        ))

    if episode % GAMES_PER_UPDATE != 0:
        continue

    x = torch.stack([r[0] for r in batch])
    c = torch.stack([r[1] for r in batch])
    masks = torch.stack([r[2] for r in batch])

    actions = torch.tensor([r[3] for r in batch])
    old_logp = torch.tensor([r[4] for r in batch])
    old_values = torch.tensor([r[5] for r in batch])
    returns = torch.tensor([r[6] for r in batch])

    advantages = returns - old_values
    advantages = (
        advantages - advantages.mean()
    ) / (advantages.std(unbiased=False) + 1e-8)

    for _ in range(PPO_EPOCHS):
        indices = torch.randperm(len(batch))

        for idx in indices.split(256):
            logits, values = model(x[idx], c[idx])
            logits = logits.masked_fill(
                ~masks[idx], -1e9
            )

            dist = Categorical(logits=logits)
            new_logp = dist.log_prob(actions[idx])

            ratio = torch.exp(new_logp - old_logp[idx])
            clipped = torch.clamp(
                ratio, 1 - CLIP, 1 + CLIP
            )

            policy_loss = -torch.min(
                ratio * advantages[idx],
                clipped * advantages[idx]
            ).mean()

            value_loss = (
                (values - returns[idx]) ** 2
            ).mean()

            entropy = dist.entropy().mean()

            loss = (
                policy_loss
                + 0.5 * value_loss
                - 0.001 * entropy
            )

            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(
                model.parameters(), 0.5
            )
            optimizer.step()

    recent = all_places[-GAMES_PER_UPDATE:]
    avg = np.mean(recent)
    top4 = np.mean(np.array(recent) <= 4) * 100

    print(
        f"Partie {episode}/{GAMES} | "
        f"Srednie miejsce: {avg:.2f} | "
        f"Top 4: {top4:.1f}%",
        flush=True
    )

    torch.save({
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "episode": completed + episode,
        "total_episodes": completed + episode
    }, "hearthstone_ppo_v2_latest.pt")

    batch.clear()

print("\nTrening PPO zakonczony!")
