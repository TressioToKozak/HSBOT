import json

import numpy as np
import pytest
import taverngym

from season15 import contract as C
from season15.session import kind, legal_mask


def test_installed_engine_matches():
    assert C.check()['game_version'] == '37.2.2.260263'


def test_any_mismatch_is_reported(monkeypatch):
    monkeypatch.setitem(C.LAYOUT, 'MINION_F', 31)
    monkeypatch.setattr(C, 'N_CARDS', 3984)
    with pytest.raises(RuntimeError, match='MINION_F.*N_CARDS'):
        C.check()


def test_card_indices_follow_the_catalog():
    cards = json.loads(taverngym.catalog_json())
    assert len(cards) == C.N_CARDS - 1 and len({c['id'] for c in cards}) == len(cards)
    for card in cards:
        assert taverngym.card_info(card['cid'] + 1)[0] == card['id']


def test_action_names_agree_with_kinds():
    prefixes = dict(end='EndTurn', refresh='Refresh', freeze='Freeze', upgrade='Upgrade', hero_power='HeroPower',
                    dark_gift='DarkGift', cancel='Cancel', buy='Buy', sell='Sell', activate='Activate',
                    choose='Choose', play='Play', magnetize='Magnetize', hand_page='NextHandPage', move='Move')
    for action in range(245):
        assert taverngym.action_name(action).startswith(prefixes[kind(action)])


def test_observation_blocks_match_the_game_state():
    """Blocks are compared with the JSON state, which the engine builds separately."""
    for seed in range(6):
        game = taverngym.Game(seed=seed)
        while not game.is_over():
            for seat in range(8):
                if not game.needs_action(seat):
                    continue
                if seat == 0:
                    compare(game)
                game.step(seat, game.bot_action(seat))


def compare(game):
    f, c = (np.frombuffer(raw, dtype=t) for raw, t in zip(game.observe(0), ('<f4', '<i4')))
    assert np.isfinite(f).all() and c.min() >= 0 and c.max() < C.N_CARDS
    me = json.loads(game.state_json())['players'][0]
    block = {n: f[s].reshape(count, size) for (n, count, size), s in zip(C.FEATURE_BLOCKS, C.FEATURES.values())}
    assert block['global'][0, 7] == pytest.approx(me['gold'] / 10)
    assert block['global'][0, 10] == pytest.approx(me['tier'] / 6)
    assert c[0] == (me['hero'] or 0) + (me['hero'] is not None)
    for zone in ('board', 'hand', 'shop'):
        rows = [m if zone == 'board' else m['item'] for m in me[zone]]
        assert (block[zone][:, 0] > .5).sum() == min(len(rows), len(block[zone]))
        for i, item in enumerate(rows[:len(block[zone])]):
            minion = item if zone == 'board' else item.get('Minion')
            card = minion['card'] if minion else item['Spell']['card']
            assert c[C.CARDS[zone]][i] == card + 1
            if minion:
                stats = block[zone][i][0 if zone == 'board' else 9:]
                np.testing.assert_allclose(stats[:3], [1, minion['atk'] / 10, minion['hp'] / 10], rtol=1e-5)
    assert legal_mask(game).any()
