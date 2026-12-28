
import numpy as np
import taverngym
from collections import Counter

data = np.load("teacher_data.npz")

actions = data["actions"]
masks = data["masks"]
games = data["game_ids"]

counts = Counter(int(a) for a in actions)

print("=== ANALIZA NAUCZYCIELA ===")
print("Partie:", len(np.unique(games)))
print("Decyzje:", len(actions))
print("Rozne akcje:", len(counts))

print("\n=== NAJCZESTSZE AKCJE ===")
for action, count in counts.most_common(20):
    name = taverngym.action_name(action)
    percent = 100 * count / len(actions)

    print(
        f"{name}: {count} razy "
        f"({percent:.1f}%)"
    )

print("\n=== KONTROLA DANYCH ===")
legal = masks[
    np.arange(len(actions)), actions
]
print(
    "Legalne decyzje:",
    f"{100 * np.mean(legal):.1f}%"
)

print(
    "Liczba mozliwych akcji:",
    masks.shape[1]
)
