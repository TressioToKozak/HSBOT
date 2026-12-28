
import os
import csv
import json
import subprocess
import sys
from pathlib import Path

BASELINE = Path("hearthstone_ppo_v1.pt")
LATEST = Path("hearthstone_ppo_v2_latest.pt")
BEST = Path("hearthstone_ppo_best.pt")
LOG = Path("training_results.csv")


def evaluate(path):
    env = os.environ.copy()
    env["PPO_CHECKPOINT"] = str(path)
    env["EVAL_GAMES"] = "200"

    result = subprocess.run(
        [sys.executable, "-u", "evaluate_ppo.py"],
        env=env,
        capture_output=True,
        text=True,
        check=True
    )

    lines = [line.removeprefix("METRICS_JSON=")
             for line in result.stdout.splitlines()
             if line.startswith("METRICS_JSON=")]
    if len(lines) != 1:
        raise RuntimeError("Brak jednoznacznych wynikow JSON:\n" + result.stdout)
    metrics = json.loads(lines[0])
    if metrics["games"] != 200:
        raise RuntimeError("Niepelna walidacja")
    return metrics["top4_percent"], metrics["average_place"]



def main():
    print("=== AUTOMATYCZNA OCENA AI ===", flush=True)

    if not BASELINE.exists():
        raise FileNotFoundError(BASELINE)

    if not LATEST.exists():
        raise FileNotFoundError(LATEST)

    baseline_top4, baseline_place = evaluate(BASELINE)
    latest_top4, latest_place = evaluate(LATEST)

    print(
        f"PPO v1: Top 4 = {baseline_top4:.1f}% | "
        f"Miejsce = {baseline_place:.2f}",
        flush=True
    )

    print(
        f"PPO latest: Top 4 = {latest_top4:.1f}% | "
        f"Miejsce = {latest_place:.2f}",
        flush=True
    )

    candidates = [
        (BASELINE, baseline_top4, baseline_place),
        (LATEST, latest_top4, latest_place)
    ]

    if BEST.exists():
        best_top4, best_place = evaluate(BEST)
        candidates.append((BEST, best_top4, best_place))

    winner, top4, place = min(
        candidates,
        key=lambda x: (x[2], -x[1])
    )

    # Ocena jest tylko do odczytu: istniejace modele pozostaja nietkniete.

    with LOG.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if f.tell() == 0:
            writer.writerow([
                "model", "top4_percent", "average_place"
            ])
        writer.writerow([
            LATEST.name, latest_top4, latest_place
        ])

    print("\n=== NAJLEPSZY MODEL ===")
    print("Zrodlo:", winner)
    print("Top 4:", top4)
    print("Srednie miejsce:", place)
    print("Rekomendowany checkpoint (bez nadpisywania):", winner)


if __name__ == "__main__":
    main()
