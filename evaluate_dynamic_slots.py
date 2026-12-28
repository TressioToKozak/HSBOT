"""Offline geometry evaluation. Labels are NEVER supplied to the detector.

Phase is declared shopping for this isolated geometry benchmark; full observer
phase recognition is tested separately. No model training or mouse input.
"""
import argparse
import json
import uuid
from pathlib import Path
import cv2
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import DynamicSlots,CAP
from hs_observer.knowledge import reconstruct
from hs_observer.diagnostic_execution import Calibration,slot_geometry

ROOT=Path(__file__).resolve().parent


def evaluate(manifest,output=None):
    payload=json.loads(Path(manifest).read_text(encoding='utf-8'))
    profile=json.loads((ROOT/'hs_observer/live_profile.json').read_text())
    totals=dict(frames=0,expected_occupied=0,localized_correct=0,localized_wrong=0,
                confirmed_occupied_correct=0,confirmed_occupied_wrong=0,
                confirmed_empty_correct=0,confirmed_empty_wrong=0,expected_after_warmup=0)
    rows=[];group=None;detector=None
    for sample in payload['frames']:
        if sample['group']!=group:
            detector=DynamicSlots();group=sample['group'];warmup=True
        else:warmup=False
        image=read_image(ROOT/sample['image'])
        raw=dict(fields={},phase=dict(value='shopping',status='observed'),**{a:dict(candidates=[]) for a in CAP})
        knowledge,report=detector.update(image,reconstruct(raw),profile)
        geometry=slot_geometry(knowledge,profile,Calibration(image.shape,profile))
        row=dict(image=sample['image'],warmup=warmup,areas={})
        for area,expected in sample['counts'].items():
            actual=[r for r in geometry if r['area']==area]
            centers=payload['centers'][sample['group']][area]
            if len(centers)!=expected:raise ValueError('Niespojne etykiety testowe')
            correct=0;confirmed_correct=0;confirmed_wrong=0
            for index,item in enumerate(actual):
                x,y=item['center']['client_pixels']
                right=index<expected and max(abs(x-centers[index][0]),abs(y-centers[index][1]))<=payload['tolerance_pixels']
                correct+=int(right)
                if item['status']=='confirmed':
                    confirmed_correct+=int(right);confirmed_wrong+=int(not right)
            empty_right=empty_wrong=0
            for slot in knowledge['zones'][area]['slot_states']:
                if slot['occupied'].get('value') is False:
                    if slot['index']>=expected:empty_right+=1
                    else:empty_wrong+=1
            totals['expected_occupied']+=expected
            totals['localized_correct']+=correct;totals['localized_wrong']+=len(actual)-correct
            totals['confirmed_occupied_correct']+=confirmed_correct;totals['confirmed_occupied_wrong']+=confirmed_wrong
            totals['confirmed_empty_correct']+=empty_right;totals['confirmed_empty_wrong']+=empty_wrong
            if not warmup:totals['expected_after_warmup']+=expected
            row['areas'][area]=dict(expected=expected,detected=len(actual),correct=correct,
                confirmed_correct=confirmed_correct,confirmed_wrong=confirmed_wrong,
                empty_correct=empty_right,empty_wrong=empty_wrong,detector=report['areas'][area])
        totals['frames']+=1;rows.append(row)
    result=dict(scope=payload['scope'],phase_source='test fixture only, not inferred',totals=totals,frames=rows)
    if output:
        output=Path(output);output.mkdir(parents=True,exist_ok=False)
        (output/'evaluation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,default=ROOT/'vision_sequences/dynamic_slots_v1/heldout.json')
    parser.add_argument('--output',type=Path,default=ROOT/'runs'/('dynamic_geometry_eval_'+uuid.uuid4().hex[:8]))
    args=parser.parse_args();result=evaluate(args.manifest,args.output)
    print(json.dumps(result['totals'],ensure_ascii=False));print(args.output)
