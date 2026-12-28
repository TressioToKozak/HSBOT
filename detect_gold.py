
from pathlib import Path
import cv2
import numpy as np

data = np.load("gold_templates.npz")

templates = data["templates"].astype(np.float32)
labels = data["labels"]

TEST_IMAGE = Path("vision_data/live_gold_09.png")

image = cv2.imread(str(TEST_IMAGE))

if image is None:
    raise FileNotFoundError(TEST_IMAGE)

gray = cv2.cvtColor(
    image, cv2.COLOR_BGR2GRAY
)

gray = cv2.resize(
    gray, (160, 64),
    interpolation=cv2.INTER_AREA
).astype(np.float32)

errors = np.mean(
    np.abs(templates - gray),
    axis=(1, 2)
)

order = np.argsort(errors)

print("=== GOLD DETECTOR ===")
print("Obraz:", TEST_IMAGE)
print()

for index in order[:3]:
    print(
        f"{labels[index]} | "
        f"Roznica: {errors[index]:.2f}"
    )

print()
print("Najblizszy wzorzec:", labels[order[0]])
