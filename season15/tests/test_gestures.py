import numpy as np
import pytest
import taverngym

from season15.app import describe, observe
from season15.gestures import BUTTONS, SIZE, Fit, Scene, decode, gesture

SCREENS = [Fit(*s) for s in ((1476, 830), (1920, 1080), (1366, 768), (2560, 1440), (1280, 1024))]


@pytest.mark.parametrize('first', range(0, 24, 8))
def test_every_legal_action_survives_the_round_trip(first):
    """Random play reaches unusual choices; each legal action must decode back to itself."""
    seen = set()
    for seed in range(first, first + 8):
        rng, game = np.random.default_rng(seed), taverngym.Game(seed=seed)
        while not game.is_over():
            for seat in range(8):
                if not game.needs_action(seat):
                    continue
                action = game.bot_action(seat)
                if seat == 0:
                    view, scene, mask = observe(game)
                    for a in np.flatnonzero(mask).tolist():
                        start, end = gesture(scene, a)
                        for x, y in (start, end or start):
                            assert 0 <= x < SIZE[0] and 0 <= y < SIZE[1]
                        for fit in SCREENS:
                            pixels = [tuple(map(round, fit.to_window(p))) for p in (start, end or start)]
                            assert decode(scene, *map(fit.to_design, pixels)) == a, (
                                seed, game.turn, taverngym.action_name(a), view['me']['pending'])
                        assert describe(a, view, scene)
                        seen.add(a)
                    if seed % 2:
                        action = int(rng.choice(np.flatnonzero(mask)))
                game.step(seat, action)
    assert len(seen) > 80


def test_meaningless_gestures_are_ignored():
    scene = Scene(3, 2, [True, False])
    shop, board = scene.shop_cards[0], scene.board_cards[0]
    assert decode(scene, (5, 5), (5, 5)) is None
    assert decode(scene, (shop[0] + 9, shop[1] + 9), (shop[0] + 90, shop[1] + 20)) is None
    assert decode(scene, (board[0] + 9, board[1] + 9), (board[0] + 40, board[1] + 40)) is None
    choosing = Scene(3, 2, [True], options=3)
    x, y = (BUTTONS[1][0] + BUTTONS[1][2]) / 2, 30
    assert decode(scene, (x, y), (x, y)) == 1 and decode(choosing, (x, y), (x, y)) is None
