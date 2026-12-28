"""Offline sequence replay. Annotation fixtures are explicitly not OCR results."""
from datetime import datetime
import json
from pathlib import Path
import uuid

from .capture import read_image
from .knowledge import reconstruct
from .observer import Observer,ROOT
from .panel import diagnostic_image,run_panel
from .pipeline import tracked_report
from .policy import Recommender
from .review import apply_review
from .tracker import GameStateTracker


class SequenceReplay:
    def __init__(self,manifest,recommender=None,partial_agent=None):
        self.path=Path(manifest).resolve();self.base=self.path.parent
        self.manifest=json.loads(self.path.read_text(encoding='utf-8-sig'))
        if self.manifest.get('schema_version')!=1 or not self.manifest.get('frames'): raise ValueError('Invalid sequence manifest')
        self.recommender=recommender if recommender is not None else (
            None if partial_agent is not None else Recommender(ROOT/'hearthstone_ppo_best.pt',ROOT/'hearthstone_teacher_v2.pt'))
        self.partial_agent=partial_agent
        self.observers={};self.tracker=None;self.session_id=None;self.position=0;self.last=None

    def step(self):
        if self.position>=len(self.manifest['frames']):
            if self.last: return self.last
            raise ValueError('Empty replay')
        entry=self.manifest['frames'][self.position]
        session=entry.get('session_id',self.manifest.get('session_id','replay'))
        if self.tracker is None or entry.get('new_session') or session!=self.session_id:
            self.tracker=GameStateTracker(session);self.session_id=session
        frame=read_image(self.base/entry['image'])
        if entry.get('observation'):
            if self.manifest.get('input_kind')!='labelled_fixture': raise ValueError('Observation JSON requires labelled_fixture mode')
            knowledge=json.loads((self.base/entry['observation']).read_text(encoding='utf-8'))
            if knowledge.get('schema_version')!=2: raise ValueError('Invalid observation schema')
            raw=dict(fields={},phase={'value':None},shop={},board={},hand={},hero={},warnings=['SYNTHETIC LABELLED FIXTURE - not OCR'])
            regions={};reference_size=[frame.shape[1],frame.shape[0]]
            source='labelled_fixture:'+entry['image']
        else:
            profile=(self.base/entry['profile']).resolve() if entry.get('profile') else None
            key=str(profile)
            if key not in self.observers: self.observers[key]=Observer(profile)
            observer=self.observers[key]
            raw=observer.analyze(frame);knowledge=reconstruct(raw)
            if entry.get('review'): knowledge=apply_review(frame,knowledge,(self.base/entry['review']).resolve())
            regions=observer.profile['regions'];reference_size=observer.profile['reference_size']
            source=str((self.base/entry['image']).resolve())
        report=tracked_report(frame,raw,knowledge,self.recommender,self.tracker,entry['timestamp'],
            entry.get('id',str(self.position)),source,regions,reference_size,self.partial_agent)
        self.position+=1
        report['replay']=dict(position=self.position,total=len(self.manifest['frames']),
            input_kind=self.manifest.get('input_kind','screenshots'),manifest=str(self.path),
            timestamp_kind=self.manifest.get('timestamp_kind','recorded'),ended=self.position==len(self.manifest['frames']))
        self.last=(frame,report)
        return self.last

    def run(self,output_root=None):
        output=Path(output_root or ROOT/'runs/sequences')/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8])
        output.mkdir(parents=True,exist_ok=False)
        rows=[]
        while self.position<len(self.manifest['frames']):
            frame,report=self.step();number=self.position
            with (output/f'frame_{number:04d}.json').open('x',encoding='utf-8') as f:
                json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
            diagnostic_image(frame,report).save(output/f'panel_{number:04d}.png')
            rows.append(dict(frame=number,session_id=self.session_id,
                known_features=report['adapter']['known_features'],known_cards=report['adapter']['known_cards'],
                additional_features_from_tracker=report['tracker']['additional_known_features'],
                additional_cards_from_tracker=report['tracker']['additional_known_cards'],
                recovered_facts=report['tracker']['recovered_confirmed_facts'],conflicts=len(report['tracker']['conflicts']),
                recommendation=report['recommendation']['status']))
            print(json.dumps(rows[-1]),flush=True)
        summary=dict(manifest=str(self.path),input_kind=self.manifest.get('input_kind','screenshots'),
            frames=rows,output=str(output),final=rows[-1])
        with (output/'summary.json').open('x',encoding='utf-8') as f: json.dump(summary,f,ensure_ascii=False,indent=2)
        return summary


def run_sequence(args):
    recommender=Recommender(args.checkpoint,args.metadata) if not getattr(args,'partial_checkpoint',None) else None
    partial_agent=None
    if getattr(args,'partial_checkpoint',None):
        from partial_agent.inference import PartialRecommender
        partial_agent=PartialRecommender(args.partial_checkpoint)
    replay=SequenceReplay(args.sequence,recommender,partial_agent)
    if args.headless: print(json.dumps(replay.run(args.output_root),ensure_ascii=False))
    else: run_panel(replay.step,live=True,interval=args.interval)
    return 0
