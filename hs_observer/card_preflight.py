"""Explain Buy/Play evidence per field. Never infers costs from net gold deltas."""
from .knowledge import known
from .client_actions import current_contract,value
from .play_validation import check_play


def card_preflight(state,action):
    if 8<=action<16:area,slot,kind='shop',action-8,'buy'
    elif 46<=action<126:area,slot,kind='hand',(action-46)//8,'play'
    else:raise ValueError('Expected Buy or Play index')
    matches=[c for c in state.get('zones',{}).get(area,{}).get('cards',[]) if known(c.get('slot',{})) and c['slot']['value']==slot]
    card=matches[0] if len(matches)==1 else {}
    gold=value(state.get('fields',{}).get('gold',{}));price=value(card.get('cost',{}))
    if isinstance(gold,list):gold=gold[0] if gold else None
    checks={
        'shopping_phase':value(state.get('phase',{}))=='shopping',
        'unobstructed':value(state.get('client_ui',{}).get('unobstructed',{})) is True,
        'confirmed_slot':len(matches)==1,
        'present':value(card.get('present',{})) is True,
        'supported_kind':value(card.get('kind',{})) in (('minion','spell','tavern_spell') if kind=='buy' else ('minion',)),
        'live_cost':type(value(card.get('cost',{}))) is int and value(card.get('cost',{}))>=0 and card.get('cost',{}).get('source')!='cached_bg_catalog',
        'gold':known(state.get('fields',{}).get('gold',{})),
        'affordable':type(gold) is int and type(price) is int and gold>=price>=0,
        'current_frame_binding':bool(state.get('client_evidence_frame')),
        'no_transient_interaction':not bool(state.get('transient_card_candidates')),
    }
    interaction=card.get('interaction',{})
    checks[kind+'_enabled']=value(interaction.get(kind+'_enabled',{})) is True
    if kind=='buy':
        count=value(state.get('zones',{}).get('hand',{}).get('count',{}))
        checks['hand_capacity']=type(count) is int and 0<=count<10
    else:
        n=value(state.get('zones',{}).get('board',{}).get('count',{}));pos=(action-46)%8
        checks.update(no_target=value(interaction.get('requires_target',{})) is False,
            no_lock=value(card.get('locked',{}))==0,no_unplayable=value(card.get('unplayable',{})) is False,
            board_position=type(n) is int and 0<=n<7 and pos<=n)
    proof=current_contract(state,action)
    negative=check_play(state,action) if kind=='play' else None
    status='illegal' if negative and negative['status']=='illegal' else 'confirmed' if proof and proof['status']=='confirmed' and all(checks.values()) else 'unknown'
    return dict(action=action,kind=kind,slot=slot,status=status,checks=checks,
        missing=[k for k,v in checks.items() if not v],card_family=card.get('family'),
        catalog_cost=card.get('catalog_cost'),live_cost=card.get('cost'),
        blockers=(negative['reasons'] if status=='illegal' else proof['blockers'] if proof else ['No current frame-bound client contract']),
        cost_scope='Visible current payable cost; net gold change and cached catalog cost are not substitutes',
        executable=False,geometry=negative)


def card_preflights(state):
    rows=[]
    for area in ('shop','hand'):
        slots={c['slot']['value'] for c in state.get('zones',{}).get(area,{}).get('cards',[])
               if known(c.get('slot',{})) and type(c['slot']['value']) is int}
        for slot in sorted(slots):
            if area=='shop' and 0<=slot<8:rows.append(card_preflight(state,8+slot))
            if area=='hand' and 0<=slot<10:
                rows.extend(card_preflight(state,46+slot*8+pos) for pos in range(8))
    return rows
