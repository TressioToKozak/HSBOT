
from pathlib import Path
import cv2
import pytesseract

pytesseract.pytesseract.tesseract_cmd = (
    r"D:\Tesseract\tesseract.exe"
)

folder = Path("vision_data")
image = cv2.imread(str(folder / "gold.png"))

if image is None:
    raise FileNotFoundError("Brak gold.png")

h, w = image.shape[:2]

print("=== TEST ZLOTA ===")
print("Rozmiar obrazu:", w, "x", h)

# Dzielimy licznik 3/3 na 2 obszary.
# Omijamy srodkowy ukosnik.
parts = {
    "dostepne": image[:, :int(w * 0.43)],
    "maksymalne": image[:, int(w * 0.57):]
}

for name, part in parts.items():
    gray = cv2.cvtColor(
        part, cv2.COLOR_BGR2GRAY
    )

    gray = cv2.resize(
        gray, None,
        fx=6, fy=6,
        interpolation=cv2.INTER_CUBIC
    )

    gray = cv2.copyMakeBorder(
        gray, 20, 20, 20, 20,
        cv2.BORDER_CONSTANT,
        value=255
    )

    _, binary = cv2.threshold(
        gray, 0, 255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    for variant, img in [
        ("gray", gray),
        ("binary", binary),
        ("inverted", cv2.bitwise_not(binary))
    ]:
        path = folder / f"gold_{name}_{variant}.png"
        cv2.imwrite(str(path), img)

        text = pytesseract.image_to_string(
            img,
            config=(
                "--psm 10 "
                "-c tessedit_char_whitelist=0123456789"
            )
        ).strip()

        print(
            name, variant, ":",
            text if text else "brak odczytu"
        )

print("\n=== GOTOWE ===")
