
from pathlib import Path
import cv2
import pytesseract

pytesseract.pytesseract.tesseract_cmd = (
    r"D:\Tesseract\tesseract.exe"
)

FOLDER = Path("vision_data")

print("=== HEARTHSTONE AI OCR V2 ===")


def read_number(name):
    image = cv2.imread(str(FOLDER / f"{name}.png"))

    if image is None:
        print(f"{name}: brak pliku")
        return

    gray = cv2.cvtColor(
        image, cv2.COLOR_BGR2GRAY
    )

    gray = cv2.resize(
        gray, None,
        fx=5, fy=5,
        interpolation=cv2.INTER_CUBIC
    )

    gray = cv2.GaussianBlur(gray, (3, 3), 0)

    _, binary = cv2.threshold(
        gray, 0, 255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    adaptive = cv2.adaptiveThreshold(
        gray, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31, 5
    )

    images = {
        "gray": gray,
        "binary": binary,
        "inverted": cv2.bitwise_not(binary),
        "adaptive": adaptive,
        "adaptive_inv": cv2.bitwise_not(adaptive)
    }

    print(f"\n=== {name.upper()} ===")

    for variant, img in images.items():
        cv2.imwrite(
            str(FOLDER / f"{name}_{variant}.png"),
            img
        )

        for psm in (7, 8, 10, 13):
            config = (
                f"--psm {psm} "
                "-c tessedit_char_whitelist=0123456789/"
            )

            result = pytesseract.image_to_string(
                img,
                config=config
            ).strip()

            if result:
                print(
                    f"{variant} / PSM {psm}: {result}"
                )

    print("Analiza zakonczona.")


for name in ("gold", "health", "tavern"):
    read_number(name)

print("\n=== GOTOWE ===")
