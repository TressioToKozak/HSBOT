"""Image-only family transfer audit. No oracle, training, clicks or inferred costs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import uuid
import math
from datetime import datetime
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import shop_positions,board_positions,hand_positions,overlap
from hs_observer.hand_cards import HandCardVerifier
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parent


def family_transfers(before,after):
    """Conservation candidates only; swapping hand contents must not conflate cards."""
    if before.get('phase')!='shopping' or after.get('phase')!='shopping':return []
    if before.get('video_source') and before.get('video_source')==after.get('video_source'):
        a,b=before.get('video_seconds'),after.get('video_seconds')
        if not all(isinstance(t,(int,float)) and math.isfinite(t) for t in (a,b)):return []
        elapsed=b-a
    else:
        if before.get('video_source') or after.get('video_source'):return []
        if not before.get('timestamp') or not after.get('timestamp'):return []
        try:elapsed=(datetime.fromisoformat(after['timestamp'])-datetime.fromisoformat(before['timestamp'])).total_seconds()
        except (TypeError,ValueError):return []
    if not 0<elapsed<=15:return []
    def inventory(frame,area):
        zone=frame['zones'][area]
        if not zone['geometry_complete'] or any(c['family_id'] is None for c in zone['cards']):return None
        return Counter(c['family_id'] for c in zone['cards'])
    inventories={}
    for area in ('shop','hand','board'):
        a,b=inventory(before,area),inventory(after,area)
        if a is not None and b is not None:inventories[area]=(a-b,b-a)
    events=[]
    for kind,origin,target in [('purchase_candidate','shop','hand'),('play_candidate','hand','board')]:
        if origin not in inventories or target not in inventories:continue
        for family,n in (inventories[origin][0]&inventories[target][1]).items():
            events.append(dict(kind=kind,family_id=family,count=n,status='uncertain',source='cross_zone_artwork_family_deltas',
                unknown=['Exact variant','Cause of movement','Pre-action legality','Individual purchase cost'],
                executable=False,input_sent=False))
    return events


def audit(paths,output,video_manifest=None):
    verifier=HandCardVerifier(ArtworkMatcher(latest_index()))
    empty=read_image(ROOT/'vision_data/hearthstone_screen.png')
    rows=[]
    from hs_observer.card_motion import CardMotionMemory
    motion=CardMotionMemory()
    timing={}
    if video_manifest:
        manifest_path=Path(video_manifest).resolve()
        manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        timing={str((manifest_path.parent/r['image']).resolve()):dict(video_source=manifest['source'],
                video_seconds=r['video_seconds'],frame_index=r['frame_index']) for r in manifest['frames']}
    for path in paths:
        image=read_image(path)
        import cv2
        image=cv2.resize(image,(1920,1080))
        from hs_observer.card_preview import inspect_previews,inspect_floating_cards
        previews=inspect_previews(image,verifier)
        floating=inspect_floating_cards(image,verifier)
        zones={}
        for area,detector in [('shop',shop_positions),('board',board_positions),('hand',lambda a:hand_positions(a,empty))]:
            detected=detector(image);cards=[]
            for slot,box in enumerate(detected['boxes']):
                x,y,w,h=map(round,box);row,evidence=verifier.recognize(image[y:y+h,x:x+w])
                if row and row['kind'] not in ('minion','spell','tavern_spell'):row=None
                cards.append(dict(position_hypothesis=slot,bbox=box,family_id=row['external_id'] if row else None,
                    name=row['name'] if row else None,kind=row['kind'] if row else None,
                    exact_variant=None,status='single_frame_family_match' if row else 'unknown',evidence=evidence[:2]))
            region={'shop':[417,264,1059,242],'board':[411,498,1059,249],'hand':[520,930,680,150]}[area]
            covered=any(overlap(p['bbox'],region)>0 for p in previews+floating) or (area=='hand' and bool(floating))
            zones[area]=dict(geometry_complete=bool(detected['complete'] and not covered),
                preview_occluded=covered,geometry_scope='single-frame hypothesis, not a legal-action proof',cards=cards)
        from hs_observer.scene_reader import SceneReader
        from hs_observer.recognition import NumberReader
        NumberReader()  # configure local OCR; no training
        phase=SceneReader().read(image)['value']
        companion=Path(path).with_name(Path(path).stem+'_report.json')
        saved=json.loads(companion.read_text(encoding='utf-8')) if companion.is_file() else {}
        row=dict(image=str(Path(path).resolve()),zones=zones,phase=phase,timestamp=saved.get('timestamp'),
                         previews=previews,floating=floating,**timing.get(str(Path(path).resolve()),{}))
        sightings=[dict(family_id=c['family_id'],area=area,bbox=c['bbox'],frame=row['image'],status='uncertain')
                   for area,z in zones.items() for c in z['cards'] if c['family_id']]
        sightings.extend(dict(family_id=p['family_id'],area=area,bbox=p['bbox'],frame=row['image'],status='uncertain')
                         for area,items in [('preview',previews),('floating',floating)] for p in items)
        row['card_motion']=motion.update(sightings,row.get('video_seconds'),row.get('video_source'),phase)
        rows.append(row)
        print(Path(path).name,{a:[c['name'] for c in z['cards']] for a,z in zones.items()},flush=True)
    intervals=[dict(before=rows[i]['image'],after=rows[j]['image'],intermediate_frames=j-i-1,
                    candidates=family_transfers(rows[i],rows[j]))
               for i in range(len(rows)) for j in range(i+1,min(len(rows),i+3))]
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    payload=dict(scope='observed artwork families; variants and action legality remain unknown',frames=rows,intervals=intervals)
    (output/'report.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print(output,flush=True)
    return payload


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--images',nargs='+',type=Path)
    parser.add_argument('--video-manifest',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'runs'/('family_transfer_'+uuid.uuid4().hex[:8]))
    args=parser.parse_args()
    if not args.images and not args.video_manifest:parser.error('Provide --images or --video-manifest')
    paths=args.images
    if paths is None:
        m=json.loads(args.video_manifest.read_text(encoding='utf-8'))
        paths=[args.video_manifest.parent/r['image'] for r in m['frames']]
    audit(paths,args.output,args.video_manifest)
