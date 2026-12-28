"""Rank historical client-option candidates with the existing partial agent.

This is NOT screen inference or an executor. No missing price/gold/type is filled.
"""
from collections import Counter
from .knowledge import fact
from partial_agent.observation import encode,HISTORY
from .log_scope import packet_supported,shared_candidate,DUOS


def observation(packet):
    state=dict(source='historical_bg_client_options',phase=fact(),hero={},fields={},rules={},controls={},zones={})
    for area in ('shop','board','hand'):state['zones'][area]=dict(count=fact(),complete=fact(),cards=[])
    local=packet['local_controller'];by_area={a:{} for a in state['zones']}
    if local is None:return state
    def add(area,e):
        if not e or type(e['position']) is not int or e['position']<1:return
        slot=e['position']-1;old=by_area[area].get(slot)
        if old is False:return
        if old is not None and old['entity_id']!=e['entity_id']:by_area[area][slot]=False
        elif slot not in by_area[area]:by_area[area][slot]=e
    for e in packet.get('local_entities',[]):
        if e['zone']=='HAND':add('hand',e)
        elif e['zone']=='PLAY' and e.get('card_type')=='MINION':add('board',e)
    for e in packet.get('shop_entities',[]):add('shop',e)
    for option in packet['options']:
        main=option['entity']
        if main and main['zone']=='HAND' and main['controller']==local:add('hand',main)
        kind=main['card_id'] if main else None
        if kind in ('TB_BaconShop_DragBuy','TB_BaconShop_DragSell'):
            for target in option['targets']:
                e=target['entity']
                if e and e['zone']=='PLAY' and ((kind.endswith('DragBuy') and e['controller']!=local) or
                    (kind.endswith('DragSell') and e['controller']==local)):
                    add('shop' if kind.endswith('DragBuy') else 'board',e)
    for area,slots in by_area.items():
        for slot,e in sorted(slots.items()):
            if not e or slot>=dict(shop=8,board=7,hand=10)[area]:continue
            def f(v):return fact(v,'confirmed',source='historical_client_options')
            kind={'MINION':'minion','SPELL':'spell','BATTLEGROUND_SPELL':'tavern_spell'}.get(e.get('card_type'))
            cost=e.get('cost') if area=='hand' else None
            state['zones'][area]['cards'].append(dict(slot=f(slot),present=f(True),identity=f(e['card_id']) if e['card_id'] else fact(),
                family=f(e['card_id']) if e['card_id'] else fact(),kind=f(kind) if kind else fact(),
                cost=f(cost) if type(cost) is int else fact(),entity_id=e['entity_id']))
    if packet.get('board_complete') is True:
        state['zones']['board']['count']=fact(packet['board_count'],'confirmed',source='historical_client_tags')
        state['zones']['board']['complete']=fact(True,'confirmed',source='historical_client_tags')
    if packet.get('shop_complete') is True:
        state['zones']['shop']['count']=fact(packet['shop_count'],'confirmed',source='historical_client_tags')
        state['zones']['shop']['complete']=fact(True,'confirmed',source='historical_client_tags')
    if packet.get('hand_complete') is True:
        state['zones']['hand']['count']=fact(packet['hand_count'],'confirmed',source='historical_client_tags')
        state['zones']['hand']['complete']=fact(True,'confirmed',source='historical_client_tags')
    return state


def review(agent,packets):
    history=[];frames=[];game=None
    for packet in packets:
        if not packet_supported(packet):continue
        key=(packet.get('source_id'),packet['game'],packet.get('mode'),packet.get('local_controller'))
        if game!=key:history=[];game=key
        state=observation(packet);history=(history+[encode(state)])[-HISTORY:]
        scores=agent.logits(history);order=scores.argsort(descending=True,stable=True).tolist()
        candidates={c['action']:c for c in packet['candidates'] if c['action']!=2 and
            (packet.get('mode')!=DUOS or shared_candidate(c))}
        selected=next((a for a in order if a in candidates),None)
        missing=['phase','gold','live_cost','screen_binding']
        missing.extend(area+'_completeness' for area in ('board','hand','shop') if packet.get(area+'_complete') is not True)
        frames.append(dict(game=packet['game'],mode=packet.get('mode'),action_scope=packet.get('action_scope'),source_id=packet.get('source_id'),packet_id=packet['packet_id'],log_time=packet['log_time'],
            raw_action=order[0],selected_action=selected,selected_rank=order.index(selected)+1 if selected is not None else None,
            candidate=candidates.get(selected),status='historical_model_proposal_not_screen_bound',executable=False,
            unknown_fields=missing,
            observed_cards=[dict(area=area,slot=c['slot']['value'],card_id=c['identity']['value']) for area,z in state['zones'].items() for c in z['cards']]))
    from .log_effects import verify
    by_packet={(p.get('source_id'),p['game'],p['packet_id']):i for i,p in enumerate(packets)}
    for frame in frames:
        i=by_packet[(frame['source_id'],frame['game'],frame['packet_id'])]
        if frame['candidate'] and i+1<len(packets):frame['observed_effect']=verify(packets[i],packets[i+1],frame['candidate'])
    return dict(source='historical_client_options_not_current_recommendation',frames=frames,
        summary=dict(model_frames=len(frames),selected_types=dict(Counter(f['candidate']['kind'] for f in frames if f['candidate'])),
        skipped_raw_proposals=sum(f['selected_rank'] is not None and f['selected_rank']>1 for f in frames),
        compatible_observed_effects=sum(f.get('observed_effect',{}).get('status')=='compatible_observed_effect' for f in frames),
        official_client_input_sent=False,screen_binding='unknown',proves_live_readiness=False))
