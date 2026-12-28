
import json
from pathlib import Path

import cv2
import numpy as np
from mss import MSS

folder = Path("vision_data")
samples = folder / "gold_samples"
samples.mkdir(exist_ok=True)

with open(folder / "regions.json", encoding="utf-8") as f:
    regions = json.load(f)

gold = regions["gold"]

print("=== ZBIERANIE WZORCOW ZLOTA ===")
print("ENTER - zapisz aktualny licznik")
print("Q - zakoncz")

with MSS() as sct:
    monitor = sct.primary_monitor

    while True:
        command = input(
            "\nNacisnij ENTER, aby zrobic zdjecie: "
        ).strip().lower()

        if command == "q":
            break

        label = input(
            "Ile zlota widac? (np. 3_3 lub 2_3): "
        ).strip()

        if not label:
            print("Podaj wartosc.")
            continue

        screenshot = np.array(sct.grab(monitor))
        frame = cv2.cvtColor(
            screenshot, cv2.COLOR_BGRA2BGR
        )

        x = gold["x"]
        y = gold["y"]
        w = gold["width"]
        h = gold["height"]

        crop = frame[y:y+h, x:x+w]

        path = samples / f"{label}.png"
        cv2.imwrite(str(path), crop)

        print("Zapisano:", path)

print("\n=== GOTOWE ===")
