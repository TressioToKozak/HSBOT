
import time
import json
from pathlib import Path

import cv2
import numpy as np
from mss import MSS

OUTPUT = Path("vision_data")
OUTPUT.mkdir(exist_ok=True)

print("=== HEARTHSTONE AI VISION ===")
print("Masz 5 sekund na otwarcie Ustawki.")
print("Najlepiej uruchom HS w trybie okienkowym.")
print()

time.sleep(5)

# 1. Pobieramy obraz z monitora
with MSS() as sct:
    monitor = sct.primary_monitor
    screenshot = np.array(sct.grab(monitor))

image = cv2.cvtColor(
    screenshot, cv2.COLOR_BGRA2BGR
)

height, width = image.shape[:2]

cv2.imwrite(
    str(OUTPUT / "hearthstone_screen.png"),
    image
)

print(f"Rozdzielczosc: {width}x{height}")
print("Zapisano screenshot.")

# 2. Zaznaczamy elementy interfejsu
regions = {}

targets = [
    ("gold", "Zloto gracza"),
    ("health", "Zdrowie bohatera"),
    ("tavern", "Poziom karczmy"),
    ("shop", "Stronnicy w sklepie"),
    ("board", "Twoja plansza")
]

for key, description in targets:
    print()
    print("Zaznacz:", description)
    print("Przeciagnij myszka prostokat.")
    print("ENTER - zatwierdz, C - anuluj.")

    x, y, w, h = cv2.selectROI(
        "Hearthstone AI - wybierz obszar",
        image,
        showCrosshair=True,
        fromCenter=False
    )

    if w == 0 or h == 0:
        print("Pominieto:", description)
        continue

    regions[key] = {
        "x": int(x),
        "y": int(y),
        "width": int(w),
        "height": int(h)
    }

    crop = image[y:y+h, x:x+w]

    cv2.imwrite(
        str(OUTPUT / f"{key}.png"),
        crop
    )

    print("Zapisano:", key)

cv2.destroyAllWindows()

# 3. Zapisujemy wspolrzedne
with open(
    OUTPUT / "regions.json",
    "w",
    encoding="utf-8"
) as f:
    json.dump(regions, f, indent=2)

print()
print("=== GOTOWE ===")
print("Rozpoznane obszary:", len(regions))
print("Folder:", OUTPUT.resolve())
print("Nastepny etap: odczytywanie danych.")
