
import time
import json
from pathlib import Path

import cv2
import numpy as np
from mss import MSS

FOLDER = Path("vision_data")

with open(FOLDER / "regions.json", encoding="utf-8") as f:
    regions = json.load(f)

gold = regions["gold"]

print("=== HEARTHSTONE LIVE GOLD ===")
print("Otworz Hearthstone.")
print("Program zapisze 10 zdjec licznika.")
print("Masz 5 sekund na powrot do gry.")

time.sleep(5)

with MSS() as sct:
    monitor = sct.primary_monitor

    for i in range(10):
        screenshot = np.array(sct.grab(monitor))

        frame = cv2.cvtColor(
            screenshot,
            cv2.COLOR_BGRA2BGR
        )

        x = gold["x"]
        y = gold["y"]
        w = gold["width"]
        h = gold["height"]

        crop = frame[y:y+h, x:x+w]

        output = FOLDER / f"live_gold_{i:02d}.png"
        cv2.imwrite(str(output), crop)

        print(f"Zdjecie {i+1}/10 zapisane")

        time.sleep(1)

print("\n=== GOTOWE ===")
print("Sprawdz pliki live_gold_00.png do 09.png")
