
import os
import sys
import subprocess
from pathlib import Path

BEST = Path("hearthstone_ppo_best.pt")
LATEST = Path("hearthstone_ppo_v2_latest.pt")
COUNTER = Path("training_cycle.txt")

if not BEST.exists():
    raise FileNotFoundError(
        "Brakuje hearthstone_ppo_best.pt"
    )

cycle = (
    int(COUNTER.read_text().strip())
    if COUNTER.exists() else 0
)

print("===================================")
print("   HEARTHSTONE AI - SMART TRAINER")
print("===================================")
print("Startujemy od najlepszego modelu.")
print("Ctrl+C - zatrzymaj trening.")
print()

try:
    while True:
        cycle += 1

        print(f"\n=== CYKL {cycle} ===", flush=True)
        print("Trening 160 partii...", flush=True)

        env = os.environ.copy()
        env["START_CHECKPOINT"] = str(BEST)
        env["TRAIN_SEED_BASE"] = str(
            1000000 + cycle * 1000
        )

        result = subprocess.run(
            [sys.executable, "-u", "train_ppo_v2.py"],
            env=env
        )

        if result.returncode != 0:
            print("Blad treningu. Zatrzymano.")
            break

        # Zapisujemy numer po ukonczonej sesji.
        COUNTER.write_text(str(cycle))

        if not LATEST.exists():
            print("Brak nowego modelu!")
            break

        print("\nSprawdzam skutecznosc AI...",
              flush=True)

        result = subprocess.run(
            [sys.executable, "-u", "auto_evaluate.py"]
        )

        if result.returncode != 0:
            print("Blad testowania. Zatrzymano.")
            break

        print(
            "\nCykl zakonczony."
            "\nRozpoczynam kolejny trening...",
            flush=True
        )

except KeyboardInterrupt:
    print("\nTrening zatrzymany.")

print("Najlepszy model:", BEST)
print("Ostatni model:", LATEST)
