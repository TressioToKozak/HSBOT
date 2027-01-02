"""Policy and value network over the full observation; one logit per native action."""
import hashlib
import json
from pathlib import Path

import torch
from torch import nn

from . import contract as C

EMBED, TOKEN, CONTEXT = 24, 48, 256


def mlp(*sizes):
    layers = []
    for a, b in zip(sizes, sizes[1:]):
        layers += [nn.Linear(a, b), nn.ReLU()]
    return nn.Sequential(*layers)


class Agent(nn.Module):
    def __init__(self):
        super().__init__()
        self.embedding = nn.Embedding(C.N_CARDS, EMBED)
        self.minion = mlp(34 + EMBED, TOKEN)
        self.items = nn.ModuleDict({zone: mlp(43 + EMBED, TOKEN) for zone in ('hand', 'shop', 'choice')})
        flat = 68 + 7 * 9 + (19 + 8 + 7) * EMBED + (7 + 10 + 8) * TOKEN + TOKEN + 7 * TOKEN
        self.trunk = mlp(flat, CONTEXT, CONTEXT)
        self.simple = nn.Linear(CONTEXT, 8)
        self.context = nn.Linear(CONTEXT, TOKEN)
        self.heads = nn.ModuleDict({name: nn.Sequential(nn.Linear(2 * TOKEN, TOKEN), nn.ReLU(), nn.Linear(TOKEN, n))
                                    for name, n in dict(buy=1, sell=1, activate=1, choose=1, play=8).items()})
        self.pairs = nn.ModuleDict({name: nn.Linear(2 * TOKEN, TOKEN)
                                    for name in ('magnet_from', 'magnet_to', 'move_from', 'move_to')})
        self.value = nn.Sequential(nn.Linear(CONTEXT, 64), nn.ReLU(), nn.Linear(64, 1))

    def forward(self, features, cards):
        n = len(features)
        # Late-game stats reach the thousands; a signed log keeps them ordered and bounded.
        features = features.sign() * features.abs().log1p()
        embedded = self.embedding(cards)
        shapes = {name: (count, size) for name, count, size in C.FEATURE_BLOCKS}
        block = {name: features[:, part].reshape(n, *shapes[name]) for name, part in C.FEATURES.items()}
        card = {name: embedded[:, part] for name, part in C.CARDS.items()}
        zone = {name: torch.cat((block[name], card[name]), -1) for name in
                ('board', 'hand', 'shop', 'choice', 'opponent_board')}
        board = self.minion(zone['board'])
        hand, shop, choice = (self.items[name](zone[name]) for name in ('hand', 'shop', 'choice'))
        enemies = self.minion(zone['opponent_board']).reshape(n, 7, 7, TOKEN).mean(2)
        context = self.trunk(torch.cat([part.flatten(1) for part in (
            block['global'], block['opponent'], card['misc'], card['trinket'], card['opponent'],
            board, hand, shop, choice.amax(1), enemies)], 1))
        shared = self.context(context)[:, None]

        def joined(tokens):
            return torch.cat((tokens, shared.expand(-1, tokens.shape[1], -1)), -1)
        board, hand, shop, choice = map(joined, (board, hand, shop, choice))

        def pair(a, first, b, second):
            return (self.pairs[a](first) @ self.pairs[b](second).transpose(1, 2)).flatten(1) / TOKEN ** .5
        logits = torch.cat((
            self.simple(context), self.heads['buy'](shop).flatten(1), self.heads['sell'](board).flatten(1),
            self.heads['activate'](board).flatten(1), self.heads['choose'](choice).flatten(1),
            self.heads['play'](hand).flatten(1), pair('magnet_from', hand, 'magnet_to', board),
            pair('move_from', board, 'move_to', board)), 1)
        return logits, self.value(context)[:, 0]


def masked(logits, legal):
    return logits.masked_fill(~legal, -1e9)


def save(path, model, report):
    """Never overwrites an existing checkpoint."""
    with open(path, 'xb') as stream:
        torch.save(dict(format='season15-v1', model=model.state_dict(), contract=C.check(), report=report), stream)


WEIGHTS = Path(__file__).parent / 'weights/agent_weights.pt'


def load_published():
    """The weights shipped with the code: a bare state_dict, tied to its engine by model_config.json."""
    config, contract = json.loads((Path(__file__).parent / 'model_config.json').read_text('utf-8')), C.check()
    if any(config['engine'][k] != contract[k]
           for k in ('game_version', 'rules_version', 'source_hash', 'catalog_sha256')):
        raise ValueError('The published weights were trained for a different engine')
    if hashlib.sha256(WEIGHTS.read_bytes()).hexdigest() != config['checkpoint']['sha256']:
        raise ValueError(f'SHA-256 of {WEIGHTS.name} differs from model_config.json: download it again')
    model = Agent()
    model.load_state_dict(torch.load(WEIGHTS, map_location='cpu', weights_only=True))
    return model.eval(), config['checkpoint']['training']


def load(path):
    if Path(path).resolve() == WEIGHTS.resolve():
        return load_published()
    data = torch.load(path, map_location='cpu', weights_only=True)
    if data.get('format') != 'season15-v1' or data['contract'] != C.check():
        raise ValueError('Checkpoint does not match the installed engine')
    model = Agent()
    model.load_state_dict(data['model'])
    return model.eval(), data['report']
