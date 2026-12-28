"""Explicit shared-action scope, never a full Duos rules contract."""
SOLO='GT_BATTLEGROUNDS'
DUOS='GT_BATTLEGROUNDS_DUO'
SHARED_SCOPE='own_buy_sell_untargeted_play_refresh_freeze'


def mode_supported(mode, shared_duos=False):
    return mode==SOLO or (shared_duos and mode==DUOS)


def packet_supported(packet):
    return packet.get('complete') is True and (packet.get('mode')==SOLO or
        (packet.get('mode')==DUOS and packet.get('action_scope')==SHARED_SCOPE))


def shared_candidate(candidate):
    """Reject pass, teammate actions, choices, power, upgrade and unknown mapping."""
    action=candidate.get('action');kind=candidate.get('kind');slot=candidate.get('slot')
    if type(action) is not int:return False
    if kind in ('refresh','freeze'):return action==dict(refresh=1,freeze=2)[kind]
    if type(slot) is not int:return False
    if kind=='buy':return 0<=slot<8 and action==8+slot
    if kind=='sell':return 0<=slot<7 and action==16+slot
    if kind=='play':return (0<=slot<10 and action==46+8*slot and candidate.get('position')==0 and
        candidate.get('card_type') in ('MINION','SPELL','BATTLEGROUND_SPELL'))
    return False
