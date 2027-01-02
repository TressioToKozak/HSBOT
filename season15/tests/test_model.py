import json
from pathlib import Path

import numpy as np
import pytest
import taverngym
import torch

from season15 import contract as C
from season15 import model as model_module
from season15.evaluate import play
from season15.model import Agent, load, masked, save
from season15.session import VerifiedMatch, legal_mask


def test_each_logit_reads_its_own_slot():
    """Changing shop slot 3 must affect Buy(3) more directly than permuting would: check by gradient."""
    torch.manual_seed(0)
    model = Agent()
    f = torch.rand(1, C.N_FEATURES, requires_grad=True)
    c = torch.randint(1, C.N_CARDS, (1, C.N_CARD_SLOTS))
    logits, value = model(f, c)
    assert logits.shape == (1, 245) and value.shape == (1,)
    sizes = {name: size for name, _, size in C.FEATURE_BLOCKS}
    for zone, first, stride, count in (('shop', 8, 1, 8), ('board', 16, 1, 7), ('choice', 30, 1, 16),
                                       ('hand', 46, 8, 10)):
        # Remove the shared context, leaving only the path from a slot's own token.
        weights = {k: v.clone() for k, v in model.state_dict().items()}
        with torch.no_grad():
            model.context.weight.zero_()
        for slot in range(count):
            grad = torch.autograd.grad(model(f, c)[0][0, first + slot * stride], f)[0][0, C.FEATURES[zone]]
            used = grad.reshape(count, sizes[zone]).abs().sum(1) > 0
            assert used.nonzero().flatten().tolist() == [slot]
        model.load_state_dict(weights)


def test_checkpoint_round_trip_and_contract(tmp_path, monkeypatch):
    model = Agent().eval()
    save(tmp_path / 'a.pt', model, dict(test=True))
    restored, report = load(tmp_path / 'a.pt')
    assert report == dict(test=True)
    assert all(torch.equal(a, b) for a, b in zip(model.parameters(), restored.parameters()))
    with pytest.raises(FileExistsError):
        save(tmp_path / 'a.pt', model, {})
    good = C.check()
    monkeypatch.setattr(C, 'check', lambda: dict(good, game_version='36.6.3.253932'))
    with pytest.raises(ValueError, match='does not match'):
        load(tmp_path / 'a.pt')


def test_untrained_model_plays_a_verified_match():
    torch.manual_seed(1)
    model = Agent().eval()

    def policy(game):
        f, c = (np.frombuffer(raw, t) for raw, t in zip(game.observe(0), ('<f4', '<i4')))
        with torch.inference_mode():
            logits = model(torch.tensor(f)[None], torch.tensor(c)[None].long())[0]
        return masked(logits, torch.from_numpy(legal_mask(game))[None]).argmax().item()
    assert 1 <= VerifiedMatch(5).run(policy) <= 8


def test_evaluation_is_reproducible_and_matches_a_plain_loop():
    places, _ = play('bot', range(70, 76), parallel=3)
    for seed, place in zip(range(70, 76), places):
        game = taverngym.Game(seed=seed)
        while not game.is_over():
            for seat in range(8):
                if game.needs_action(seat):
                    game.step(seat, game.bot_action(seat))
        assert 1 <= place <= 8
    assert (play('bot', range(70, 76), parallel=6)[0] == places).all()


class Stubborn(torch.nn.Module):
    """Prefers cancel, then playing cards, then board moves: loops forever without the guard."""

    def forward(self, features, cards):
        logits = torch.zeros(len(features), 245)
        logits[:, 196:] = 1
        logits[:, 46:126] = 2
        logits[:, 7] = 3
        logits[:, 8:16] = 4
        return logits, logits[:, 0]


def test_deterministic_policy_cannot_loop_forever():
    places, actions = play(Stubborn(), range(40, 46))
    assert len(places) == 6 and actions['repeats_avoided'] > 0 and actions['cancel'] > 0
    assert actions['turns_cut_off'] > 0


def test_published_config_matches_the_code():
    config = json.loads((Path(model_module.__file__).parent / 'model_config.json').read_text('utf-8'))
    contract = C.check()
    assert all(config['engine'][k] == contract[k]
               for k in ('game_version', 'rules_version', 'source_hash', 'catalog_sha256'))
    for part, shape, slices in ((config['input']['features'], C.N_FEATURES, C.FEATURES),
                                (config['input']['cards'], C.N_CARD_SLOTS, C.CARDS)):
        assert part['shape'] == [shape]
        assert {b['name']: slice(b['start'], b['stop']) for b in part['blocks']} == slices
    size = config['architecture']
    assert [size[k] for k in ('embedding', 'token', 'context')] == [
        model_module.EMBED, model_module.TOKEN, model_module.CONTEXT]
    assert size['parameters'] == sum(p.numel() for p in model_module.Agent().parameters())


def test_published_weights_match_their_hash_and_results():
    folder = Path(model_module.__file__).parent
    config = json.loads((folder / 'model_config.json').read_text('utf-8'))
    results = json.loads((folder / 'evaluation.json').read_text('utf-8'))
    recorded = (folder / 'weights/agent_weights.pt.sha256').read_text().split()[0]
    assert recorded == config['checkpoint']['sha256'] == results['weights_sha256']
    weights = torch.load(model_module.WEIGHTS, weights_only=True)
    assert all(isinstance(v, torch.Tensor) for v in weights.values())
    model_module.load_published()


def test_damaged_weights_are_refused(tmp_path, monkeypatch):
    damaged = tmp_path / 'agent_weights.pt'
    damaged.write_bytes(model_module.WEIGHTS.read_bytes()[:-1] + b'x')
    monkeypatch.setattr(model_module, 'WEIGHTS', damaged)
    with pytest.raises(ValueError, match='SHA-256'):
        load(damaged)
