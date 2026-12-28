
from pathlib import Path
import cv2
import numpy as np
import re

FOLDER = Path("vision_data/gold_samples")
SIZE = (160, 64)

templates = []
labels = []

print("=== HEARTHSTONE GOLD TRAINER ===")

for path in sorted(FOLDER.glob("*.png")):
    match = re.fullmatch(
        r"(\d+)_(\d+)", path.stem
    )

    if not match:
        print("Pominieto:", path.name)
        continue

    image = cv2.imread(str(path))

    if image is None:
        print("Blad odczytu:", path.name)
        continue

    # Normalizujemy rozmiar obrazow
    gray = cv2.cvtColor(
        image, cv2.COLOR_BGR2GRAY
    )

    resized = cv2.resize(
        gray, SIZE,
        interpolation=cv2.INTER_AREA
    )

    templates.append(resized)
    labels.append(
        f"{match.group(1)}/{match.group(2)}"
    )

if not templates:
    raise RuntimeError(
        "Brak zdjec w gold_samples!"
    )

np.savez_compressed(
    "gold_templates.npz",
    templates=np.stack(templates),
    labels=np.array(labels)
)

print("Wzorce:", len(labels))
print("Wartosci:", ", ".join(labels))
print("Zapisano: gold_templates.npz")
