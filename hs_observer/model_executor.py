"""Existing BC+GRU -> ranked client contracts -> existing transaction executor.

Only the explicit mock UI below has a transport. No Windows/client input API.
"""
import copy
import hashlib
import json
from pathlib import Path
import uuid

from .action_execution import autonomous_loop
from .client_actions import current_contract
from .knowledge import fact
from partial_agent.observation import encode,HISTORY
from partial_agent.proposals import rank_actions


def confirmed(value):
    return fact(value,'confirmed',source='offline_contract_fixture')


def fixture_card(identity,slot,cost,area):
    return dict(identity=confirmed(identity),family=confirmed(identity),slot=confirmed(slot),
        present=confirmed(True),kind=confirmed('minion'),cost=confirmed(cost),
        locked=confirmed(0),unplayable=confirmed(False),
        interaction={k:confirmed(v) for k,v in dict(buy_enabled=area=='shop',
            play_enabled=area=='hand',sell_enabled=False,requires_target=False).items()})


class MockBattlegroundsUI:
    """Manufactured two-turn UI scenario, not screenshots or a game emulator."""
    def __init__(self,turns=2,warmup_frames=2,ignore_inputs=False):
        if type(turns) is not int or not 1<=turns<=10:raise ValueError('Mock turns must be 1..10')
        self.turns=turns;self.warmup_frames=warmup_frames;self.ignore_inputs=ignore_inputs
        self.turn=0;self.index=0;self.after_combat=False;self.commands=[]
        self.state=dict(source='explicit_mock_ui_not_pixels',phase=confirmed('hero_selection'),
            fields={},zones={},hero={},rules={},controls={},client_ui=dict(unobstructed=confirmed(True)),
            client_evidence_frame='initial',hero_selection=dict(complete=confirmed(True),options=[
                dict(physical_slot=i,bbox=[322+344*i,300,280,370],available=confirmed(True),
                     name=fact(),identity=fact()) for i in range(4)]))

    def shopping(self):
        self.turn+=1
        self.state['phase']=confirmed('shopping')
        self.state['fields'].update(gold=confirmed(3 if self.turn==1 else 4),turn=confirmed(self.turn))
        self.state.pop('hero_selection',None)
        self.state['zones']['shop']=dict(complete=confirmed(True),count=confirmed(1),cards=[
            fixture_card('BG25_001' if self.turn%2 else 'BGS_034',0,3,'shop')])
        self.state['zones'].setdefault('hand',dict(complete=confirmed(True),count=confirmed(0),cards=[]))
        self.state['zones'].setdefault('board',dict(complete=confirmed(True),count=confirmed(0),cards=[]))

    def observe(self):
        if self.after_combat:
            self.after_combat=False
            if self.turn>=self.turns:self.state['phase']=confirmed('game_over')
            else:self.shopping()
        state=copy.deepcopy(self.state)
        if self.index<self.warmup_frames:state['phase']=fact(reason='Explicit mock observer warmup')
        if state['phase'].get('value')=='combat':self.after_combat=True
        frame=f'mock_{self.index:04d}';state['client_evidence_frame']=frame
        digest=hashlib.sha256(json.dumps(state,sort_keys=True).encode()).hexdigest()
        result=dict(state=state,frame_id=frame,pixel_sha256=digest,clock=float(self.index),
            source='explicit_mock_ui_not_pixels',image_scope='synthetic_state_digest_not_real_pixels')
        self.index+=1
        return result

    def issue(self,plan):
        action=plan.get('mock_action')
        if type(action) is not int:raise ValueError('Mock transport requires an explicit action')
        self.commands.append(copy.deepcopy(plan))
        if self.ignore_inputs:return
        phase=self.state['phase']['value']
        if phase=='hero_selection' and 30<=action<34:
            slot=action-30;self.shopping()
            self.state['hero_choice_verification']=dict(status='confirmed',physical_slot=slot,source='explicit_mock_transition')
        elif phase=='shopping' and action==8:
            card=self.state['zones']['shop']['cards'].pop(0)
            self.state['fields']['gold']=confirmed(self.state['fields']['gold']['value']-3)
            self.state['zones']['hand']['cards'].append(fixture_card(card['identity']['value'],0,0,'hand'))
        elif phase=='shopping' and 46<=action<54:
            position=action-46;board=self.state['zones']['board']['cards']
            if not 0<=position<=len(board)<7:raise ValueError('Invalid mock insertion')
            card=self.state['zones']['hand']['cards'].pop(0)
            board.insert(position,fixture_card(card['identity']['value'],position,0,'board'))
            for i,c in enumerate(board):c['slot']=confirmed(i)
        elif phase=='shopping' and action==0:self.state['phase']=confirmed('combat')
        else:raise ValueError('Unsupported mock action')
        for zone in self.state['zones'].values():zone['count']=confirmed(len(zone['cards']))


