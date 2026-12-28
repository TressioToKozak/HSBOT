
from pathlib import Path
import cv2
import numpy as np

folder = Path("vision_data")

# Zdjecie wzorcowe: 3/3
template = cv2.imread(
    str(folder / "live_gold_00.png")
)

if template is None:
    raise FileNotFoundError("Brak wzorca zlota")

print("=== HEARTHSTONE GOLD DETECTOR ===")

for i in range(10):
    path = folder / f"live_gold_{i:02d}.png"
    image = cv2.imread(str(path))

    if image is None:
        continue

    if image.shape != template.shape:
        print(path.name, ": inny rozmiar")
        continue

    difference = cv2.absdiff(image, template)
    error = float(np.mean(difference))

    # Wstepny prog - wymaga testowania.
    if error < 12:
        result = "3/3"
    else:
        result = "nieznana wartosc"

    print(
        f"{path.name}: {result} "
        f"(roznica: {error:.2f})"
    )
