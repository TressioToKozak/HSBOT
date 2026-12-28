"""Retrospective episode/near-duplicate split; hashes never recognize a card.

Existing screenshots have already informed earlier development. This creates
an isolated evaluation partition, not a claim of a previously blind benchmark.
"""
import argparse
import hashlib
import json
import math
import uuid
from pathlib import Path
import cv2
import numpy as np
from hs_observer.capture import read_image

ROOT=Path(__file__).resolve().parent


def perceptual(image):
    gray=cv2.resize(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),(32,32)).astype(np.float32)
    values=cv2.dct(gray)[:8,:8].ravel()[1:]
    return sum(int(v>np.median(values))<<i for i,v in enumerate(values))


def inventory():
    paths=list((ROOT/'vision_data').glob('*.png'))
    paths+=list((ROOT/'runs').glob('live_samples_*/*.png'))
    paths+=list((ROOT/'runs').glob('hero_diagnostic_*/selection.png'))
    for report in (ROOT/'runs/first_match').glob('*/*_report.json'):
        payload=json.loads(report.read_text(encoding='utf-8'))
        if payload.get('source')=='live_window':
            image=report.with_name(report.name.replace('_report.json','.png'))
            if image.is_file():paths.append(image)
    return sorted(set(paths))


def episode(path):
    rel=path.relative_to(ROOT).as_posix()
    if path.parent.name=='vision_data':
        if path.name.startswith(('live_','diagnostic_hero')):return 'yogg_capture_20261101'
        if path.name.startswith('diagnostic_menu'):return 'menu_capture_20261101'
        return 'legacy_'+path.stem
    if path.parent.name.startswith(('hero_diagnostic_','live_samples_20261101_2039')):return 'yogg_capture_20261101'
    return path.parent.as_posix()


def make_split(paths,test_fraction=.25):
    rows=[]
    for path in paths:
        if path.stem.endswith(('_detected','_binary','_gray','_inverted','_szary','_kontrast','_adaptive','_adaptive_inv')):continue
        image=read_image(path);h,w=image.shape[:2]
        if w<1200 or h<650:continue  # small HUD crops cannot be independent match frames
        rows.append(dict(image=path.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            phash=perceptual(image),episode=episode(path),width=w,height=h,
            _thumb=cv2.resize(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),(64,36)).astype(np.float32)))
    parent=list(range(len(rows)))
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def union(i,j):parent[root(j)]=root(i)
    for i,row in enumerate(rows):
        for j,other in enumerate(rows[:i]):
            if row['episode']==other['episode'] or row['sha256']==other['sha256'] or (
                (row['phash']^other['phash']).bit_count()<=6 and float(np.abs(row['_thumb']-other['_thumb']).mean())<10):union(i,j)
    groups={}
    for i in range(len(rows)):groups.setdefault(root(i),[]).append(i)
    ordered=sorted(groups,key=lambda g:hashlib.sha256('|'.join(sorted(rows[i]['image'] for i in groups[g])).encode()).hexdigest())
    ntest=max(1,math.ceil(len(groups)*test_fraction)) if len(groups)>1 else 0
    test=set(ordered[:ntest]);seen_hashes=set();frames=[]
    for i,row in enumerate(rows):
        key=row['sha256'];unique=key not in seen_hashes;seen_hashes.add(key)
        frames.append({k:v for k,v in row.items() if k!='_thumb'}|dict(group=root(i),split='test' if root(i) in test else 'development',canonical=unique))
    return dict(schema_version=1,scope='real_screenshots_only_retrospective_not_blind',
        grouping='capture_episode OR identical bytes OR phash<=6 AND thumbnail_MAE<10; transitive components',
        warning='All existing images may have informed previous work; no claim of unseen/blind accuracy',
        frames=frames,summary=dict(files=len(rows),unique_images=len(seen_hashes),groups=len(groups),
            development_unique=sum(r['canonical'] and r['split']=='development' for r in frames),
            test_unique=sum(r['canonical'] and r['split']=='test' for r in frames)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'runs'/('offline_dataset_'+uuid.uuid4().hex[:8]))
    args=parser.parse_args();result=make_split(inventory());args.output.mkdir(parents=True,exist_ok=False)
    (args.output/'split.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result['summary']));print(args.output)


if __name__=='__main__':main()
