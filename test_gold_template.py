
from pathlib import Path
import cv2

folder = Path("vision_data")

screen = cv2.imread(
    str(folder / "hearthstone_screen.png")
)

gold = cv2.imread(
    str(folder / "gold.png")
)

if screen is None or gold is None:
    raise FileNotFoundError(
        "Brakuje obrazu ekranu lub gold.png"
    )

# Szukamy zapisanego licznika złota
result = cv2.matchTemplate(
    screen,
    gold,
    cv2.TM_CCOEFF_NORMED
)

min_val, max_val, min_loc, max_loc = (
    cv2.minMaxLoc(result)
)

print("=== TEST WZORCA ZLOTA ===")
print("Podobienstwo:", round(max_val, 4))
print("Pozycja:", max_loc)

x, y = max_loc
h, w = gold.shape[:2]

preview = screen.copy()

cv2.rectangle(
    preview,
    (x, y),
    (x + w, y + h),
    (0, 255, 0),
    2
)

cv2.imwrite(
    str(folder / "gold_detected.png"),
    preview
)

print("Zapisano: vision_data/gold_detected.png")
