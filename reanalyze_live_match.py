"""Reanalyse recorded BG observations; no capture, input, training or downloads.

Non-cost OCR/card evidence is reused ONLY from the same saved frame's current
observation, never its merged memory or a native simulator mask.
"""
import argparse
import copy
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
from pathlib import Path
import uuid
from hs_observer.capture import read_image
from hs_observer.knowledge import fact,known,legacy
from hs_observer.temporal_vision import TemporalVision
from hs_observer.live_vision import tier_reading
from hs_observer.scene_reader import SceneReader
from hs_observer.dynamic_slots import DynamicSlots
from hs_observer.client_actions import ClientActionObserver,value,verify_effect
from hs_observer.recognition import NumberReader
from hs_observer.session_guard import ObservationGuard
from partial_agent.inference import PartialRecommender
from partial_agent.observation import encode,HISTORY
from partial_agent.proposals import diagnose

ROOT=Path(__file__).resolve().parent
MODEL=ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt'


def transitions(before,after,elapsed):
    if elapsed>15 or value(before.get('phase',{}))!='shopping' or value(after.get('phase',{}))!='shopping':return []
    def count(s,area):return value(s.get('zones',{}).get(area,{}).get('count',{}))
    def gold(s):
        n=value(s.get('fields',{}).get('gold',{}));return n[0] if isinstance(n,list) and n else n
    changes={a:count(after,a)-count(before,a) if type(count(after,a)) is int and type(count(before,a)) is int else None for a in ('shop','board','hand')}
    a,b=gold(before),gold(after);delta=b-a if type(a) is int and type(b) is int else None
    labels=[]
    if changes['shop']==-1 and changes['hand']==1 and delta is not None and delta<0:labels.append('purchase_candidate')
    if changes['hand']==-1 and changes['board']==1:labels.append('play_candidate')
    if changes['board']==-1 and changes['hand']==0 and delta is not None and delta>0:labels.append('sale_candidate')
    return [dict(kind=k,status='uncertain',source='correlated_visible_deltas',zone_deltas=changes,gold_delta=delta,
                 reason='Kandydat historycznego zdarzenia; nie dowodzi legalnosci ani wykonania przez AI') for k in labels]


