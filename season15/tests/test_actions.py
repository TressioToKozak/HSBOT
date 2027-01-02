"""Exact results of every action family, on controlled positions in the real engine."""
import copy
import json

import numpy as np
import pytest
import taverngym

from season15.session import (EffectError, Stopped, VerifiedMatch, effect_error, ids, legal_mask, player)

CATALOG = json.loads(taverngym.catalog_json())
VANILLA = [c['id'] for c in CATALOG if c['kind'] == 'minion' and not c['text'] and not c['name'].startswith('Timewarped')
           and not c['id'].endswith('_G')]


def debug(match, cmd, **fields):
    match.game.debug(json.dumps(dict(cmd=cmd, p=0, **fields)))


@pytest.fixture
def match():
    match = VerifiedMatch(11)
    while player(match.game)['phase'] == 'HeroSelect':
        match.play_bots()
        match.act(match.game.bot_action(0))
    match.play_bots()
    for zone in ('board', 'hand', 'shop'):
        debug(match, 'clear_zone', zone=zone)
    debug(match, 'set_player', gold=10)
    return match


def minion(match, zone, card=None, atk=3, hp=4):
    debug(match, 'add_minion', zone=zone, card=card or VANILLA[0], atk=atk, hp=hp)


@pytest.mark.parametrize('choice', [0, 1])
def test_choose_hero(choice):
    match = VerifiedMatch(11)
    offered = player(match.game)['pending'][-1]['HeroSelect']['options']
    assert match.act(30 + choice)['hero'] == offered[choice]


def test_buy(match):
    minion(match, 'shop'), minion(match, 'shop', atk=7)
    before = player(match.game)
    after = match.act(9)
    assert after['gold'] == before['gold'] - 3
    assert after['hand'][0]['item']['Minion']['atk'] == 7 and len(after['shop']) == 1


def test_cannot_buy_without_gold(match):
    minion(match, 'shop')
    debug(match, 'set_player', gold=2)
    with pytest.raises(ValueError, match='Illegal'):
        match.act(8)


def test_sell(match):
    minion(match, 'board'), minion(match, 'board', atk=7)
    after = match.act(16)
    assert after['gold'] == 11 and [m['atk'] for m in after['board']] == [7]


@pytest.mark.parametrize('position', [0, 1, 2])
def test_play_minion_at_position(match, position):
    minion(match, 'board', atk=1), minion(match, 'board', atk=2), minion(match, 'hand', atk=9)
    after = match.act(46 + position)
    expected = [1, 2]
    expected.insert(position, 9)
    assert [m['atk'] for m in after['board']] == expected and not after['hand']


def test_targeted_spell(match):
    minion(match, 'board'), minion(match, 'board')
    debug(match, 'add_spell', zone='hand', card='BG28_897')  # Give a minion +2/+2.
    match.act(46)
    options = player(match.game)['pending'][-1]['Target']['options']
    board = player(match.game)['board']
    after = match.act(30 + options.index(board[1]['eid']))
    assert [(m['atk'], m['hp']) for m in after['board']] == [(3, 4), (5, 6)]
    assert not after['hand'] and not after['pending']


def test_untargeted_spell_bought_and_cast(match):
    debug(match, 'add_spell', zone='shop', card='BG28_810')  # Tavern Coin.
    gold = match.act(8)['gold']
    after = match.act(46)
    assert after['gold'] == gold + 1 and not after['hand']


def test_every_board_move(match):
    for attack in range(1, 8):
        minion(match, 'board', atk=attack)
    start = match.game.copy()
    for source in range(7):
        for target in range(7):
            if source == target:
                continue
            match.game = start.copy()
            expected = list(range(1, 8))
            expected.insert(target, expected.pop(source))
            assert [m['atk'] for m in match.act(196 + source * 7 + target)['board']] == expected


def test_magnetize(match):
    mech = next(c for c in CATALOG if c['kind'] == 'minion' and 'MAGNETIC' in str(c).upper().split('TEXT')[0]
                or c['kind'] == 'minion' and c['text'].startswith('Magnetic') and not c['id'].endswith('_G'))
    minion(match, 'board', mech['id'], 2, 2), minion(match, 'hand', mech['id'], 5, 6)
    after = match.act(126)
    assert len(after['board']) == 1 and after['board'][0]['atk'] >= 7 and not after['hand']


