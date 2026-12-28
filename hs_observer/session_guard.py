"""Diagnostic lifecycle only: this module contains no input transport."""
import copy
import hashlib
import json
import math
import re
from pathlib import Path
from .knowledge import known
from .client_actions import verify_effect,value


def semantic_digest(state):
    def clean(node):
        if isinstance(node,dict):
            if 'value' in node and 'status' in node:return [node['status'],node.get('value') if known(node) else None]
            return {k:clean(v) for k,v in node.items() if k not in ('bbox','evidence','card_rules_report','last_confirmed','last_seen_cards')}
        if isinstance(node,list):return [clean(x) for x in node]
        return node
    content={key:clean(state.get(key,{})) for key in ('phase','fields','zones','hero_selection','controls','client_ui','rules')}
    return hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=True).encode()).hexdigest()


def replay_images(directory):
    directory=Path(directory).resolve()
    if not directory.is_dir():raise ValueError('Brak katalogu zapisanej sesji')
    paths=sorted(p for p in directory.iterdir() if p.is_file() and re.fullmatch(r'frame_\d{5}\.png',p.name))
    if not paths:raise ValueError('Sesja nie zawiera oryginalnych frame_NNNNN.png')
    return paths


class ObservationGuard:
    def __init__(self,timeout=15):
        self.timeout=timeout;self.last_digest=None;self.last_semantic=None;self.clock=None;self.pending=None

    def update(self,state,selection,digest,clock):
        report=dict(status='observing',new_advisory=False,input_sent=False,executed=False,pending_action=None)
        if not math.isfinite(clock) or (self.clock is not None and clock<self.clock):
            return dict(report,status='uncertainty_hold',reason='Nieprawidlowy lub cofajacy sie zegar')
        self.clock=clock;phase=value(state.get('phase',{}))
        if phase=='game_over':
            self.pending=None
            return dict(report,status='complete',reason='Zaobserwowana potwierdzona faza konca meczu')
        if digest==self.last_digest:
            stale=self.pending and clock-self.pending['clock']>self.timeout
            return dict(report,status='stale_frame_hold' if stale else 'duplicate_frame',reason='Identyczny obraz: brak nowej decyzji ani potwierdzenia skutku',
                        pending_action=self.pending['action'] if self.pending else None)
        self.last_digest=digest;semantic=semantic_digest(state)
        if phase=='combat':
            self.pending=None;self.last_semantic=semantic
            return dict(report,status='observe_combat',reason='Bez wejscia podczas walki; nie przypisujemy skutku propozycji')
        if self.pending:
            effect=verify_effect(self.pending['before'],state,self.pending['action'])
            report['effect_verification']=effect;report['pending_action']=self.pending['action']
            if effect['status']=='confirmed':
                report['compatible_observed_effect']=True
                report['attribution']='unknown_no_input_sent'
                self.pending=None
            elif 30<=self.pending['action']<46 and phase=='shopping':
                report['abandoned_proposal']=True
                report['reason']='Przejscie do zakupow bez dowodu wykonania poprzedniej propozycji'
                self.pending=None
            elif clock-self.pending['clock']>self.timeout:
                return dict(report,status='uncertainty_hold',reason='Brak dowodu skutku; nie ponawiaj tej samej akcji')
            else:
                return dict(report,status='awaiting_observed_change',reason='Propozycja nie zostala wykonana przez diagnostyke')
        if semantic==self.last_semantic:
            return dict(report,status='unchanged_state',reason='Zmiana pikseli bez zmiany znanego stanu nie ponawia decyzji')
        self.last_semantic=semantic
        chosen=selection.get('selected')
        if chosen is None or chosen.get('status') not in ('diagnostic_legal_action','diagnostic_legal_ui_proposal'):
            return dict(report,status='uncertainty_hold',reason=selection.get('reason','Brak potwierdzonego ruchu'))
        report.update(status='new_advisory',new_advisory=True,action=chosen['action'],reason='Nowa propozycja diagnostyczna; bez wykonania')
        if chosen['action']!=0:
            self.pending=dict(action=chosen['action'],before=copy.deepcopy(state),clock=clock)
        return report
