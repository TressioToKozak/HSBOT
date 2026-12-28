
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

# KONFIGURACJA
EPOCHS = 12
BATCH_SIZE = 128
LEARNING_RATE = 0.0003
CARD_VOCAB = 4096
EMBED_SIZE = 8

torch.set_num_threads(4)
torch.manual_seed(42)

print("=== HEARTHSTONE AI - NAUKA OD NAUCZYCIELA ===", flush=True)

# 1. Odczytujemy zapisane decyzje
data = np.load("teacher_data.npz")

features = np.nan_to_num(
    data["features"].astype(np.float32),
    nan=0.0, posinf=10.0, neginf=-10.0
)
features = np.clip(features, -10, 10)

raw_cards = data["cards"].astype(np.int64)
cards = np.where(
    raw_cards >= 0,
    raw_cards % CARD_VOCAB,
    0
)

masks = data["masks"].astype(bool)
actions = data["actions"].astype(np.int64)
game_ids = data["game_ids"]

assert np.all(masks[np.arange(len(actions)), actions]), \
    "Dane zawieraja nielegalna akcje nauczyciela!"

# 2. Dzielimy wedlug partii
rng = np.random.default_rng(42)
unique_games = rng.permutation(np.unique(game_ids))
cut = int(len(unique_games) * 0.8)

train_games = unique_games[:cut]
val_games = unique_games[cut:]

train_idx = np.flatnonzero(np.isin(game_ids, train_games))
val_idx = np.flatnonzero(np.isin(game_ids, val_games))

# Normalizacja liczona tylko na treningu
mean = features[train_idx].mean(axis=0)
std = features[train_idx].std(axis=0)
std = np.maximum(std, 0.01)

features = np.clip((features - mean) / std, -5, 5)

def make_dataset(indices):
    return TensorDataset(
        torch.from_numpy(features[indices]),
        torch.from_numpy(cards[indices]),
        torch.from_numpy(masks[indices]),
        torch.from_numpy(actions[indices])
    )

train_loader = DataLoader(
    make_dataset(train_idx),
    batch_size=BATCH_SIZE,
    shuffle=True
)

val_loader = DataLoader(
    make_dataset(val_idx),
    batch_size=BATCH_SIZE
)

print("Przyklady treningowe:", len(train_idx))
print("Przyklady testowe:", len(val_idx))

# 3. Siec neuronowa z pamiecia identyfikatorow kart
class HearthstoneAI(nn.Module):
    def __init__(self, num_features, num_cards, num_actions):
        super().__init__()

        self.embedding = nn.Embedding(
            CARD_VOCAB, EMBED_SIZE
        )

        input_size = (
            num_features + num_cards * EMBED_SIZE
        )

        self.network = nn.Sequential(
            nn.Linear(input_size, 256),
            nn.ReLU(),
            nn.Linear(256, 128),
            nn.ReLU(),
            nn.Linear(128, num_actions)
        )

    def forward(self, features, cards):
        embedded = self.embedding(cards)
        embedded = embedded.flatten(start_dim=1)
        combined = torch.cat(
            [features, embedded], dim=1
        )
        return self.network(combined)


model = HearthstoneAI(
    features.shape[1],
    cards.shape[1],
    masks.shape[1]
)

optimizer = torch.optim.Adam(
    model.parameters(), lr=LEARNING_RATE
)

loss_fn = nn.CrossEntropyLoss()

best_accuracy = -1.0

# 4. Trening
for epoch in range(1, EPOCHS + 1):
    model.train()
    total_loss = 0.0

    for x, c, m, y in train_loader:
        logits = model(x, c)
        logits = logits.masked_fill(~m, -1e9)

        loss = loss_fn(logits, y)

        optimizer.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(
            model.parameters(), 1.0
        )
        optimizer.step()

        total_loss += loss.item() * len(y)

    # 5. Sprawdzamy nowe partie
    model.eval()
    correct = 0
    total = 0

    with torch.no_grad():
        for x, c, m, y in val_loader:
            logits = model(x, c)
            logits = logits.masked_fill(~m, -1e9)

            predicted = logits.argmax(dim=1)
            correct += (predicted == y).sum().item()
            total += len(y)

    accuracy = correct / total
    avg_loss = total_loss / len(train_idx)

    print(
        f"Epoka {epoch}/{EPOCHS} | "
        f"Loss: {avg_loss:.4f} | "
        f"Zgodnosc: {accuracy * 100:.2f}%",
        flush=True
    )

    # 6. Zachowujemy najlepsza wersje
    if accuracy > best_accuracy:
        best_accuracy = accuracy

        torch.save({
            "model": model.state_dict(),
            "num_features": features.shape[1],
            "num_cards": cards.shape[1],
            "num_actions": masks.shape[1],
            "card_vocab": CARD_VOCAB,
            "embed_size": EMBED_SIZE,
            "feature_mean": mean,
            "feature_std": std,
            "epoch": epoch
        }, "hearthstone_teacher_2.pt")

print("\n=== TRENING ZAKONCZONY ===")
print(
    f"Najlepsza zgodnosc: {best_accuracy * 100:.2f}%"
)
print("Zapisano: hearthstone_teacher_v2.pt")
