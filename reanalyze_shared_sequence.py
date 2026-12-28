"""Recompute affected geometry/artwork on selected original frames, not training."""
import argparse
import copy
from datetime import datetime
import json
from pathlib import Path
import uuid
from hs_observer.capture import read_image
from hs_observer.card_preview import inspect_floating_cards,inspect_previews
from hs_observer.dynamic_slots import DynamicSlots
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.client_actions import ClientActionObserver
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parent


def run(session,frame_ids,output_root):
    source=Path(session);manifest=json.loads((source/'session.json').read_text(encoding='utf-8'));profile=manifest['profile']
    output=Path(output_root)/('shared_reanalysis_'+uuid.uuid4().hex[:10]);output.mkdir(parents=True,exist_ok=False)
    manifest=copy.deepcopy(manifest);manifest.update(reanalysis_source=str(source.resolve()),
        reanalysis_scope='geometry_floating_cards_shop_identity_only_original_phase_hud_and_capture_clock',input_enabled=False)
    (output/'session.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    matcher=ArtworkMatcher(latest_index());previous=None;verifier=None;rows=[]
    for number in sorted(set(frame_ids)):
        if previous is None or number!=previous+1:
            geometry=DynamicSlots();verifier=HandCardVerifier(matcher);client=ClientActionObserver(None,matcher)
        previous=number;name=f'frame_{number:05d}'
        report=json.loads((source/(name+'_report.json')).read_text(encoding='utf-8'))
        image=read_image(source/(name+'.png'));state=report['current_observation']
        if state['phase'].get('value')!='shopping':raise ValueError('Selected batch must contain original shopping frames')
        floating=inspect_floating_cards(image,verifier);previews=inspect_previews(image,verifier)
        state,dynamic=geometry.update(image,state,profile,occlusions=[p['bbox'] for p in floating+previews],unassigned_cards=bool(floating))
        state['transient_card_candidates']=floating
        clock=datetime.fromisoformat(report['timestamp']).timestamp()
        state,cards=verifier.update_all(image,state,profile,('shop',),
            frame_context=dict(clock=clock,source=str(source.resolve()),frame_id=name))
        state,client_report=client.update(image,state,profile)
        updated=dict(timestamp=report['timestamp'],current_observation=state,dynamic_slots=dynamic,
            card_analysis=cards,floating_cards=floating,card_previews=previews,client_actions=client_report,
            reanalysis=dict(source=str((source/(name+'_report.json')).resolve()),
                scope=manifest['reanalysis_scope'],input_sent=False))
        (output/(name+'_report.json')).write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8')
        (output/(name+'.png')).write_bytes((source/(name+'.png')).read_bytes())
        row=dict(frame=name,old_floating=len(report.get('floating_cards',[])),new_floating=len(floating),
            shop_slots=dynamic['areas']['shop']['confirmed_slots'],
            confirmed_shop_families=sum(c.get('family',{}).get('status')=='confirmed' for c in state['zones']['shop']['cards']))
        rows.append(row);print(json.dumps(row),flush=True)
    (output/'summary.json').write_text(json.dumps(dict(frames=rows,input_sent=False,scope=manifest['reanalysis_scope']),indent=2),encoding='utf-8')
    print(output,flush=True);return output


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',type=Path,required=True);p.add_argument('--frames',type=int,nargs='+',required=True)
    p.add_argument('--output-root',type=Path,default=ROOT/'runs/shared_reanalysis')
    a=p.parse_args();run(a.session,a.frames,a.output_root)
