
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = "train_ppo_v2.py"
CHECKPOINT = Path("hearthstone_ppo_v2_latest.pt")

print("=== AUTOMATYCZNY TRENING HEARTHSTONE AI ===")
print("Ctrl+C zatrzymuje trening.")
print("Postep zapisuje sie po kazdych 8 partiach.")

session = 0

try:
    while True:
        session += 1

        print(
            f"\n=== SESJA TRENINGOWA {session} ===",
            flush=True
        )

        result = subprocess.run([
            sys.executable,
            "-u",
            SCRIPT
        ])

        if result.returncode != 0:
            print(
                "Blad treningu. Zatrzymano system, "
                "aby nie powtarzac nieudanego zadania."
            )
            break

        if not CHECKPOINT.exists():
            print("Brak checkpointu. Zatrzymano.")
            break

        print(
            f"Sesja {session} zakonczona. "
            "Kontynuuje od zapisanych wag.",
            flush=True
        )

        time.sleep(2)

except KeyboardInterrupt:
    print("\nZatrzymano automatyczny trening.")
    print("Ostatni checkpoint:", CHECKPOINT)
