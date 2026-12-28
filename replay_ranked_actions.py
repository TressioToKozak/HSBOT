"""Offline advisory replay. No capture, training, card downloads or input transport."""
import argparse
import copy
import json
import uuid
from pathlib import Path
from partial_agent.inference import PartialRecommender
from partial_agent.observation import encode,HISTORY,project_game
from partial_agent.proposals import diagnose
from hs_observer.knowledge import fact
from hs_observer.schema import CLIENT_VERSION

ROOT=Path(__file__).resolve().parent
CHECKPOINT=ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt'


def demo_sequence():
    """Explicit manufactured observations, not claimed to be screen measurements.

    Includes two shopping turns, combat, unknown hero options and a terminal frame.
    No missing knowledge is supplied to the image recognizer by this fixture.
    """
    def confirmed(v):return fact(v,'confirmed',source='offline_sequence_fixture')
    def state(phase,n=0,hand=False):
        result=dict(source='offline_sequence_fixture',phase=confirmed(phase),hero={},fields={},controls={},
            client_version=confirmed(CLIENT_VERSION),rules={},zones={})
        for area,count in [('shop',0),('board',n),('hand',int(hand))]:
            cards=[dict(slot=confirmed(i),present=confirmed(True),kind=confirmed('minion')) for i in range(count)]
            result['zones'][area]=dict(count=confirmed(count),complete=confirmed(True),cards=cards)
        if phase=='shopping':
            result['rules']={k:confirmed(v) for k,v in dict(needs_action=True,pending=False,action_cap_reached=False,skipping=False).items()}
            result['fields']['gold']=confirmed(3 if n else 4)
        if hand:
            result['zones']['hand']['cards'][0].update(kind=confirmed('spell'),identity=confirmed('BG36_520t'),unplayable=confirmed(True))
        return result
    sequence=[state('hero_selection'),state('shopping',1,True),state('shopping',0,True),
              state('combat'),state('shopping',1,True),state('shopping',0,True),state('combat'),state('game_over')]
    # Transient occlusion: no action and no fictitious phase. Replay must continue.
    hidden=copy.deepcopy(sequence[2]);hidden['phase']=fact();hidden['rules']={}
    sequence.insert(3,hidden)
    return sequence


def replay(agent,states,conflicts=None):
    history=[];frames=[]
    for index,state in enumerate(states):
        history=(history+[encode(state)])[-HISTORY:]
        report=diagnose(agent,state,history,dict(status='disabled',reason='Offline: brak transportu wejscia'),
                        bool(conflicts[index]) if conflicts else False)
        frames.append(dict(index=index,phase=state.get('phase'),move_report=report))
    selections=[f['move_report'].get('selection',{}) for f in frames]
    blocked=[i for i,s in enumerate(selections) if s.get('status')=='blocked']
    return dict(source='offline_replay_not_live_execution',checkpoint=str(getattr(agent,'path','test_scores')),
        frames=frames,summary=dict(frames=len(frames),active_selected=sum(bool(s.get('selected')) and s['selected']['scope'] in ('confirmed_visible_constraints','confirmed_client_ui_contract') for s in selections),
        ui_selected=sum(bool(s.get('selected')) and s['selected']['scope'] not in ('confirmed_visible_constraints','confirmed_client_ui_contract') for s in selections),
        blocked_frames=blocked,continued_after_block=any(any(s.get('selected') for s in selections[i+1:]) for i in blocked),
        reached_game_over=bool(selections) and selections[-1].get('status')=='complete',client_input_sent=False))


def native_match(agent,seed=1701,max_decisions=2000,*,sandbox=None):
    """End-to-end model smoke test with native legality, ONLY in local simulator.

    The oracle is explicitly separate from replay/screen legality. This cannot
    certify image-derived actions, hero-option geometry or a live match.
    """
    import taverngym
    import torch
    env=taverngym.BattlegroundsEnv(seed=seed)
    observation,_=env.reset(seed=seed)
    history=[];steps=[];done=False
    for index in range(max_decisions):
        game=taverngym.Game.from_json(env.state_json())
        state=project_game(game,seed,index,'screen_like')
        history=(history+[encode(state)])[-HISTORY:]
        logits=agent.logits(history)
        if logits.shape != (245,) or not torch.isfinite(logits).all():
            raise ValueError('Invalid BC logits')
        order=torch.argsort(logits,descending=True,stable=True).tolist()
        mask=observation['action_mask']
        if mask.shape != (245,) or mask.dtype.kind != 'b':
            raise ValueError('Invalid native legal mask')
        selected=next((i for i in order if mask[i]),None)
        if selected is None:raise RuntimeError('Simulator returned no legal action')
        if sandbox is not None:
            # Only the local simulator sees this oracle. An accepted window
            # gesture must independently decode to the model's legal action.
            received=sandbox.request(env,observation,index,order,selected)
            if type(received) is not int or received != selected or not mask[received]:
                raise RuntimeError('Window did not submit the selected legal action')
        observation,_,done,truncated,info=env.step(selected)
        if truncated or info['illegal'] is not None:
            raise RuntimeError(f"Native step rejected: {info}")
        if sandbox is not None:
            sandbox.verify(env,observation,done,info)
        steps.append(dict(index=index,phase=state['phase'],turn=info['turn'],action=selected,
            name=taverngym.action_name(selected),raw_action=order[0],selected_rank=order.index(selected)+1,
            rejected_before_choice=[dict(action=i,reason='native_mask_illegal') for i in order[:order.index(selected)]],
            legal=not info['illegal'],legality_source='local_simulator_native_oracle_not_screen'))
        if done:break
    return dict(source='local_simulator_native_oracle_not_screen',seed=seed,steps=steps,
        summary=dict(decisions=len(steps),completed=done,placement=info['placement'],turn=info['turn'],
            skipped_first_proposal=sum(s['selected_rank']>1 for s in steps),illegal_actions=sum(not s['legal'] for s in steps),
            client_input_sent=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports',nargs='+',type=Path,help='Saved *_report.json files in chronological order')
    parser.add_argument('--demo',action='store_true',help='Explicit fixture, not a real game recording')
    parser.add_argument('--native-match',action='store_true',help='Full local match, native mask oracle; NOT screen validation')
    parser.add_argument('--seed',type=int,default=1701)
    args=parser.parse_args()
    if sum((args.demo,bool(args.reports),args.native_match))!=1:parser.error('Choose --demo, --native-match or --reports')
    states=[];conflicts=[]
    if args.demo:states=demo_sequence()
    elif args.reports:
        for path in args.reports:
            report=json.loads(path.read_text(encoding='utf-8'))
            states.append(report['reconstruction']);conflicts.append(bool(report.get('tracker',{}).get('conflicts',[])))
    agent=PartialRecommender(CHECKPOINT)
    result=native_match(agent,args.seed) if args.native_match else replay(agent,states,conflicts or None)
    destination=ROOT/'runs'/('ranked_replay_'+uuid.uuid4().hex[:8]);destination.mkdir()
    (destination/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['summary'],ensure_ascii=False));print(destination)


if __name__=='__main__':main()
