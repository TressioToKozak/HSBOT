"""Read-only parser of explicit BG option packets; never screen-bound or executable.

No names/account IDs/raw lines are retained. Unknown modes, incomplete packets,
numeric errors, and unsupported children cannot establish an action candidate.
"""
import re
import copy
from collections import defaultdict
from .log_scope import mode_supported,SHARED_SCOPE,DUOS,shared_candidate

PREFIX='GameState.DebugPrintOptions() - '
HELPERS={'TB_BaconShop_DragBuy':'buy','TB_BaconShop_DragSell':'sell',
         'TB_BaconShop_DragBuy_Spell':'buy',
         'TB_BaconShop_8p_Reroll_Button':'refresh','TB_BaconShopLockAll_Button':'freeze'}


def entity(text):
    match=re.search(r'\bid=(\d+)\s+zone=(\w+)\s+zonePos=(\d+)\s+cardId=(\S*)\s+player=(\d+)',text)
    if not match:return None
    card=match[4] if re.fullmatch(r'[A-Za-z0-9_]+',match[4]) else None
    return dict(entity_id=int(match[1]),zone=match[2],position=int(match[3]),card_id=card,controller=int(match[5]))


class PowerOptionsParser:
    def __init__(self,source_id='explicit_parser_fixture',shared_duos=False):
        self.shared_duos=shared_duos
        self.mode=None;self.game=0;self.packet=None;self.snapshots=[]
        self.filtered_packets=0;self.incomplete_packets=0
        self.source_id=source_id;self.entities={};self.players={};self.current_entity=None
        self.integrity=True;self.game_entity_seen=False;self.pending_events=[]
        self.last_complete=None;self.shop_controller=None

    @staticmethod
    def line_time(line):
        match=re.search(r'\b\d{2}:\d{2}:\d{2}\.\d+',line)
        return match[0] if match else None

    def invalidate(self,line,offset):
        if self.last_complete is not None and not self.last_complete.get('validity_closed'):
            self.last_complete.update(validity_closed=True,valid_until_log_time=self.line_time(line),valid_until_offset=offset)

    @staticmethod
    def entity_id(text):
        e=entity(text)
        if e:return e['entity_id']
        text=text.strip()
        return int(text) if text.isdigit() else None

    def power_state(self,body,offset):
        header=re.match(r'(GameEntity|Player) EntityID=(\d+)',body)
        if header:
            i=int(header[2]);self.current_entity=i
            self.entities.setdefault(i,dict(entity_id=i,card_id=None,tags={}))
            if header[1]=='GameEntity':self.game_entity_seen=True
            player=re.search(r'PlayerID=(\d+)',body)
            if player:self.players[int(player[1])]=i
            return
        if body.startswith(('FULL_ENTITY','SHOW_ENTITY','CHANGE_ENTITY')):
            creating=re.search(r'Creating ID=(\d+)',body);numeric=re.search(r'\bEntity=(\d+)',body)
            i=int(creating[1]) if creating else int(numeric[1]) if numeric else self.entity_id(body)
            if i is None:self.integrity=False;self.current_entity=None;return
            row=self.entities.setdefault(i,dict(entity_id=i,card_id=None,tags={}))
            card=re.search(r'\bCardID=([A-Za-z0-9_]*)\s*$',body)
            if card:
                new=card[1] or None
                if row['card_id']!=new:row['tags']={k:v for k,v in row['tags'].items() if k in ('ZONE','ZONE_POSITION','CONTROLLER')}
                row['card_id']=new
            e=entity(body)
            if e:row['tags'].update(ZONE=e['zone'],ZONE_POSITION=str(e['position']),CONTROLLER=str(e['controller']))
            self.current_entity=i;return
        tag=re.match(r'tag=(\w+) value=(\S+)',body)
        change=re.match(r'(?:TAG_CHANGE|HIDE_ENTITY -) Entity=(.*?) tag=(\w+) value=(\S+)',body)
        if change:
            i=self.entity_id(change[1]);name,value=change[2],change[3];self.current_entity=None
        elif tag:i=self.current_entity;name,value=tag[1],tag[2]
        else:
            self.current_entity=None
            block=re.match(r'BLOCK_START BlockType=(\w+) Entity=(.*?) EffectCardId=.*? Target=(.*?) SubOption=',body)
            if block and block[1]=='PLAY' and mode_supported(self.mode,self.shared_duos):
                self.pending_events.append(dict(type='PLAY',actor=self.entity_id(block[2]),target=self.entity_id(block[3]),byte_offset=offset))
            return
        if name not in ('CARDTYPE','ZONE','ZONE_POSITION','CONTROLLER','COST'):return
        if i is None:self.integrity=False;return
        self.entities.setdefault(i,dict(entity_id=i,card_id=None,tags={}))['tags'][name]=value

    def local_state(self,local):
        result=[];complete=bool(local is not None and local in self.players and self.game_entity_seen and self.integrity)
        for row in self.entities.values():
            t=row['tags'];controller=t.get('CONTROLLER');zone=t.get('ZONE');position=t.get('ZONE_POSITION')
            if zone=='PLAY' and position and position.isdigit() and int(position)>0 and controller is None:complete=False
            if local is None or controller!=str(local):continue
            if zone=='PLAY' and position and position.isdigit() and int(position)>0 and 'CARDTYPE' not in t:complete=False
            if zone not in ('PLAY','HAND','GRAVEYARD','SETASIDE'):continue
            if zone=='SETASIDE' and not any(e['actor']==row['entity_id'] for e in self.pending_events):continue
            cost=t.get('COST')
            result.append(dict(entity_id=row['entity_id'],card_id=row['card_id'],controller=local,zone=zone,
                position=int(position) if position and position.isdigit() else None,card_type=t.get('CARDTYPE'),
                cost=int(cost) if cost and cost.isdigit() else None))
        board=[r for r in result if r['zone']=='PLAY' and r['card_type']=='MINION']
        positions=sorted(r['position'] for r in board if type(r['position']) is int)
        complete=complete and len(board)<=7 and positions==list(range(1,len(board)+1))
        return result,bool(complete),len(board) if complete else None

    def shop_state(self):
        local=self.shop_controller
        entities,_,_=self.local_state(local)
        cards=[e for e in entities if e['zone']=='PLAY' and type(e['position']) is int and e['position']>0
               and e['card_type'] in ('MINION','SPELL','BATTLEGROUND_SPELL')]
        complete=bool(local is not None and local in self.players and self.game_entity_seen and self.integrity)
        if any(e['zone']=='PLAY' and type(e['position']) is int and e['position']>0 and not e['card_type'] for e in entities):complete=False
        complete=complete and len(cards)<=8 and sorted(e['position'] for e in cards)==list(range(1,len(cards)+1))
        return cards,bool(complete),len(cards) if complete else None

    def canonical(self,e):
        if not e:return None
        row=self.entities.get(e['entity_id'])
        if row is None:return copy.deepcopy(e)
        result=copy.deepcopy(e);tags=row['tags']
        for key,tag in [('zone','ZONE'),('position','ZONE_POSITION'),('controller','CONTROLLER')]:
            if tag in tags:
                value=tags[tag]
                result[key]=int(value) if key in ('position','controller') and value.isdigit() else value
        result['card_id']=row['card_id']
        return result

    def finish(self,complete=True):
        packet=self.packet;self.packet=None
        if packet is None:return
        if not mode_supported(packet['mode'],self.shared_duos):self.filtered_packets+=1;return
        packet['action_scope']=SHARED_SCOPE if packet['mode']==DUOS else 'existing_solo_contract'
        packet['full_duos_supported']=False
        if not complete or packet['game']<=0 or not packet['options'] or packet['unsupported_children']:
            self.incomplete_packets+=1;return
        packet['metadata_lag_entities']=[]
        for option in packet['options']:
            for item in [option]+option['targets']:
                old=item['entity'];item['ui_entity']=copy.deepcopy(old);item['entity']=self.canonical(old)
                if old and item['entity']!=old:packet['metadata_lag_entities'].append(old['entity_id'])
        owners={o['entity']['controller'] for o in packet['options'] if o['entity'] and o['entity']['card_id'] in HELPERS}
        local=next(iter(owners)) if len(owners)==1 else None
        packet['local_controller']=local;packet['candidates']=[]
        shop_owners={t['entity']['controller'] for o in packet['options'] if o['entity'] and
            o['entity']['controller']==local and HELPERS.get(o['entity']['card_id'])=='buy' for t in o['targets']
            if t['entity'] and t['error']=='NONE' and t['entity']['zone']=='PLAY' and t['entity']['position']>0 and t['entity']['controller']!=local}
        if len(shop_owners)==1:self.shop_controller=next(iter(shop_owners))
        elif len(shop_owners)>1:self.shop_controller=None
        packet['shop_entities'],packet['shop_complete'],packet['shop_count']=self.shop_state()
        packet['local_entities'],packet['board_complete'],packet['board_count']=self.local_state(local)
        hand=[e for e in packet['local_entities'] if e['zone']=='HAND']
        packet['hand_complete']=bool(local is not None and local in self.players and self.game_entity_seen and self.integrity and
            len(hand)<=10 and sorted(e['position'] for e in hand if type(e['position']) is int)==list(range(1,len(hand)+1)))
        if any(e['tags'].get('ZONE')=='HAND' and 'CONTROLLER' not in e['tags'] for e in self.entities.values()):packet['hand_complete']=False
        packet['hand_count']=len(hand) if packet['hand_complete'] else None
        packet['events_before']=copy.deepcopy(self.pending_events);self.pending_events=[]
        for option in packet['options']:
            main=option['entity']
            if not main or local is None or main['controller']!=local or option['error']!='NONE' or option['type']!='POWER':continue
            kind=HELPERS.get(main['card_id'])
            if kind in ('buy','sell'):
                for target in option['targets']:
                    t=target['entity'];capacity=8 if kind=='buy' else 7
                    if not t or target['error']!='NONE' or t['zone']!='PLAY' or not 1<=t['position']<=capacity:continue
                    if (kind=='buy' and (t['controller']==local or t['controller']!=self.shop_controller)) or (kind=='sell' and t['controller']!=local):continue
                    packet['candidates'].append(dict(kind=kind,action=(8 if kind=='buy' else 16)+t['position']-1,
                        target_entity=t['entity_id'],card_id=t['card_id'],slot=t['position']-1,
                        actor_entity=main['entity_id'],
                        parent_option=option['index'],status='client_option_candidate_not_screen_bound',executable=False))
            elif kind in ('refresh','freeze') and not option['targets']:
                packet['candidates'].append(dict(kind=kind,action=1 if kind=='refresh' else 2,
                    actor_entity=main['entity_id'],
                    parent_option=option['index'],status='client_option_candidate_not_screen_bound',executable=False))
            elif main['zone']=='HAND' and 1<=main['position']<=10 and not option['targets']:
                tags=self.entities.get(main['entity_id'],{}).get('tags',{});card_type=tags.get('CARDTYPE')
                legal_type=card_type in ('SPELL','BATTLEGROUND_SPELL') or (card_type=='MINION' and packet['board_complete'] and packet['board_count']<7)
                if legal_type:
                    packet['candidates'].append(dict(kind='play',action=46+(main['position']-1)*8,
                        actor_entity=main['entity_id'],card_id=main['card_id'],slot=main['position']-1,
                        position=0,position_scope='leftmost_or_untargeted_spell_only',card_type=card_type,
                        parent_option=option['index'],status='client_option_candidate_not_screen_bound',executable=False))
        bindings=defaultdict(set)
        for c in packet['candidates']:bindings[c['action']].add((c.get('target_entity',c.get('actor_entity')),c.get('card_id')))
        packet['ambiguous_actions']=[a for a,targets in bindings.items() if len(targets)>1]
        unique={}
        for c in packet['candidates']:
            if c['action'] not in packet['ambiguous_actions']:unique.setdefault((c['action'],c.get('target_entity',c.get('actor_entity'))),c)
        packet['candidates']=list(unique.values())
        if packet['mode']==DUOS:packet['candidates']=[c for c in packet['candidates'] if shared_candidate(c)]
        # A HAND identity is retained only for the proven owner of client controls.
        for option in packet['options']:
            for item in [option]+option['targets']:
                current=item['entity']
                private=bool(current and current['zone']=='HAND' and current['controller']!=local)
                for key in ('entity','ui_entity'):
                    e=item.get(key)
                    if e and (private or e['zone'] not in ('PLAY','HAND') or (e['zone']=='HAND' and e['controller']!=local)):
                        e['card_id']=None
        packet.update(complete=True,screen_binding='unknown',official_client_input_sent=False)
        self.snapshots.append(packet)
        self.last_complete=packet

    def feed(self,line,offset=0):
        if PREFIX not in line:
            self.finish()
            if line.partition('GameState.DebugPrintPower() - ')[2].strip()=='CREATE_GAME':
                self.invalidate(line,offset)
                self.game+=1;self.mode=None
                self.entities={};self.players={};self.current_entity=None;self.integrity=True;self.game_entity_seen=False;self.pending_events=[]
                self.last_complete=None;self.shop_controller=None
            match=re.search(r'GameState\.DebugPrintGame\(\) - GameType=(GT_[A-Z0-9_]+)(?:\s|$)',line)
            if match:self.mode=match[1]
            power=line.partition('GameState.DebugPrintPower() - ')[2].strip()
            if power and power!='CREATE_GAME':
                if power.startswith(('BLOCK_START','TAG_CHANGE','FULL_ENTITY','SHOW_ENTITY','CHANGE_ENTITY','HIDE_ENTITY')):self.invalidate(line,offset)
                self.power_state(power,offset)
            return
        body=line.split(PREFIX,1)[1].strip()
        header=re.fullmatch(r'id=(\d+)',body)
        if header:
            self.finish()
            self.invalidate(line,offset)
            time=re.search(r'\b\d{2}:\d{2}:\d{2}\.\d+',line)
            self.packet=dict(game=self.game,mode=self.mode,packet_id=int(header[1]),
                source_id=self.source_id,log_time=time[0] if time else None,byte_offset=offset,options=[],unsupported_children=False)
            return
        if self.packet is None:return
        option=re.match(r'option (\d+) type=(\w+) mainEntity=(.*?) error=(\S+) errorParam=',body)
        target=re.match(r'target (\d+) entity=(.*?) error=(\S+) errorParam=',body)
        if option:
            self.packet['options'].append(dict(index=int(option[1]),type=option[2],entity=entity(option[3]),error=option[4],targets=[]))
        elif target and self.packet['options']:
            self.packet['options'][-1]['targets'].append(dict(index=int(target[1]),entity=entity(target[2]),error=target[3]))
        else:self.packet['unsupported_children']=True

    def close(self):self.finish(complete=False)
