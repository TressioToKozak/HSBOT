"""Named contract verified against obs.rs, actions.rs and native layout()."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CLIENT_VERSION='36.6.3.253932'
RULES_VERSION='36.6.3'
RACES='BEAST DEMON DRAGON ELEMENTAL MECHANICAL MURLOC PIRATE QUILBOAR UNDEAD ABERRATION NAGA'.split()
KEYWORDS='TAUNT DIVINE_SHIELD WINDFURY REBORN VENOMOUS POISONOUS STEALTH MAGNETIC MEGA_WINDFURY CLEAVE IMMUNE IMMUNE_ATTACKING'.split()
GLOBALS='turn hero_selection game_over alive_players alive health armor gold max_gold_bonus gold_next_turn tier upgrade_price refresh_price minion_price free_refreshes frozen power0_usable power0_price power0_uses power1_usable power1_price power1_uses dark_gift_usable dark_gift_uses trinket_count deity_attack deity_health won_last lost_last spell_attack spell_health gem_attack gem_health board_count hand_count has_deity hand_queue_count next_is_ghost tavern_attack tavern_health effect_count chronum'.split()
MINION=['present','attack','health','max_health','tier','golden','attached_count','shield_hits']+['keyword.'+k for k in KEYWORDS]+['race.'+r for r in RACES]
ITEM=['present','is_minion','cost','locked','temporary','combined','frozen_or_doomed','kept','marked']+['payload.'+n for n in MINION]


def names():
    features=['global.'+n for n in GLOBALS]+['global.lobby_race.'+r for r in RACES]
    features += [f'quest[{i}].{n}' for i in range(3) for n in ('present','progress')]
    features += [f'pending.kind[{i}]' for i in range(9)]
    for area,count,fields in [('board',7,MINION),('hand',10,ITEM),('shop',8,ITEM),('choice',16,ITEM)]:
        features += [f'{area}[{i}].{n}' for i in range(count) for n in fields]
    features += [f'opponent[{i}].{n}' for i in range(7) for n in ('present','alive','health','armor','tier','board_count','placement','last','next')]
    features += [f'opponent[{i}].board[{j}].{n}' for i in range(7) for j in range(7) for n in MINION]
    cards=['hero','power[0]','power[1]','deity','pending_source']
    cards += [f'quest[{i}].{n}' for i in range(3) for n in ('card','reward','owned_reward')]
    cards += [f'secret[{i}]' for i in range(5)]
    for area,count in [('board',7),('hand',10),('shop',8),('choice',16),('trinket',8),('opponent_hero',7)]:
        cards += [f'{area}[{i}]' for i in range(count)]
    cards += [f'opponent[{i}].board[{j}]' for i in range(7) for j in range(7)]
    assert len(features)==3227 and len(cards)==124
    return features,cards


FEATURE_NAMES,CARD_NAMES=names()
FEATURE_INDEX={name:i for i,name in enumerate(FEATURE_NAMES)}
CARD_INDEX={name:i for i,name in enumerate(CARD_NAMES)}
EXPECTED_LAYOUT=dict(MINION_F=31,ITEM_F=40,GLOBAL_F=53,N_QUESTS=3,QUEST_F=2,N_SECRETS=5,OPP_F=9,N_OPP=7,
                     PENDING_KINDS=9,N_SHOP=8,N_BOARD=7,N_HAND=10,N_CHOICE=16,N_POS=8,N_POWERS=2,
                     A_END=0,A_REFRESH=1,A_FREEZE=2,A_UPGRADE=3,A_HERO_POWER=4,A_DARK_GIFT=6,A_CANCEL=7,
                     A_BUY=8,A_SELL=16,A_ACTIVATE=23,A_CHOOSE=30,A_PLAY=46,A_MAGNETIZE=126,A_MOVE=196,
                     N_ACTIONS=245,OBS_FLOATS=3227,OBS_CARDS=124)


def runtime_contract():
    import taverngym
    layout=dict(taverngym.layout())
    errors=[]
    if layout!=EXPECTED_LAYOUT: errors.append('native_layout_mismatch')
    if taverngym.game_version()!=CLIENT_VERSION or taverngym.server_rules_version()!=RULES_VERSION:
        errors.append('native_version_mismatch')
    raw=(ROOT/'crates/taverngym/data/cards.json').read_bytes()
    return dict(valid=not errors,errors=errors,client_version=taverngym.game_version(),
                rules_version=taverngym.server_rules_version(),layout=layout,
                catalog_sha256=hashlib.sha256(raw).hexdigest(),
                checkpoint_catalog_lineage='unrecorded_in_legacy_checkpoint')


def card_table():
    rows=json.loads((ROOT/'crates/taverngym/data/cards.json').read_text(encoding='utf-8'))['cards']
    return {row['id']:dict(row,embedding_index=i+1) for i,row in enumerate(rows)}
