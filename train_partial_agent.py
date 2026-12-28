"""Train a NEW partial-observation BC student. Never write legacy checkpoints."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time
import uuid

import numpy as np
import torch
from torch import nn
import taverngym

from hs_observer.policy import Recommender
from hs_observer.schema import ROOT,runtime_contract
from partial_agent.observation import project_game,encode,stack_history,HISTORY,DENSE,TOKENS
from partial_agent.model import PartialPolicy

PROFILES=('clear','screen_like','cropped','minimal')


def teacher_action(teacher,game):
    raw_f,raw_c=game.observe(0)
    f=np.frombuffer(raw_f,dtype='<f4').copy();c=np.frombuffer(raw_c,dtype='<i4').astype(np.int64)
    mask=np.frombuffer(game.legal_mask(0),dtype=np.uint8).astype(bool)
    f=np.clip((np.clip(f,-10,10)-teacher.mean)/teacher.std,-5,5)
    with torch.inference_mode():
        logits=teacher.model(torch.from_numpy(f).unsqueeze(0),torch.from_numpy(c).unsqueeze(0))[0]
        action=int(logits.masked_fill(~torch.from_numpy(mask),-torch.inf).argmax())
    if not mask[action]: raise AssertionError('Teacher illegal action')
    return action,mask


def collect(teacher,games,seed_base):
    rows=[];places=[]
    for game_id in range(games):
        seed=seed_base+game_id;game=taverngym.Game(seed=seed);history=[];decision=0;steps=0
        profile=PROFILES[game_id%len(PROFILES)]
        while not game.is_over():
            progressed=False
            for seat in range(game.num_players):
                if not game.needs_action(seat): continue
                progressed=True
                if seat==0:
                    action,mask=teacher_action(teacher,game)
                    history.append(encode(project_game(game,seed,decision,profile)));history=history[-HISTORY:]
                    ids,dense,length=stack_history(history)
                    rows.append((ids,dense,length,action,mask,seed,profile));decision+=1
                else: action=int(game.bot_action(seat))
                game.step(seat,action);steps+=1
                if steps>20000: raise RuntimeError('Game action limit exceeded')
            if not progressed and not game.is_over(): raise RuntimeError('Simulator stalled')
        places.append(int(game.placements()[0]))
        if (game_id+1)%10==0: print(f'collect {game_id+1}/{games}, decisions={len(rows)}',flush=True)
    return dict(ids=np.stack([r[0] for r in rows]),dense=np.stack([r[1] for r in rows]),
                lengths=np.asarray([r[2] for r in rows],np.int64),targets=np.asarray([r[3] for r in rows],np.int64),
                legal=np.stack([r[4] for r in rows]),seeds=np.asarray([r[5] for r in rows]),
                profiles=np.asarray([r[6] for r in rows])),places


def tensors(data):
    return {k:torch.from_numpy(data[k]) for k in ('ids','dense','lengths','targets','legal')}


def agreement(model,data):
    correct=0;loss=0
    model.eval()
    with torch.inference_mode():
        for ids in torch.arange(len(data['targets'])).split(256):
            logits=model(data['ids'][ids],data['dense'][ids],data['lengths'][ids])
            logits=logits.masked_fill(~data['legal'][ids],-1e9)
            correct+=int((logits.argmax(1)==data['targets'][ids]).sum())
            loss+=float(nn.functional.cross_entropy(logits,data['targets'][ids],reduction='sum'))
    return dict(agreement=correct/len(data['targets']),loss=loss/len(data['targets']))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--games',type=int,default=120)
    parser.add_argument('--validation-games',type=int,default=24)
    parser.add_argument('--epochs',type=int,default=10)
    parser.add_argument('--reuse-data',type=Path,help='Read prior train/validation NPZ; copy into a NEW run without altering originals')
    parser.add_argument('--unmasked-weight',type=float,default=.35)
    parser.add_argument('--init-teacher-embeddings',action='store_true')
    args=parser.parse_args()
    if min(args.games,args.validation_games,args.epochs)<=0: parser.error('Positive counts required')
    if not 0<=args.unmasked_weight<=1: parser.error('unmasked-weight must be 0..1')
    output=ROOT/'runs/partial_agent'/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True,exist_ok=False)
    protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*.pt')}
    teacher=Recommender(ROOT/'hearthstone_ppo_best.pt',ROOT/'hearthstone_teacher_v2.pt')
    contract=runtime_contract()
    if not contract['valid']: raise RuntimeError(contract)
    torch.manual_seed(20261101);np.random.seed(20261101);torch.set_num_threads(4)
    if args.reuse_data:
        with np.load(args.reuse_data/'train.npz') as data: train={k:data[k].copy() for k in data.files}
        with np.load(args.reuse_data/'validation.npz') as data: validation={k:data[k].copy() for k in data.files}
    else:
        train,train_places=collect(teacher,args.games,2100000)
        validation,val_places=collect(teacher,args.validation_games,3100000)
    if np.intersect1d(train['seeds'],validation['seeds']).size: raise ValueError('Train and validation games overlap')
    actual_train_games=len(np.unique(train['seeds']));actual_val_games=len(np.unique(validation['seeds']))
    for name,data in [('train',train),('validation',validation)]:
        with (output/(name+'.npz')).open('xb') as f: np.savez_compressed(f,**data)
    train=tensors(train);validation=tensors(validation)
    model=PartialPolicy();optimizer=torch.optim.Adam(model.parameters(),lr=.0006)
    if args.init_teacher_embeddings:
        with torch.no_grad():
            model.embedding.weight[2:].copy_(teacher.model.embedding.weight)
            model.embedding.weight[0].copy_(teacher.model.embedding.weight[0])
    records=[];best_loss=float('inf');best_state=None
    for epoch in range(args.epochs):
        model.train()
        for idx in torch.randperm(len(train['targets'])).split(256):
            logits=model(train['ids'][idx],train['dense'][idx],train['lengths'][idx])
            # Oracle mask constrains the LOSS only; it is NOT provided as an input.
            masked=logits.masked_fill(~train['legal'][idx],-1e9)
            loss=nn.functional.cross_entropy(masked,train['targets'][idx])+args.unmasked_weight*nn.functional.cross_entropy(logits,train['targets'][idx])
            optimizer.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1.);optimizer.step()
        metrics=agreement(model,validation);records.append(dict(epoch=epoch+1,**metrics))
        print(json.dumps(records[-1]),flush=True)
        if metrics['loss']<best_loss:
            best_loss=metrics['loss'];best_state={k:v.detach().clone() for k,v in model.state_dict().items()}
    model.load_state_dict(best_state)
    report=dict(train_games=actual_train_games,validation_games=actual_val_games,train_decisions=len(train['targets']),
        validation_decisions=len(validation['targets']),train_seed_base=2100000,validation_seed_base=3100000,
        profiles=PROFILES,epochs=records,selected_by='minimum_validation_cross_entropy',
        training_loss=f'masked_CE + {args.unmasked_weight} * unmasked_CE',reuse_data=str(args.reuse_data) if args.reuse_data else None,
        teacher_embeddings_initialized=args.init_teacher_embeddings,
        train=agreement(model,train),validation=agreement(model,validation),
        teacher_checkpoint_sha256=protected[str(ROOT/'hearthstone_ppo_best.pt')],
        contract=contract,synthetic_visibility_not_calibrated_ocr=True)
    checkpoint=dict(format_version=1,model=model.state_dict(),contract=contract,
                    schema=dict(history=HISTORY,dense=DENSE,tokens=TOKENS),report=report)
    with (output/'student.pt').open('xb') as f: torch.save(checkpoint,f)
    after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*.pt')}
    if after!=protected: raise AssertionError('Legacy checkpoint changed')
    report['legacy_models_unchanged']=True
    with (output/'training.json').open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,ensure_ascii=False)
    print('STUDENT_CHECKPOINT='+str(output/'student.pt'),flush=True)


if __name__=='__main__': main()
