"""Paired information ablation on identical, held-out teacher-visited states."""
import argparse
from collections import Counter
from datetime import datetime
import json
import uuid
from pathlib import Path
import numpy as np
import torch
import taverngym
from partial_agent.inference import PartialRecommender
from partial_agent.observation import encode,project_game,HISTORY
from hs_observer.policy import Recommender
from hs_observer.schema import ROOT
from train_partial_agent import teacher_action,PROFILES


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkpoint',type=Path);parser.add_argument('--games',type=int,default=20)
    args=parser.parse_args()
    if args.games<=0: parser.error('Positive games required')
    student=PartialRecommender(args.checkpoint)
    teacher=Recommender(ROOT/'hearthstone_ppo_best.pt',ROOT/'hearthstone_teacher_v2.pt')
    correct=Counter();raw_bad=Counter();unknowns=Counter();targets=Counter();total=0
    for game_id in range(args.games):
        seed=6100000+game_id;game=taverngym.Game(seed=seed);histories={p:[] for p in PROFILES};decision=0;steps=0
        while not game.is_over():
            for seat in range(game.num_players):
                if not game.needs_action(seat): continue
                if seat==0:
                    target,mask=teacher_action(teacher,game);targets[target]+=1;total+=1
                    for profile in PROFILES:
                        frame=encode(project_game(game,seed,decision,profile));history=histories[profile]
                        history.append(frame);histories[profile]=history[-HISTORY:]
                        logits=student.logits(histories[profile]);raw_bad[profile]+=int(not mask[int(logits.argmax())])
                        action=int(logits.masked_fill(~torch.from_numpy(mask),-torch.inf).argmax())
                        correct[profile]+=int(action==target);unknowns[profile]+=int((frame[0]==1).sum())
                    action=target;decision+=1
                else: action=int(game.bot_action(seat))
                game.step(seat,action);steps+=1
                if steps>20000: raise RuntimeError('Action limit')
        if (game_id+1)%5==0: print(f'paired games {game_id+1}/{args.games}, states={total}',flush=True)
    report=dict(seed_base=6100000,games=args.games,identical_states_per_profile=total,
                profiles={p:dict(teacher_agreement=correct[p]/total,raw_illegal_rate=raw_bad[p]/total,
                                 average_unknown_tokens=unknowns[p]/total) for p in PROFILES},
                global_majority_action_baseline=max(targets.values())/total,
                legality='Native mask on outputs only; no native legality feature leakage',
                input_limitation='Synthetic visibility, not a real-image benchmark')
    path=args.checkpoint.parent/('paired_visibility_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]+'.json')
    with path.open('x',encoding='utf-8') as f: json.dump(report,f,indent=2)
    print('PAIRED_REPORT='+str(path),flush=True);print(json.dumps(report),flush=True)


if __name__=='__main__': main()
