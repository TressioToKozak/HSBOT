"""Evaluate the existing partial-observation policy in verified local TavernGym matches."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean
from uuid import uuid4

from autonomous_demo import CHECKPOINT, GymSession, PartialRecommender
from replay_ranked_actions import native_match


def evaluate(first_seed, count, folder):
    if count < 1:
        raise ValueError("count must be positive")
    folder.mkdir(parents=True, exist_ok=False)
    agent = PartialRecommender(CHECKPOINT)
    games = []
    for seed in range(first_seed, first_seed + count):
        with (folder / f"{seed}.jsonl").open("x", encoding="utf8") as stream:
            def log(event, data):
                stream.write(json.dumps(dict(event=event, payload=data)) + "\n")

            verifier = GymSession(seed, Path("runs/STOP_AUTONOMOUS_DEMO"), log)
            result = native_match(agent, seed, sandbox=verifier)
            summary = result["summary"]
            if not summary["completed"] or verifier.verified != summary["decisions"] or summary["illegal_actions"]:
                raise RuntimeError(f"Incomplete or invalid match at seed {seed}")
            games.append(dict(seed=seed, **summary, verified=verifier.verified,
                              actions=dict(Counter(step["name"].split("(")[0].split("{")[0].strip()
                                                   for step in result["steps"]))))
            log("gym_summary", games[-1])
    places = [game["placement"] for game in games]
    report = dict(games=games, count=count, checkpoint_sha256=hashlib.sha256(Path(CHECKPOINT).read_bytes()).hexdigest(),
                  mean_placement=mean(places), top4=sum(p<=4 for p in places),
                  top4_percent=100*sum(p<=4 for p in places)/count, wins=places.count(1),
                  placements=dict(sorted(Counter(places).items())))
    (folder/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(folder, {k:v for k,v in report.items() if k != "games"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-seed",type=int,default=1702)
    parser.add_argument("--games",type=int,default=30)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    evaluate(args.first_seed,args.games,args.out or Path("runs")/("gym_series_"+uuid4().hex[:12]))

