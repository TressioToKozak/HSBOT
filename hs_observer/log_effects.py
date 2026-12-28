"""Correlated archived events and entity transitions; never attribution to our bot."""
from .log_scope import packet_supported,shared_candidate,DUOS


def verify(before,after,candidate):
    result=dict(status='unknown',attribution='historical_client_not_bot',official_client_input_sent=False)
    if before.get('complete') is not True or after.get('complete') is not True:
        return dict(result,reason='Incomplete option snapshot')
    if not before.get('source_id') or before['source_id']!=after.get('source_id'):
        return dict(result,reason='Different or unknown log source')
    if not packet_supported(before) or not packet_supported(after) or before.get('mode')!=after.get('mode') or before.get('game')!=after.get('game'):
        return dict(result,reason='Different game or mode')
    if before.get('mode')==DUOS and not shared_candidate(candidate):
        return dict(result,reason='Unsupported Duos action')
    if before.get('local_controller') is None or before.get('local_controller')!=after.get('local_controller'):
        return dict(result,reason='Unknown or changed local perspective')
    if after.get('byte_offset',-1)<=before.get('byte_offset',-1) or candidate not in before.get('candidates',[]):
        return dict(result,reason='No ordered, original candidate')
    actor=candidate.get('actor_entity');target=candidate.get('target_entity',0)
    events=[e for e in after.get('events_before',[]) if e['type']=='PLAY' and type(actor) is int and
        e['actor']==actor and e['target']==target and before['byte_offset']<e['byte_offset']<after['byte_offset']]
    if not events:return dict(result,reason='No matching PLAY event for proposed actor and target')
    entities={e['entity_id']:e for e in after.get('local_entities',[])}
    kind=candidate['kind'];compatible=False
    if kind=='buy':compatible=target in entities and entities[target]['zone'] in ('HAND','PLAY','GRAVEYARD')
    elif kind=='sell':compatible=after.get('board_complete') is True and not any(e['entity_id']==target and e['zone']=='PLAY' for e in entities.values())
    elif kind=='play':
        expected=('PLAY',) if candidate.get('card_type')=='MINION' else ('GRAVEYARD','SETASIDE')
        compatible=actor in entities and entities[actor]['zone'] in expected
    if not compatible:return dict(result,reason='Matching event without sufficient corroborating entity transition')
    return dict(result,status='compatible_observed_effect',reason='Matching PLAY event and explicit entity transition',events=events)
