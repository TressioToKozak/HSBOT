"""One simulated match in which every move is stoppable and its effect is verified."""
import json
from pathlib import Path
from threading import Event

import numpy as np
import taverngym

from . import contract as C


class Stopped(RuntimeError):
    pass


class EffectError(RuntimeError):
    pass


def ids(items, key):
    return [item[key] for item in items]


def player(game, seat=0):
    state = json.loads(game.state_json())
    return dict(state['players'][seat], turn=state['turn'], phase=state['phase'])


def kind(action):
    for name, first, last in (
            ('end', 0, 0), ('refresh', 1, 1), ('freeze', 2, 2), ('upgrade', 3, 3), ('hero_power', 4, 5),
            ('dark_gift', 6, 6), ('cancel', 7, 7), ('buy', 8, 15), ('sell', 16, 22), ('activate', 23, 29),
            ('choose', 30, 45), ('play', 46, 125), ('magnetize', 126, 195), ('hand_page', 196, 196),
            ('move', 197, 244)):
        if first <= action <= last:
            return name
    raise ValueError(f'Action out of range: {action}')


def effect_error(before, action, after):
    """Postcondition of an action, stated independently of the engine code. None when it holds.

    Cards may add side effects (gold, summons, choices), so only what must always hold is checked.
    """
    name = kind(action)
    if before == after:
        return f'{name}: nothing changed'
    board, hand, shop = ids(before['board'], 'eid'), ids(before['hand'], 'hid'), ids(before['shop'], 'sid')
    opened_choice = len(after['pending']) > len(before['pending'])
    if name == 'end':
        if not (after['ended_turn'] or after['turn'] != before['turn'] or after['phase'] != before['phase']):
            return 'end: the turn is still open'
    elif name == 'upgrade':
        if after['tier'] != before['tier'] + 1:
            return f"upgrade: tier {before['tier']} -> {after['tier']}"
    elif name == 'refresh':
        if not opened_choice and ids(after['shop'], 'sid') == shop:
            return 'refresh: same offers'
    elif name == 'freeze':
        if [s['frozen'] for s in before['shop']] == [s['frozen'] for s in after['shop']]:
            return 'freeze: no offer changed its frozen state'
    elif name == 'buy':
        if shop[action - 8] in ids(after['shop'], 'sid'):
            return 'buy: the offer is still in the tavern'
        if after['gold'] > before['gold'] and after['health'] == before['health'] and not opened_choice:
            return 'buy: gold increased'
    elif name == 'sell':
        if board[action - 16] in ids(after['board'], 'eid'):
            return 'sell: the minion is still on the board'
    elif name == 'play':
        slot = before['hand_page'] * 10 + (action - 46) // 8
        if hand[slot] in ids(after['hand'], 'hid') and not opened_choice:
            return 'play: the card is still in hand'
    elif name == 'magnetize':
        slot = before['hand_page'] * 10 + (action - 126) // 7
        if hand[slot] in ids(after['hand'], 'hid'):
            return 'magnetize: the card is still in hand'
        if len(after['board']) > len(before['board']):
            return 'magnetize: the card was summoned instead of attached'
    elif name == 'move':
        source, target = divmod(action - 196, 7)
        expected = board.copy()
        expected.insert(target, expected.pop(source))
        if ids(after['board'], 'eid') != expected:
            return f"move: expected order {expected}, got {ids(after['board'], 'eid')}"
    elif name == 'hand_page':
        if after['hand_page'] == before['hand_page']:
            return 'hand_page: same page'
    elif name == 'choose' and 'HeroSelect' in before['pending'][-1]:
        # Some heroes open a second choice at once, still in the hero selection phase.
        offered = before['pending'][-1]['HeroSelect']['options'][action - 30]
        if after['hero'] != offered:
            return f"choose: picked hero {offered}, got {after['hero']}"
    return None


def legal_mask(game, seat=0):
    return np.frombuffer(game.legal_mask(seat), dtype=np.uint8).astype(bool)


class NoRepeat:
    """Ends cycles of a deterministic policy, such as play, cancel, play.

    The engine has no default limit of moves per turn. In one turn, an action already taken from an
    identical observation is not offered again, so the policy falls through to its next choice.
    Board moves alone can reach thousands of distinct positions, so after `LIMIT` moves the turn must end.
    """
    LIMIT = 150

    def __init__(self):
        self.turn, self.tried, self.moves, self.avoided, self.forced = None, {}, 0, 0, 0

    def allowed(self, turn, observation, mask):
        if turn != self.turn:
            self.turn, self.tried, self.moves = turn, {}, 0
        self.key = hash((*observation, mask.tobytes()))
        used = self.tried.setdefault(self.key, set())
        if self.moves >= self.LIMIT and mask[0]:
            self.forced += 1
            return np.arange(len(mask)) == 0
        result = mask.copy()
        result[list(used)] = False
        if not result.any():
            raise RuntimeError('Every legal action was already tried in this position')
        self.avoided += bool(used)
        return result

    def chosen(self, action):
        self.tried[self.key].add(action)
        self.moves += 1


class VerifiedMatch:
    """Seat 0 is the agent, the other seats are the engine's scripted bots."""

    def __init__(self, seed, *, stop_file=None, log=None):
        self.game = taverngym.Game(seed=seed)
        self.stop_event = Event()
        self.stop_file = Path(stop_file) if stop_file else None
        self.log = log or (lambda event, payload: None)
        self.verified = 0
        self.failed = False

    def stop(self):
        self.stop_event.set()

    def check_stop(self):
        if self.stop_event.is_set() or (self.stop_file is not None and self.stop_file.exists()):
            self.stop_event.set()  # Removing the file does not resume this match.
            raise Stopped('Emergency stop')

    def act(self, action):
        """Apply one move of seat 0 and prove its effect. Nothing is retried after a failure."""
        if self.failed:
            raise EffectError('A previous move was not confirmed')
        self.check_stop()
        if type(action) is not int or not 0 <= action < C.LAYOUT['N_ACTIONS'] or not legal_mask(self.game)[action]:
            raise ValueError(f'Illegal action: {action}')
        before = player(self.game)
        predicted = self.game.copy()
        predicted.step(0, action)
        self.check_stop()  # Last point at which the match is still unchanged.
        self.game.step(0, action)
        after = player(self.game)
        error = effect_error(before, action, after)
        if error is None and self.game.state_json() != predicted.state_json():
            error = f'{kind(action)}: result differs from the predicted state'
        self.log('move', dict(index=self.verified, action=action, name=taverngym.action_name(action),
                              turn=before['turn'], status='mismatch' if error else 'confirmed', error=error))
        if error:
            self.failed = True
            raise EffectError(error)
        self.verified += 1
        return after

    def play_bots(self):
        """Let the scripted seats act until the agent must move or the match ends."""
        while not self.game.is_over() and not self.game.needs_action(0):
            self.check_stop()
            self._bot_round()

    def _bot_round(self):
        moved = False
        for seat in range(1, self.game.num_players):
            if self.game.needs_action(seat):
                self.game.step(seat, self.game.bot_action(seat))
                moved = True
        if not moved and not self.game.is_over() and not self.game.needs_action(0):
            raise RuntimeError('Simulator stalled')

    def run(self, policy, max_moves=5000):
        for _ in range(max_moves):
            self.play_bots()
            if self.game.is_over():
                break
            self.act(int(policy(self.game)))
        else:
            raise RuntimeError('Move limit reached')
        place = int(self.game.placements()[0])
        self.log('result', dict(placement=place, turn=self.game.turn, verified=self.verified))
        return place
