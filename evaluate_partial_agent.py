"""Independent game evaluation. Native mask is an explicit simulator-only oracle."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import uuid
import numpy as np
import torch
import taverngym

from hs_observer.schema import ROOT
from hs_observer.policy import Recommender
from hs_observer.legal import visible_actions
from partial_agent.inference import PartialRecommender
from partial_agent.observation import project_game,encode,HISTORY,stack_history
from train_partial_agent import teacher_action,PROFILES


def evaluate_games(student,games,profile,teacher=None,seed_base=4100000):
    places=[];raw_illegal=0;decisions=0;visible_covered=0;output_illegal=0;actions=Counter()
    for game_id in range(games):
        seed=seed_base+game_id;game=taverngym.Game(seed=seed);history=[];decision=0;steps=0
        while not game.is_over():
            progressed=False
            for seat in range(game.num_players):
                if not game.needs_action(seat): continue
                progressed=True
                if seat==0:
                    if teacher is not None: action,mask=teacher_action(teacher,game)
                    else:
                        view=project_game(game,seed,decision,profile);history.append(encode(view));history=history[-HISTORY:]
                        mask=np.frombuffer(game.legal_mask(0),dtype=np.uint8).astype(bool)
                        logits=student.logits(history)
                        raw_illegal+=int(not mask[int(logits.argmax())]);decisions+=1
                        visible_covered+=int(bool(visible_actions(view)['confirmed_legal']))
                        # No extra hidden state is fed to the model. Mask restricts the output.
                        result=student.recommend(view,history,native_mask=mask)
                        if result['status']!='ready': raise RuntimeError(result)
                        action=result['action'];output_illegal+=int(not mask[action]);actions[taverngym.action_name(action)]+=1
                        decision+=1
                else: action=int(game.bot_action(seat))
                game.step(seat,action);steps+=1
                if steps>20000: raise RuntimeError('Action limit')
            if not progressed and not game.is_over(): raise RuntimeError('Stalled simulator')
        places.append(int(game.placements()[0]))
        if (game_id+1)%10==0: print(f'evaluate {profile}: {game_id+1}/{games}',flush=True)
    top4=sum(p<=4 for p in places)
    return dict(profile=profile,games=games,seed_base=seed_base,average_place=float(np.mean(places)),
                top4_count=top4,top4_percent=100*top4/games,placements=dict(Counter(places)),
                decisions=decisions,raw_argmax_illegal=raw_illegal,illegal_after_gate=output_illegal,
                visible_only_covered_decisions=visible_covered,legality='native_oracle_for_simulator_only',
                frequent_actions=actions.most_common(8))


def agreement_by_profile(student,path):
    with np.load(path) as data:
        ids=torch.from_numpy(data['ids']);dense=torch.from_numpy(data['dense']);lengths=torch.from_numpy(data['lengths'])
        targets=data['targets'];legal=data['legal'];profiles=data['profiles'];results={}
        with torch.inference_mode():
            for profile in PROFILES:
                indices=np.flatnonzero(profiles==profile);correct=0;baseline=0;raw_bad=0;card_unknown=0;available=0
                for subset in np.array_split(indices,max(1,(len(indices)+255)//256)):
                    if not len(subset): continue
                    logits=student.model(ids[subset],dense[subset],lengths[subset])
                    raw=logits.argmax(1).numpy();raw_bad+=int((~legal[subset,np.asarray(raw)]).sum())
                    predictions=logits.masked_fill(~torch.from_numpy(legal[subset]),-1e9).argmax(1).numpy()
                    correct+=int((predictions==targets[subset]).sum())
                    baseline+=int((np.argmax(legal[subset],axis=1)==targets[subset]).sum())
                results[profile]=dict(decisions=len(indices),agreement=correct/len(indices),
                    first_legal_baseline_agreement=baseline/len(indices),raw_illegal_rate=raw_bad/len(indices))
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkpoint',type=Path)
    parser.add_argument('--games',type=int,default=40)
    parser.add_argument('--seed-base',type=int,default=4100000)
    args=parser.parse_args()
    if args.games<=0: parser.error('Positive games required')
    student=PartialRecommender(args.checkpoint)
    teacher=Recommender(ROOT/'hearthstone_ppo_best.pt',ROOT/'hearthstone_teacher_v2.pt')
    torch.set_num_threads(1)
    results=[evaluate_games(student,args.games,profile,seed_base=args.seed_base) for profile in PROFILES]
    baseline=evaluate_games(student,args.games,'legacy_teacher_full_state',teacher,seed_base=args.seed_base)
    report=dict(student_checkpoint=str(args.checkpoint.resolve()),agreement_by_profile=agreement_by_profile(student,args.checkpoint.parent/'validation.npz'),
                independent_games=results,teacher_baseline=baseline,
                limitation='Small sample; synthetic visibility, native legality oracle; no claim of real-game win rate')
    path=args.checkpoint.parent/('evaluation_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]+'.json')
    with path.open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,ensure_ascii=False)
    print('EVALUATION_REPORT='+str(path),flush=True)
    print(json.dumps(report),flush=True)


if __name__=='__main__': main()