class ModelExecutionBridge:
    def __init__(self,agent):
        self.agent=agent;self.history=[];self.rankings=[];self.model_calls=0

    def decide(self,observation):
        state=observation['state']
        if observation.get('source')!='explicit_mock_ui_not_pixels':
            return dict(status='blocked',reason='This runner has no official-client transport')
        self.history=(self.history+[encode(state)])[-HISTORY:]
        self.model_calls+=1
        try:ranking=rank_actions(self.agent.logits(self.history),state,self.agent.contract)
        except (ValueError,RuntimeError) as error:
            return dict(status='blocked',reason='Model/ranking error: '+str(error))
        self.rankings.append(ranking)
        selected=ranking.get('selected')
        if selected is None:return dict(status='blocked',reason=ranking['reason'])
        action=selected['action'];proof=current_contract(state,action)
        if not proof or proof['status']!='confirmed':
            return dict(status='blocked',reason='No confirmed current client contract')
        if action==0:plan=dict(kind='wait',mock_action=action)
        elif 30<=action<34:
            x,y,w,h=proof['target']['bbox'];plan=dict(kind='click',point=dict(x=x+w/2,y=y+h/2),mock_action=action)
        elif action==8:plan=dict(kind='drag',**{'from':dict(x=960,y=407),'to':dict(x=900,y=1000)},mock_action=action)
        elif 46<=action<54:
            n=state['zones']['board']['count']['value'];pos=action-46
            plan=dict(kind='drag',**{'from':dict(x=900,y=1000),'to':dict(x=960+(pos-n/2)*140,y=589)},mock_action=action)
        else:return dict(status='blocked',reason='No explicit mock mapping for selected action')
        if action!=0:
            observation['geometry']={str(action):dict(status='confirmed',frame_id=observation['frame_id'],
                pixel_sha256=observation['pixel_sha256'],plan=plan,scope='explicit_mock_geometry')}
        # Wait has no geometry in the existing executor; the sink adds its mock ID.
        return dict(status='ready',action=action,legality_source='confirmed_visible_constraints',
            scope='explicit_mock_only',rank=selected['rank'],reason=proof['reason'])


def run_mock_match(agent,turns=2,ignore_inputs=False,frame_limit=100):
    from mouse_controller import MouseController, execute_plan
    env=MockBattlegroundsUI(turns=turns,ignore_inputs=ignore_inputs)
    bridge=ModelExecutionBridge(agent);events=[]
    mouse=MouseController(dry_run=True)
    def transport(plan):
        command=execute_plan(mouse,plan,bounds=(1920,1080))
        events.append(dict(event='mouse_dry_run',payload=dict(plan=plan,command=command,input_sent=False),
                           target_environment='explicit_mock_ui',official_client_input_sent=False))
        if plan['kind']=='wait':plan=dict(plan,mock_action=0)
        env.issue(plan)
    outcome=autonomous_loop(env.observe,bridge.decide,transport,
        lambda event,payload:events.append(dict(event=event,payload=copy.deepcopy(payload),
            target_environment='explicit_mock_ui',official_client_input_sent=False)),
        frame_limit=frame_limit,blocked_grace_frames=3)
    return dict(source='explicit_mock_ui_not_real_match',checkpoint=getattr(agent,'path','test_agent'),
        outcome=outcome,events=events,rankings=bridge.rankings,
        summary=dict(observations=env.index,mock_commands=len(env.commands),
            actions=[p['mock_action'] for p in env.commands],
            verified_actions=sum(e['event']=='verification' and e['payload']['status']=='confirmed' for e in events),
            model_calls=bridge.model_calls,valid_model_rankings=len(bridge.rankings),official_client_input_sent=False,
            proves_screen_recognition=False,proves_real_match_readiness=False))


def save_mock_match(checkpoint,output_root):
    from partial_agent.inference import PartialRecommender
    checkpoint=Path(checkpoint);before=hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    result=run_mock_match(PartialRecommender(checkpoint))
    if hashlib.sha256(checkpoint.read_bytes()).hexdigest()!=before:raise RuntimeError('Checkpoint changed')
    result['checkpoint_sha256']=before
    output=Path(output_root)/('model_executor_mock_'+uuid.uuid4().hex[:10]);output.mkdir(parents=True,exist_ok=False)
    (output/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['summary'],ensure_ascii=False));print(output)
    return result
