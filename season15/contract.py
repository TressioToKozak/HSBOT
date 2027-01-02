"""Every index the agent relies on, checked against the installed engine before use."""
import hashlib

import taverngym

GAME_VERSION = '37.2.2.260263'
RULES_VERSION = '37.2.2'
# Engine sources: MCG-NJU/AutoTavern pull request 5, commit 4dcbdc8.
SOURCE_HASH = '713517e71aaef10b'

LAYOUT = dict(
    MINION_F=34, ITEM_F=43, GLOBAL_F=53, N_QUESTS=3, QUEST_F=2, N_SECRETS=5, OPP_F=9, N_OPP=7,
    PENDING_KINDS=9, N_SHOP=8, N_BOARD=7, N_HAND=10, N_CHOICE=16, N_POS=8, N_POWERS=2,
    A_END=0, A_REFRESH=1, A_FREEZE=2, A_UPGRADE=3, A_HERO_POWER=4, A_DARK_GIFT=6, A_CANCEL=7,
    A_BUY=8, A_SELL=16, A_ACTIVATE=23, A_CHOOSE=30, A_PLAY=46, A_MAGNETIZE=126, A_MOVE=196,
    N_ACTIONS=245, OBS_FLOATS=3497, OBS_CARDS=124)
N_CARDS = 4288
A_HAND_PAGE = 196  # Was the always-illegal Move(0, 0) in 36.6.3.

# Feature blocks: (name, entities, features per entity), in the order obs.rs writes them.
FEATURE_BLOCKS = (('global', 1, 68), ('board', 7, 34), ('hand', 10, 43), ('shop', 8, 43),
                  ('choice', 16, 43), ('opponent', 7, 9), ('opponent_board', 49, 34))
CARD_BLOCKS = (('misc', 19), ('board', 7), ('hand', 10), ('shop', 8), ('choice', 16),
               ('trinket', 8), ('opponent', 7), ('opponent_board', 49))


def slices(blocks):
    result, start = {}, 0
    for name, *shape in blocks:
        size = shape[0] * (shape[1] if len(shape) > 1 else 1)
        result[name] = slice(start, start + size)
        start += size
    return result, start


FEATURES, N_FEATURES = slices(FEATURE_BLOCKS)
CARDS, N_CARD_SLOTS = slices(CARD_BLOCKS)


def catalog_sha256():
    return hashlib.sha256(taverngym.catalog_json().encode()).hexdigest()


def check():
    """Return the contract stored in checkpoints, or raise listing every mismatch."""
    layout = dict(taverngym.layout())
    errors = [f'{k}: expected {v}, engine has {layout.get(k)}'
              for k, v in LAYOUT.items() if layout.get(k) != v]
    errors += [f'unknown layout entry {k}' for k in layout.keys() - LAYOUT.keys()]
    for name, actual, expected in (
            ('game_version', taverngym.game_version(), GAME_VERSION),
            ('rules_version', taverngym.server_rules_version(), RULES_VERSION),
            ('source_hash', taverngym.build_info()['source_hash'], SOURCE_HASH),
            ('N_CARDS', taverngym.N_CARDS, N_CARDS),
            ('features', N_FEATURES, taverngym.OBS_FLOATS),
            ('card slots', N_CARD_SLOTS, taverngym.OBS_CARDS)):
        if actual != expected:
            errors.append(f'{name}: expected {expected}, got {actual}')
    if errors:
        raise RuntimeError('Engine contract mismatch: ' + '; '.join(errors))
    return dict(game_version=GAME_VERSION, rules_version=RULES_VERSION, source_hash=SOURCE_HASH,
                catalog_sha256=catalog_sha256(), layout=layout, n_cards=N_CARDS)
