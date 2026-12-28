"""Epistemic game memory. Stale observations never become current proof."""
import copy
from collections import Counter
from datetime import datetime

from .knowledge import fact,known


def facts(node,path=''):
    if isinstance(node,dict):
        if 'status' in node and 'value' in node:
            yield path,node
        else:
            for key,value in node.items(): yield from facts(value,path+'.'+key if path else key)
    elif isinstance(node,list):
        for i,value in enumerate(node): yield from facts(value,f'{path}[{i}]')


class GameStateTracker:
    def __init__(self,session_id='session'):
        self.session_id=session_id
        self.state=None;self.last_time=None;self.frame_ids=set()
        self.events=[];self.conflicts=[];self.entities={};self.opponents={}
        self.frames=0;self.recovered=[];self.ever_recovered=set();self.last_observation=None
        self.event_cursor=0
        self.last_observed_combat_result=None

    def _event(self,kind,status,**data):
        self.events.append(dict(kind=kind,status=status,timestamp=self.timestamp,
                                source=self.frame_id,session_id=self.session_id,**data))

    def _stamp(self,state):
        for _,reading in facts(state):
            reading.update(observed_at=self.timestamp,source_frame=self.frame_id,
                           confidence=reading['status'],session_id=self.session_id)
        return state

    def _merge_fact(self,old,new,path,stable=False):
        old=old or fact();new=copy.deepcopy(new or fact())
        if old.get('value') is not None and new.get('value') is not None and old['value']!=new['value'] and not (known(old) and known(new)):
            self._event('uncertain_disagreement','uncertain',path=path,before=old['value'],after=new['value'])
        if known(new):
            if known(old) and old['value']!=new['value']:
                if stable:
                    conflict=dict(path=path,before=copy.deepcopy(old),after=copy.deepcopy(new),timestamp=self.timestamp)
                    self.conflicts.append(conflict)
                    self._event('contradiction','confirmed',path=path,before=old['value'],after=new['value'])
                    new.update(status='uncertain',confidence='uncertain',reason='Sprzeczne potwierdzone obserwacje; wymagane wyjasnienie',conflict=conflict)
                else:
                    self._event('fact_changed','confirmed',path=path,before=old['value'],after=new['value'])
            return new
        if known(old):
            if stable:
                retained=copy.deepcopy(old)
                retained.update(retained_from_memory=True,referenced_at=self.timestamp)
                self.recovered.append(path)
                return retained
            new['last_confirmed']=copy.deepcopy(old)
            if new.get('value') is None:
                new.update(value=old['value'],status='uncertain',confidence='uncertain',
                           reason='Ostatnia wartosc z pamieci; aktualna niewidoczna',retained_from_memory=True,
                           value_observed_at=old.get('observed_at'),value_source_frame=old.get('source_frame'))
        elif old.get('last_confirmed'):
            new['last_confirmed']=copy.deepcopy(old['last_confirmed'])
        return new

    def _merge_tree(self,old,new,path,stable=False):
        if isinstance(new,dict) and 'status' in new and 'value' in new:
            if path.startswith('hero.') and path.split('.')[-1] not in ('identity','name','family'):
                stable=False
            return self._merge_fact(old,new,path,stable)
        if isinstance(new,dict):
            old=old if isinstance(old,dict) else {}
            def absent(node):
                if isinstance(node,dict) and 'status' in node: return self._stamp(fact())
                if isinstance(node,dict): return {k:absent(v) for k,v in node.items()}
                if isinstance(node,list): return [absent(v) for v in node]
                return None
            return {k:self._merge_tree(old.get(k),new[k] if k in new else absent(old[k]),path+'.'+k,stable) for k in old.keys()|new.keys()}
        if isinstance(new,list):
            old=old if isinstance(old,list) else []
            return [self._merge_tree(old[i] if i<len(old) else None,v,f'{path}[{i}]',stable) for i,v in enumerate(new)]
        return copy.deepcopy(new)

    @staticmethod
    def _track_id(card):
        reading=card.get('track_id',{})
        return str(reading['value']) if known(reading) else None

    def _zone(self,old,new,area):
        result=copy.deepcopy(new)
        # Zone coverage/count are current observations, never inherited as confirmed.
        for key in ('count','complete'):
            result[key]=self._merge_fact(old.get(key),new.get(key),f'zones.{area}.{key}')
        old_cards=old.get('cards',[])
        if old_cards and not new.get('cards'):
            result['last_seen_cards']=copy.deepcopy(old_cards)
        elif old.get('last_seen_cards') and not new.get('cards'):
            result['last_seen_cards']=copy.deepcopy(old['last_seen_cards'])
        cards=[]
        for i,card in enumerate(new.get('cards',[])):
            track_id=self._track_id(card)
            previous=self.entities.get(track_id) if track_id else None
            continuous=known(card.get('identity_continuity',{})) and card['identity_continuity']['value'] is True
            current=copy.deepcopy(card)
            if previous:
                before=previous['card']
                identity_changed=known(before.get('identity',{})) and known(card.get('identity',{})) and before['identity']['value']!=card['identity']['value']
                if identity_changed:
                    self._event('entity_identity_changed','confirmed',track_id=track_id,
                                before=before['identity']['value'],after=card['identity']['value'])
                for name in set(before)|set(card):
                    if name in ('bbox','visual_order','slot','track_id','identity_continuity'): continue
                    stable=continuous and not identity_changed and name in ('identity','golden','kind','name','family')
                    current[name]=self._merge_tree(before.get(name),card.get(name,fact()),f'entity.{track_id}.{name}',stable)
            if track_id:
                self.entities[track_id]=dict(card=copy.deepcopy(current),area=area,last_seen_at=self.timestamp,source=self.frame_id)
            cards.append(current)
        result['cards']=cards
        return result

    @staticmethod
    def _inventory(zone):
        if not known(zone.get('complete',{})) or zone['complete']['value'] is not True: return None
        if not known(zone.get('count',{})) or zone['count']['value']!=len(zone.get('cards',[])): return None
        result=Counter()
        for card in zone.get('cards',[]):
            if not known(card.get('identity',{})) or not known(card.get('golden',{})): return None
            result[(card['identity']['value'],card['golden']['value'])]+=1
        return result

    def _transitions(self,old,new):
        old_turn=old.get('fields',{}).get('turn',{});new_turn=new.get('fields',{}).get('turn',{})
        if known(old_turn) and known(new_turn) and old_turn['value']!=new_turn['value']:
            delta=new_turn['value']-old_turn['value']
            self._event('turn_changed','confirmed',before=old_turn['value'],after=new_turn['value'])
            if delta!=1:
                self._event('observation_gap','uncertain',reason='Pominiete tury lub sprzeczny licznik',turn_delta=delta)
                self.conflicts.append(dict(path='fields.turn',timestamp=self.timestamp,reason='turn_gap_or_regression'))
        old_phase=old.get('phase',{});new_phase=new.get('phase',{})
        if known(old_phase) and known(new_phase) and old_phase['value']!=new_phase['value']:
            self._event('phase_changed','confirmed',before=old_phase['value'],after=new_phase['value'])
        before_tier=old.get('fields',{}).get('tavern',{});after_tier=new.get('fields',{}).get('tavern',{})
        if known(before_tier) and known(after_tier) and after_tier['value']<before_tier['value']:
            self.conflicts.append(dict(path='fields.tavern',timestamp=self.timestamp,reason='unexplained_tier_regression'))
            self._event('contradiction','confirmed',path='fields.tavern',before=before_tier['value'],after=after_tier['value'])
        if known(old_phase) and known(new_phase) and old_phase['value']=='combat' and new_phase['value']=='shopping' and not (known(old_turn) and known(new_turn)):
            self._event('possible_new_turn','uncertain',reason='Zmiana fazy bez potwierdzonego numeru tury')
        inventory={}
        for area in ('shop','board','hand'):
            a=self._inventory(old.get('zones',{}).get(area,{}));b=self._inventory(new.get('zones',{}).get(area,{}))
            if a is not None and b is not None:
                inventory[area]=(a-b,b-a)
                if a!=b: self._event('zone_changed','confirmed',area=area,removed=list((a-b).elements()),added=list((b-a).elements()))
        for kind,origin,target in [('possible_purchase','shop','hand'),('possible_play','hand','board')]:
            if origin in inventory and target in inventory:
                matching=inventory[origin][0]&inventory[target][1]
                for card,count in matching.items():
                    self._event(kind,'uncertain',card_id=card[0],golden=card[1],count=count,
                                reason='Zgodne roznice stref; bez dowodu przyczyny i bez zalozenia pojedynczej akcji')
        if 'board' in inventory:
            gold0=old.get('fields',{}).get('gold',{});gold1=new.get('fields',{}).get('gold',{})
            def gold(v): return v[0] if isinstance(v,list) else v
            if known(gold0) and known(gold1) and gold(gold1['value'])>gold(gold0['value']):
                for card,count in inventory['board'][0].items():
                    self._event('possible_sale','uncertain',card_id=card[0],count=count,reason='Ubyla jednostka i wzroslo zloto; efekt zdolnosci nadal mozliwy')

    def _combat(self,observation):
        phase=observation.get('phase',{})
        if not known(phase) or phase['value']!='combat': return
        opponent=observation.get('opponent',{})
        index=opponent.get('relative_index',{})
        start=observation.get('combat_stage',{})
        valid=known(index) and type(index['value'])==int and 0<=index['value']<7
        if valid and known(start) and start['value']=='start' and opponent.get('board'):
            self.opponents[index['value']]=dict(relative_index=copy.deepcopy(index),
                hero=copy.deepcopy(opponent.get('hero',{})),last_seen_board=copy.deepcopy(opponent['board']),
                memory_verified=self._stamp(fact(True,'confirmed',source='observed_combat_start')),
                historical=True,observed_at=self.timestamp,source_frame=self.frame_id)
            self._event('opponent_board_recorded','confirmed',relative_index=index['value'])
        else:
            previous=self.state.get('phase',{}) if self.state else {}
            before_turn=self.state.get('fields',{}).get('turn',{}) if self.state else {}
            after_turn=observation.get('fields',{}).get('turn',{})
            changed_turn=known(before_turn) and known(after_turn) and before_turn['value']!=after_turn['value']
            if not known(previous) or previous['value']!='combat' or changed_turn:
                targets=[index['value']] if valid else list(self.opponents)
                for target in targets:
                    if target in self.opponents:
                        self.opponents[target]['memory_verified']=self._stamp(fact(reason='Niepelna obserwacja kolejnej walki'))
                self._event('combat_start_missing','uncertain',reason='Brak startu walki lub pewnego powiazania z miejscem przeciwnika')

    def update(self,observation,timestamp,frame_id):
        parsed=datetime.fromisoformat(timestamp)
        if parsed.tzinfo is None: raise ValueError('Timestamp must include timezone')
        if self.last_time is not None and parsed<=self.last_time: raise ValueError('Frames must have strictly increasing timestamps')
        if frame_id in self.frame_ids: raise ValueError('Duplicate frame ID')
        if self.state and known(observation.get('phase',{})) and observation['phase']['value']=='hero_selection' and known(self.state.get('phase',{})) and self.state['phase']['value']!='hero_selection':
            raise ValueError('Nowy mecz wymaga nowej sesji trackera')
        self.timestamp=timestamp;self.frame_id=frame_id;self.recovered=[]
        self.event_cursor=len(self.events)
        current=self._stamp(copy.deepcopy(observation));old=self.state
        track_ids=[self._track_id(card) for zone in current.get('zones',{}).values() for card in zone.get('cards',[]) if self._track_id(card)]
        if len(track_ids)!=len(set(track_ids)): raise ValueError('Duplicate confirmed entity tracking ID in one frame')
        if old:
            merged=copy.deepcopy(current)
            for name in ('client_version','hero'):
                merged[name]=self._merge_tree(old.get(name),current.get(name,{}),name,stable=True)
            merged['fields']={key:self._merge_fact(old.get('fields',{}).get(key),value,'fields.'+key) for key,value in current.get('fields',{}).items()}
            for key,value in old.get('fields',{}).items():
                if key not in merged['fields']: merged['fields'][key]=self._merge_fact(value,self._stamp(fact()),'fields.'+key)
            merged['zones']={area:self._zone(old.get('zones',{}).get(area,{}),zone,area) for area,zone in current.get('zones',{}).items()}
        else:
            merged=copy.deepcopy(current)
            for area,zone in current.get('zones',{}).items(): merged['zones'][area]=self._zone({},zone,area)
        if old: self._transitions(old,merged)
        self._combat(current)
        for event in current.get('observed_events',[]):
            if known(event): self._event('observed_event','confirmed',event=event['value'],evidence=event.get('evidence',[]))
        result=current.get('combat_result',{})
        if known(result):
            self.last_observed_combat_result=copy.deepcopy(result)
            self.last_observed_combat_result['scope']='last_observed_not_assumed_latest_game_result'
            self._event('combat_result','confirmed',result=result['value'],evidence=result.get('evidence',[]))
        merged['opponents']=copy.deepcopy(list(self.opponents.values()))
        self.ever_recovered.update(self.recovered)
        self.state=merged;self.last_observation=current;self.last_time=parsed;self.frame_ids.add(frame_id);self.frames+=1
        return copy.deepcopy(merged)

    def summary(self):
        return dict(session_id=self.session_id,frames=self.frames,recovered_confirmed_facts=len(self.recovered),
                    recovered_paths=list(self.recovered),tracked_entities=len(self.entities),
                    unique_recovered_facts_total=len(self.ever_recovered),
                    remembered_opponents=len(self.opponents),conflicts=copy.deepcopy(self.conflicts),
                    recent_changes=copy.deepcopy(self.events[-20:]),event_count=len(self.events),
                    frame_events=copy.deepcopy(self.events[self.event_cursor:]),
                    last_observed_combat_result=copy.deepcopy(self.last_observed_combat_result),
                    history_complete=False,reason='Pamietamy tylko zaobserwowane fakty; nie odtwarzamy niewidocznej historii')
