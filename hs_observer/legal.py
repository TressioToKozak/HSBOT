"""Independent partial action constraints. Unknown is -1, never False by default."""
import numpy as np
from .knowledge import known


def visible_actions(state):
    values=np.full(245,-1,np.int8)
    reasons=['Brak potwierdzonych warunkow legalnosci']*245
    def set_action(index,value,reason):
        values[index]=int(value);reasons[index]=reason
    def value(reading): return reading['value'] if known(reading) else None
    rules=state.get('rules',{})
    phase=value(state.get('phase',{}))
    active=value(rules.get('needs_action',{}))
    pending=value(rules.get('pending',{}))
    cap=value(rules.get('action_cap_reached',{}))
    skipping=value(rules.get('skipping',{}))
    if phase in ('combat','game_over') or active is False:
        values[:]=0;reasons[:]=['Brak tury akcji w tej fazie']*245
    elif pending is True or phase=='hero_selection':
        for i in range(245):
            if i!=7 and not 30<=i<46: set_action(i,False,'Oczekujacy wybor blokuje zwykle akcje')
    else:
        common=phase=='shopping' and active is True and pending is False
        if cap is True:
            for i in range(1,245): set_action(i,False,'Osiagniety limit akcji symulatora')
        elif skipping is True:
            for i in range(1,245):
                if i!=2: set_action(i,False,'Tura pomijana')
        ordinary=common and cap is False and skipping is False
        if common: set_action(0,True,'Potwierdzona aktywna tura bez oczekujacego wyboru')
        # This is a calibrated UI proof for this one button, not a fabricated
        # complete simulator state or a default value for pending/counters.
        freeze=state.get('controls',{}).get('freeze',{}).get('enabled',{})
        freeze_price=state.get('fields',{}).get('freeze_price',{})
        if (phase=='shopping' and pending is not True and cap is not True and active is not False
                and freeze.get('source') in ('calibrated_enabled_control_template','current_button_outline_cost')
                and value(freeze) is True and value(freeze_price)==0):
            set_action(2,True,'Potwierdzony aktywny darmowy przycisk zamrozenia w fazie zakupow')
        zones=state.get('zones',{})
        def count(area):
            result=value(zones.get(area,{}).get('count',{}))
            return result if type(result)==int and result>=0 else None
        def complete(area):
            return value(zones.get(area,{}).get('complete',{})) is True
        def slot_cards(area):
            return {c['slot']['value']:c for c in zones.get(area,{}).get('cards',[])
                    if known(c.get('slot',{})) and type(c['slot']['value'])==int
                    and value(c.get('present',{})) is True}
        board,hand,shop=slot_cards('board'),slot_cards('hand'),slot_cards('shop')
        if ordinary:
            for slot in board:
                if 0<=slot<7: set_action(16+slot,True,'Potwierdzony stronnik w slocie planszy')
            for a in board:
                for b in board:
                    if a!=b and 0<=a<7 and 0<=b<7: set_action(196+a*7+b,True,'Oba sloty planszy potwierdzone')
            n=count('board')
            if n is not None and 0<=n<7:
                for slot,card in hand.items():
                    if 0<=slot<10 and value(card.get('kind',{}))=='minion' and value(card.get('locked',{}))==0:
                        for position in range(n+1): set_action(46+slot*8+position,True,'Odblokowany stronnik i wolne miejsce')
        # Structural impossibilities need confirmed complete coverage, not missing detections.
        if common:
            for area,capacity in [('shop',8),('board',7),('hand',10)]:
                n=count(area)
                if not complete(area) or n is None or n>capacity: continue
                for slot in range(n,capacity):
                    if area=='shop': set_action(8+slot,False,'Potwierdzony pusty slot sklepu')
                    if area=='board':
                        set_action(16+slot,False,'Potwierdzony pusty slot planszy')
                        set_action(23+slot,False,'Potwierdzony pusty slot planszy')
                        for other in range(7):
                            set_action(196+slot*7+other,False,'Brak jednostki w slocie')
                            set_action(196+other*7+slot,False,'Brak jednostki w slocie')
                        for h in range(10): set_action(126+h*7+slot,False,'Brak celu magnetyzmu')
                    if area=='hand':
                        for pos in range(8): set_action(46+slot*8+pos,False,'Potwierdzony pusty slot reki')
                        for b in range(7): set_action(126+slot*7+b,False,'Potwierdzony pusty slot reki')
            for i in range(7): set_action(196+i*7+i,False,'Przesuniecie na ten sam slot nie jest akcja')
        for name,index in [('refresh',1),('freeze',2),('upgrade',3)]:
            button=state.get('controls',{}).get(name,{})
            if value(button.get('enabled',{})) is False: set_action(index,False,'Potwierdzony nieaktywny przycisk')
    # These impossibility proofs do not require inventing invisible turn flags.
    from .play_validation import check_play
    for index in range(46,126):
        if values[index]==0:
            continue
        validation=check_play(state,index)
        if validation['status']=='illegal':
            set_action(index,False,'; '.join(validation['reasons']))
    # A transient card must also block the partial/native route and UI fallback.
    # Keeping only the client contract blocked would still expose Freeze via UI.
    if state.get('transient_card_candidates'):
        for index in range(1,245):
            if values[index]==1:
                set_action(index,-1,'Karta poza slotami; brak potwierdzenia zakonczenia interakcji')
    import taverngym
    possible=[]
    for name,index in [('refresh',1),('freeze',2),('upgrade',3)]:
        reading=state.get('controls',{}).get(name,{}).get('enabled',{})
        if reading.get('value') is True and values[index]==-1:
            possible.append(dict(index=index,name=taverngym.action_name(index),status='uncertain',
                                 reason='Widoczny aktywny obrys; warunki regul nie sa kompletne'))
    return dict(values=values.tolist(),confirmed_legal=[i for i,v in enumerate(values) if v==1],
                confirmed_illegal=[i for i,v in enumerate(values) if v==0],
                unknown_count=int((values<0).sum()),possible_actions=possible,reasons=reasons)


def compare_masks(visible,native_mask=None):
    if native_mask is None:
        return dict(status='unavailable',mismatches=[],reason='Brak odpowiadajacego pelnego stanu TavernGym; nie tworzymy fikcyjnej maski')
    mask=np.asarray(native_mask)
    if mask.shape!=(245,) or mask.dtype!=np.bool_: raise ValueError('Invalid native legal mask')
    tri=np.asarray(visible['values'],dtype=np.int8)
    if tri.shape!=(245,) or not np.isin(tri,[-1,0,1]).all(): raise ValueError('Invalid visible action constraints')
    mismatches=np.flatnonzero((tri>=0)&(tri.astype(bool)!=mask)).tolist()
    return dict(status='mismatch' if mismatches else 'consistent_on_known_actions',mismatches=mismatches,
                compared_actions=int((tri>=0).sum()),unknown_actions=int((tri<0).sum()))


def audit_observation(observation,visible):
    report=compare_masks(visible,observation.legal_mask)
    if report['mismatches']: observation.blockers.append('legal_mask_disagreement:'+','.join(map(str,report['mismatches'])))
    return report
