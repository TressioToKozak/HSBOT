"""Behaviour cloning of the scripted bot, then PPO against seven scripted bots.

Data is produced and consumed in small chunks: memory use stays below about 1 GB.
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import taverngym
import torch
from taverngym import BatchEnv
from torch import nn
from torch.distributions import Categorical

from . import contract as C
from .evaluate import play, summary
from .model import Agent, load, masked, save
from .session import legal_mask

ROOT = Path(__file__).resolve().parents[1]
VALIDATION = 800_000_000


class BotData:
    """Interleaves many games so that one chunk does not come from a single match."""

    def __init__(self, seed, games=24):
        self.next_seed = seed + games
        self.games = [taverngym.Game(seed=seed + i) for i in range(games)]

    def chunk(self, size):
        f, c = np.empty((size, C.N_FEATURES), np.float32), np.empty((size, C.N_CARD_SLOTS), np.int64)
        m, a, n = np.empty((size, 245), bool), np.empty(size, np.int64), 0
        while True:
            for i, game in enumerate(self.games):
                if game.is_over():
                    game = self.games[i] = taverngym.Game(seed=self.next_seed)
                    self.next_seed += 1
                for seat in range(8):
                    if not game.needs_action(seat):
                        continue
                    raw = game.observe(seat)
                    f[n], c[n] = np.frombuffer(raw[0], '<f4'), np.frombuffer(raw[1], '<i4')
                    m[n], a[n] = legal_mask(game, seat), game.bot_action(seat)
                    game.step(seat, int(a[n]))
                    n += 1
                    if n == size:
                        return tuple(map(torch.from_numpy, (f, c, m, a)))


class Run:
    def __init__(self, name, stop_file):
        self.folder = ROOT / 'runs/season15' / (datetime.now().strftime('%Y%m%d_%H%M%S_') + name)
        self.folder.mkdir(parents=True)
        self.stop_file, self.start = stop_file, time.monotonic()

    def log(self, **row):
        row['minutes'] = round((time.monotonic() - self.start) / 60, 2)
        with (self.folder / 'log.jsonl').open('a') as stream:
            stream.write(json.dumps(row) + '\n')
        print(json.dumps(row), flush=True)

    def finished(self, minutes):
        return self.stop_file.exists() or time.monotonic() - self.start > 60 * minutes


def clone(run, minutes, batch=512, lr=1e-3):
    model = Agent()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    held = BotData(VALIDATION).chunk(4096)
    data, seen, step = BotData(1), 0, 0
    while not run.finished(minutes):
        progress = (time.monotonic() - run.start) / (60 * minutes)
        for group in optimizer.param_groups:
            group['lr'] = lr * max(.05, 1 - progress)
        f, c, m, a = data.chunk(4096)
        model.train()
        for idx in torch.randperm(len(a)).split(batch):
            loss = nn.functional.cross_entropy(masked(model(f[idx], c[idx])[0], m[idx]), a[idx])
            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.)
            optimizer.step()
        seen, step = seen + len(a), step + 1
        if step % 10 == 0:
            model.eval()
            with torch.inference_mode():
                logits = torch.cat([masked(model(x, y)[0], z) for x, y, z in zip(*(t.split(1024) for t in held[:3]))])
            run.log(phase='clone', decisions=seen, loss=round(loss.item(), 4),
                    agreement=round((logits.argmax(1) == held[3]).float().mean().item(), 4))
    return model, dict(phase='clone', decisions=seen, games_started=data.next_seed - 1)


def ppo(run, model, minutes, envs=32, horizon=128, epochs=3, batch=512, lr=2.5e-4, gamma=.999, lam=.95,
        entropy=.005, warmup=5, seed=1_000_000, eval_every=40):
    env = BatchEnv(envs, seed=seed, controlled=(0,), threads=3)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, eps=1e-5)
    obs, iteration, games, recent, best = env.observe(), 0, 0, [], None
    F = torch.empty(horizon, envs, C.N_FEATURES)
    K = torch.empty(horizon, envs, C.N_CARD_SLOTS, dtype=torch.long)
    M = torch.empty(horizon, envs, 245, dtype=torch.bool)
    A = torch.empty(horizon, envs, dtype=torch.long)
    P, V, R, D = (torch.empty(horizon, envs) for _ in range(4))
    while not run.finished(minutes):
        progress = (time.monotonic() - run.start) / (60 * minutes)
        for group in optimizer.param_groups:
            group['lr'] = lr * max(.1, 1 - progress)
        with torch.inference_mode():
            for t in range(horizon):
                if not obs['ready'].all():
                    raise RuntimeError('A controlled seat is not ready')
                F[t], K[t] = torch.from_numpy(obs['features']), torch.from_numpy(obs['cards'])
                M[t] = torch.from_numpy(obs['action_mask'])
                logits, V[t] = model(F[t], K[t])
                dist = Categorical(logits=masked(logits, M[t]))
                A[t] = dist.sample()
                P[t] = dist.log_prob(A[t])
                reward, done, info = env.step(A[t].numpy())
                if info['rejected'].any():
                    raise RuntimeError('The engine rejected an action from its own legal mask')
                R[t], D[t] = torch.from_numpy(reward), torch.from_numpy(done)
                recent += info['placement'][done].tolist()
                games += int(done.sum())
                obs = env.observe()
            after = model(torch.from_numpy(obs['features']), torch.from_numpy(obs['cards']).long())[1]
            advantage, last = torch.empty_like(R), torch.zeros(envs)
            for t in reversed(range(horizon)):
                alive = 1 - D[t]
                last = R[t] + gamma * after * alive - V[t] + gamma * lam * alive * last
                advantage[t], after = last, V[t]
        flat = [x.flatten(0, 1).clone() for x in (A, P, advantage, advantage + V)]
        f, c, m, (a, p, adv, ret) = F.flatten(0, 1), K.flatten(0, 1), M.flatten(0, 1), flat
        critic_only = iteration < warmup  # Cloning trains no value estimate.
        kl = 0.
        for epoch in range(epochs):
            for idx in torch.randperm(len(a)).split(batch):
                logits, value = model(f[idx], c[idx])
                value_loss = nn.functional.mse_loss(value, ret[idx])
                if critic_only:
                    loss = value_loss
                else:
                    dist = Categorical(logits=masked(logits, m[idx]))
                    ratio = (dist.log_prob(a[idx]) - p[idx]).exp()
                    g = (adv[idx] - adv[idx].mean()) / (adv[idx].std() + 1e-8)
                    policy_loss = -torch.min(g * ratio, g * ratio.clamp(.8, 1.2)).mean()
                    loss = policy_loss + .5 * value_loss - entropy * dist.entropy().mean()
                    kl = ((ratio - 1) - ratio.log()).mean().item()
                optimizer.zero_grad()
                loss.backward()
                if critic_only:  # Keep the cloned policy fixed: only the value head moves.
                    for name, parameter in model.named_parameters():
                        if not name.startswith('value'):
                            parameter.grad = None
                nn.utils.clip_grad_norm_(model.parameters(), .5)
                optimizer.step()
            if kl > .03:
                break
        if not torch.isfinite(loss):
            raise RuntimeError('Training diverged')
        iteration += 1
        if iteration % 10 == 0:
            recent = recent[-500:]
            run.log(phase='ppo', iteration=iteration, decisions=iteration * horizon * envs, games=games,
                    train_place=round(float(np.mean(recent)), 3) if recent else None, kl=round(kl, 4),
                    value_loss=round(value_loss.item(), 4))
        if iteration % eval_every == 0:
            places, actions = play(model, range(VALIDATION, VALIDATION + 100))
            score = summary(places, actions)
            run.log(phase='validation', iteration=iteration, repeats_avoided=score['actions']['repeats_avoided'],
                    turns_cut_off=score['actions']['turns_cut_off'],
                    **{k: v for k, v in score.items() if k != 'actions'})
            if best is None or score['mean_place'] < best[0]:
                best = score['mean_place'], {k: v.clone() for k, v in model.state_dict().items()}, iteration
                save(run.folder / f'best_{iteration:05d}.pt', model, dict(iteration=iteration, **score))
    report = dict(phase='ppo', decisions=iteration * horizon * envs, games=games)
    if best:
        model.load_state_dict(best[1])
        report.update(selected_iteration=best[2], validation_mean_place=best[0])
    return model, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['clone', 'ppo'])
    parser.add_argument('--minutes', type=float, required=True)
    parser.add_argument('--init', type=Path, help='Checkpoint that PPO starts from')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--seed', type=int, default=1_000_000)
    parser.add_argument('--stop-file', type=Path, default=ROOT / 'runs/STOP_TRAINING')
    args = parser.parse_args()
    if args.stop_file.exists():
        parser.error(f'STOP active: {args.stop_file}')
    C.check()
    torch.manual_seed(15)
    torch.set_num_threads(args.threads)
    run = Run(args.phase, args.stop_file)
    if args.phase == 'clone':
        model, report = clone(run, args.minutes)
    else:
        model = load(args.init)[0] if args.init else Agent()
        model, report = ppo(run, model, args.minutes, seed=args.seed)
        report['init'] = str(args.init)
    save(run.folder / 'agent.pt', model, report)
    run.log(saved=str(run.folder / 'agent.pt'), **report)


if __name__ == '__main__':
    main()