def run(sessions,output,phase_only=False,phase_cache=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    records=[]
    for folder in sessions:
        for p in Path(folder).glob('*_report.json'):
            r=json.loads(p.read_text(encoding='utf-8'))
            records.append((r['timestamp'],p,r))
    records.sort(key=lambda item:item[0])
    cached={}
    if phase_cache:
        payload=json.loads(Path(phase_cache).read_text(encoding='utf-8'))
        expected=hashlib.sha256((ROOT/'hs_observer/scene_reader.py').read_bytes()).hexdigest()
        if payload['scene_reader_sha256']!=expected:raise ValueError('Cached phases use a different scene reader version')
        cached={r['source_report']:r for r in payload['frames']}
    reader=NumberReader();scene_reader=SceneReader();geometry=DynamicSlots();client=ClientActionObserver(reader)
    agent=None if phase_only else PartialRecommender(MODEL)
    profile=json.loads((ROOT/'hs_observer/live_profile.json').read_text(encoding='utf-8'))
    history=[];guard=ObservationGuard();temporal=TemporalVision();rows=[];previous=None;previous_time=None
    old_phases=Counter();new_phases=Counter();selected=Counter();active=Counter();event_counts=Counter();gaps=[]
    origin=datetime.fromisoformat(records[0][0]).timestamp() if records else 0
    for stamp,path,old in records:
        image_path=path.with_name(path.name.replace('_report.json','.png'))
        image=read_image(image_path);image_sha=hashlib.sha256(image_path.read_bytes()).hexdigest()
        source=str(path.resolve());old_phase=old['reconstruction']['phase']
        old_phases[value(old_phase) or 'unknown']+=1
        if source in cached:
            entry=cached[source]
            if entry['image_sha256']!=image_sha:raise ValueError('Cached phase belongs to another image')
            scene=entry['scene']
        else:scene=scene_reader.read(image)
        new_phases[scene['value'] or 'unknown']+=1
        row=dict(source_report=source,image=str(image_path.resolve()),image_sha256=image_sha,scene=scene,old_phase=old_phase)
        if not phase_only:
            state=copy.deepcopy(old['current_observation'])
            state['phase']=fact(scene['value'],'confirmed',source='semantic_scene_reader',evidence=[scene['evidence']]) if scene['value'] else fact(reason=scene['reason'])
            clock=datetime.fromisoformat(stamp).timestamp()-origin
            elapsed=clock-previous_time if previous_time is not None else 0
            if elapsed>20:
                gaps.append(dict(source=source,seconds=elapsed))
                geometry=DynamicSlots();client=ClientActionObserver(reader);guard=ObservationGuard();temporal=TemporalVision();history=[];previous=None
            raw=copy.deepcopy(old['state'])
            raw['phase']=dict(value=scene['value'],status=scene['status'])
            if scene['value']=='shopping':raw['fields']['tavern']=tier_reading(image,profile)
            raw=temporal.update(raw)
            state['fields']={k:legacy(v) for k,v in raw.get('fields',{}).items()}
            if scene['value']!='shopping':
                state['controls']={}
                for area in ('shop','board','hand'):state['zones'][area]=dict(cards=[],count=fact(),complete=fact())
                for key in ('gold','tavern','refresh_price','upgrade_price','freeze_price'):state['fields'][key]=fact(reason='Nie jest to faza zakupow')
            else:
                def price(name):
                    x,y,w,h=profile['regions'][name+'_price'];result=reader.read_control(image[y:y+h,x:x+w],20)
                    return name,fact(result['value'],'uncertain',source='frame_hud_white_ocr',evidence=result.get('evidence',[])) if result.get('value') is not None else fact(reason='Biezacy OCR kosztu niepewny')
                with ThreadPoolExecutor(max_workers=3) as pool:
                    for name,reading in pool.map(price,('refresh','upgrade','freeze')):state['fields'][name+'_price']=reading
            state,_=geometry.update(image,state,profile)
            state,client_report=client.update(image,state,profile)
            history=(history+[encode(state)])[-HISTORY:]
            move=diagnose(agent,state,history,dict(status='disabled',reason='Offline, bez transportu wejscia'))
            lifecycle=guard.update(state,move.get('selection',{}),image_sha,clock)
            choice=move.get('selection',{}).get('selected') or {}
            selected[choice.get('name','none')]+=1
            for name in client_report['confirmed_types']:active[name]+=1
            events=transitions(previous,state,elapsed) if previous is not None else []
            event_counts.update(e['kind'] for e in events)
            row.update(client_actions=client_report,move_report=move,session_guard=lifecycle,transition_candidates=events)
            previous=state;previous_time=clock
            destination=output/(path.parent.name+'_'+path.name)
            destination.write_text(json.dumps(dict(timestamp=stamp,reconstruction=state,**row),ensure_ascii=False,indent=2),encoding='utf-8')
        rows.append(row)
    summary=dict(frames=len(rows),old_phases=dict(old_phases),new_phases=dict(new_phases),selected=dict(selected),
        confirmed_types=dict(active),transition_candidates=dict(event_counts),gaps=gaps,input_sent=False,
        scope='same-frame cached non-cost OCR/card evidence; fresh phases, geometry and control costs; not live execution')
    payload=dict(summary=summary,frames=rows,checkpoint_sha256=hashlib.sha256(MODEL.read_bytes()).hexdigest(),
        scene_reader_sha256=hashlib.sha256((ROOT/'hs_observer/scene_reader.py').read_bytes()).hexdigest())
    (output/'evaluation.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False),flush=True);print(output,flush=True)
    return payload


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sessions',nargs='+',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'runs'/('match_reanalysis_'+uuid.uuid4().hex[:8]))
    parser.add_argument('--phase-only',action='store_true')
    parser.add_argument('--phase-cache',type=Path)
    args=parser.parse_args();run(args.sessions,args.output,args.phase_only,args.phase_cache)
