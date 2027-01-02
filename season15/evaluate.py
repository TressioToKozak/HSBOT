"""Greedy matches on fixed seeds: one evaluated seat against seven scripted bots."""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import taverngym
import torch

from . import contract as C
from .model import load, masked
from .session import NoRepeat, kind, legal_mask

HELD_OUT = 900_000_000  # Training never uses seeds from this range.


def play(policy, seeds, parallel=24):
    """`policy` is 'bot', 'random' or a model. Returns placements and action counts."""
    seeds, places, actions = list(seeds), {}, Counter()
    rng = np.random.default_rng(0)
    waiting, active, guards = seeds[::-1], {}, {}
    while waiting or active:
        while waiting and len(active) < parallel:
            seed = waiting.pop()
            active[seed] = taverngym.Game(seed=seed)
            guards[seed] = NoRepeat()
        for seed, game in list(active.items()):
            while not game.is_over() and not game.needs_action(0):
                moved = False
                for seat in range(1, 8):
                    if game.needs_action(seat):
                        game.step(seat, game.bot_action(seat))
                        moved = True
                if not moved and not game.is_over() and not game.needs_action(0):
                    raise RuntimeError(f'Simulator stalled at seed {seed}')
            if game.is_over():
                places[seed] = int(game.placements()[0])
                del active[seed]
        games = list(active.values())
        if not games:
            continue
        masks = np.stack([legal_mask(g) for g in games])
        if policy == 'bot':
            chosen = [g.bot_action(0) for g in games]
        elif policy == 'random':
            chosen = [int(rng.choice(np.flatnonzero(m))) for m in masks]
        else:
            raw = [g.observe(0) for g in games]
            guard = [guards[seed] for seed in active]
            allowed = np.stack([n.allowed(g.turn, r, m) for n, g, r, m in zip(guard, games, raw, masks)])
            f = torch.from_numpy(np.stack([np.frombuffer(r[0], '<f4') for r in raw]))
            c = torch.from_numpy(np.stack([np.frombuffer(r[1], '<i4') for r in raw])).long()
            with torch.inference_mode():
                chosen = masked(policy(f, c)[0], torch.from_numpy(allowed)).argmax(1).tolist()
            for n, action in zip(guard, chosen):
                n.chosen(action)
        for game, mask, action in zip(games, masks, chosen):
            if not mask[action]:
                raise AssertionError(f'Illegal action {action}')
            actions[kind(action)] += 1
            game.step(0, action)
    actions['repeats_avoided'] = sum(n.avoided for n in guards.values())
    actions['turns_cut_off'] = sum(n.forced for n in guards.values())
    return np.array([places[s] for s in seeds]), actions


def summary(places, actions=()):
    half = 1.96 * places.std(ddof=1) / len(places) ** .5
    return dict(games=len(places), mean_place=round(float(places.mean()), 3), ci95=round(float(half), 3),
                top4=round(float((places <= 4).mean()), 3), wins=round(float((places == 1).mean()), 3),
                actions=dict(actions))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('policy', help="'bot', 'random' or a checkpoint path")
    parser.add_argument('--games', type=int, default=200)
    parser.add_argument('--offset', type=int, default=0)
    parser.add_argument('--out', type=Path, help='New JSON file for the placements')
    args = parser.parse_args()
    C.check()
    torch.set_num_threads(1)
    policy = args.policy if args.policy in ('bot', 'random') else load(args.policy)[0]
    places, actions = play(policy, range(HELD_OUT + args.offset, HELD_OUT + args.offset + args.games))
    result = dict(policy=args.policy, offset=args.offset, **summary(places, actions))
    if args.out:
        with args.out.open('x') as stream:
            json.dump(dict(result, places=places.tolist()), stream)
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