def test_refresh_upgrade_freeze_end(match):
    minion(match, 'shop')
    assert match.act(1)['gold'] == 9
    cost = player(match.game)['upgrade_cost']
    after = match.act(3)
    assert after['tier'] == 2 and after['gold'] == 9 - cost
    assert all(s['frozen'] for s in match.act(2)['shop'])
    kept = [s['item'] for s in player(match.game)['shop']]
    match.act(0)
    match.play_bots()
    now = player(match.game)
    assert now['turn'] == after['turn'] + 1
    cards = [next(iter(s['item'].values()))['card'] for s in now['shop']]
    assert cards[:len(kept)] == [next(iter(i.values()))['card'] for i in kept]


def test_hand_page(match):
    """Only Timewarp rewards exceed ten cards, so the larger hand is written into the saved state."""
    for attack in range(1, 11):
        minion(match, 'hand', atk=attack)
    state = json.loads(match.game.state_json())
    me = state['players'][0]
    state['next_eid'] += 100  # Keep the new identifiers apart from the existing ones.
    for attack in (11, 12):
        card = copy.deepcopy(me['hand'][0])
        card['hid'] = card['item']['Minion']['eid'] = state['next_eid']
        card['item']['Minion']['atk'] = attack
        state['next_eid'] += 1
        me['hand'].append(card)
    me['timewarp_hand_limit'] = 12
    match.game = taverngym.Game.from_json(json.dumps(state))
    assert legal_mask(match.game)[196]
    match.act(196)
    after = match.act(46)
    assert [m['atk'] for m in after['board']] == [11]
    assert [h['item']['Minion']['atk'] for h in after['hand']] == [*range(1, 11), 12]


def snapshot(match):
    return match.game.state_json()


def test_stop_leaves_the_match_unchanged(match):
    minion(match, 'shop')
    before = snapshot(match)
    match.stop()
    for _ in range(2):
        with pytest.raises(Stopped):
            match.act(8)
    with pytest.raises(Stopped):
        match.run(lambda game: 0)
    assert snapshot(match) == before and match.verified > 0


def test_stop_file_between_prediction_and_commit(match, tmp_path, monkeypatch):
    minion(match, 'shop')
    match.stop_file = tmp_path / 'STOP'
    before = snapshot(match)
    original, calls = match.check_stop, []

    def check():
        calls.append(1)
        if len(calls) == 2:
            match.stop_file.touch()
        original()
    monkeypatch.setattr(match, 'check_stop', check)
    with pytest.raises(Stopped):
        match.act(8)
    assert snapshot(match) == before
    match.stop_file.unlink()
    with pytest.raises(Stopped):  # Removing the file must not resume the match.
        original()


def test_wrong_engine_result_stops_the_match(match):
    minion(match, 'shop'), minion(match, 'shop', atk=7)

    class Faulty:
        """Buys a different offer than requested."""
        def __init__(self, game): self.game = game
        def __getattr__(self, name): return getattr(self.game, name)
        def step(self, seat, action): self.game.step(seat, 9 if action == 8 else action)
    match.game = Faulty(match.game)
    with pytest.raises(EffectError, match='still in the tavern'):
        match.act(8)
    with pytest.raises(EffectError, match='previous move'):
        match.act(9)


def test_verifier_rejects_each_false_effect(match):
    """A verifier that accepts anything would pass the tests above, so feed it wrong results."""
    minion(match, 'shop'), minion(match, 'board'), minion(match, 'board', atk=7), minion(match, 'hand')
    before = player(match.game)
    after = copy.deepcopy(before)
    after['turn_events'] = 'something unrelated changed'
    for action in (0, 1, 2, 3, 8, 16, 46, 126, 196, 197):
        assert effect_error(before, action, before), action
        assert effect_error(before, action, after), action


@pytest.mark.parametrize('action', [-1, 245, 9999, 8.0, None, True])
def test_bad_actions_are_rejected(match, action):
    before = snapshot(match)
    with pytest.raises(ValueError):
        match.act(action)
    assert snapshot(match) == before


@pytest.mark.parametrize('seed', range(20))
def test_full_matches(seed):
    rng = np.random.default_rng(seed)
    events = []
    match = VerifiedMatch(seed, log=lambda name, payload: events.append((name, payload)))
    place = match.run((lambda game: rng.choice(np.flatnonzero(legal_mask(game)))) if seed % 2
                      else lambda game: game.bot_action(0))
    assert 1 <= place <= 8 and events[-1][1]['verified'] == len(events) - 1
    assert all(p['status'] == 'confirmed' for _, p in events[:-1])
