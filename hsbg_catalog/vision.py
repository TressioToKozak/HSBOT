"""Classical artwork matching; no PPO training, no inferred live stats.

Artwork can identify a family but usually cannot distinguish normal/golden.
All outputs remain candidates until validated on independent screenshots.
"""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import uuid

import cv2
import numpy as np
from hs_observer.pixel_cache import PixelCache

from .core import DEFAULT_STORE,latest_snapshot,digest
from .sync import save_json


def artwork(image,kind):
    h,w=image.shape[:2]
    # Card frame/text must not dominate feature matches. These are reference-render
    # crops, NOT assumptions about the arrangement of cards in a live shop.
    crop=image[int(h*.10):int(h*.50),int(w*.28):int(w*.74)]
    if crop.size==0: raise ValueError('Empty artwork crop')
    return cv2.resize(crop,(240,240),interpolation=cv2.INTER_AREA)


def source_signature(snapshot):
    catalog=json.loads((Path(snapshot)/'catalog.json').read_text(encoding='utf-8'))
    assets=json.loads((Path(snapshot)/'assets.json').read_text(encoding='utf-8'))
    stable_assets=sorted((a['key'],a['role'],a.get('sha256'),a['status']) for a in assets)
    return digest(dict(catalog=catalog,assets=stable_assets,method_version=1))


def build_index(store=DEFAULT_STORE,snapshot=None):
    store=Path(store);snapshot=Path(snapshot) if snapshot else latest_snapshot(store)
    if snapshot is None: raise ValueError('Najpierw pobierz baze Battlegrounds')
    catalog=json.loads((snapshot/'catalog.json').read_text(encoding='utf-8'))
    cards={r['key']:r for r in catalog['cards']}
    assets=json.loads((snapshot/'assets.json').read_text(encoding='utf-8'))
    sift=cv2.SIFT_create(nfeatures=180,contrastThreshold=.025)
    descriptors=[];points=[];records=[];offset=0
    for asset in sorted(assets,key=lambda item:(item['key'],item['role'])):
        row=cards[asset['key']]
        if (asset['status']!='ok' or asset['role']!='render' or row['variant']!='normal'
                or row['kind'] not in ('minion','hero','spell')): continue
        path=store/asset['path'];raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=asset['sha256']: raise ValueError('Asset integrity error')
        image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        crop=artwork(image,row['kind'])
        keypoints,desc=sift.detectAndCompute(cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY),None)
        if desc is None or len(desc)<7: continue
        descriptors.append(desc)
        points.append(np.array([p.pt for p in keypoints],np.float32))
        records.append(dict(key=row['key'],hsbg_id=row['hsbg_id'],name=row['name'],kind=row['kind'],
                            family_external_id=row['external_id'],simulator=row['simulator'],
                            source_image_sha256=asset['sha256'],start=offset,count=len(desc)))
        offset+=len(desc)
    if not records: raise ValueError('No visual references available')
    output=store/'vision_indexes'/(snapshot.name+'_'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True,exist_ok=False)
    desc=np.vstack(descriptors).astype(np.float32);pts=np.vstack(points).astype(np.float32)
    with (output/'descriptors.bin').open('xb') as f: f.write(desc.tobytes())
    with (output/'points.bin').open('xb') as f: f.write(pts.tobytes())
    save_json(output/'records.json',records)
    save_json(output/'manifest.json',dict(complete=True,snapshot=str(snapshot.resolve()),
        source_signature=source_signature(snapshot),
        method='SIFT_FLANN_RANSAC_artwork_family',reference_cards=len(records),descriptors=len(desc),
        descriptors_sha256=hashlib.sha256(desc.tobytes()).hexdigest(),
        points_sha256=hashlib.sha256(pts.tobytes()).hexdigest(),
        created_at=datetime.now(timezone.utc).isoformat(),calibrated_on_holdout=False))
    return output


def latest_index(store=DEFAULT_STORE):
    paths=[]
    snapshot=latest_snapshot(store)
    if snapshot is None: return None
    signature=source_signature(snapshot)
    for manifest in (Path(store)/'vision_indexes').glob('*/manifest.json'):
        try:
            data=json.loads(manifest.read_text(encoding='utf-8'))
            if data.get('complete') and (Path(data['snapshot']).resolve()==snapshot.resolve()
                                         or data.get('source_signature')==signature):
                paths.append((data.get('created_at',''),manifest.parent))
        except (ValueError,OSError,KeyError): continue
    return sorted(paths)[-1][1] if paths else None


class ArtworkMatcher:
    def __init__(self,path):
        self.path=Path(path)
        manifest=json.loads((self.path/'manifest.json').read_text(encoding='utf-8'))
        self.records=json.loads((self.path/'records.json').read_text(encoding='utf-8'))
        raw=(self.path/'descriptors.bin').read_bytes()
        points=(self.path/'points.bin').read_bytes()
        if (hashlib.sha256(raw).hexdigest()!=manifest['descriptors_sha256']
                or hashlib.sha256(points).hexdigest()!=manifest['points_sha256']):
            raise ValueError('Uszkodzony indeks obrazow')
        self.desc=np.frombuffer(raw,np.float32).reshape(-1,128).copy()
        self.points=np.frombuffer(points,np.float32).reshape(-1,2)
        self.owner=np.empty(len(self.desc),np.int32)
        for index,row in enumerate(self.records): self.owner[row['start']:row['start']+row['count']]=index
        self.sift=cv2.SIFT_create(nfeatures=250,contrastThreshold=.025)
        cv2.setRNGSeed(123)
        self.matcher=cv2.FlannBasedMatcher(dict(algorithm=1,trees=4),dict(checks=64))
        self.matcher.add([self.desc]);self.matcher.train()
        self.query_cache = PixelCache(128)

    def identify(self,image):
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        return self.query_cache.read(gray, (), lambda: self._identify_gray(gray))

    def _identify_gray(self, gray):
        cv2.setRNGSeed(123)
        empty=dict(status='unknown',card_id=None,hsbg_id=None,variant=None,
                   reason='Brak jednoznacznego dopasowania ilustracji',alternatives=[])
        gray=cv2.resize(gray,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        kp,desc=self.sift.detectAndCompute(gray,None)
        if desc is None or len(desc)<7: return empty
        matches=self.matcher.knnMatch(desc,k=2)
        groups={}
        for pair in matches:
            if len(pair)!=2: continue
            first,second=pair
            if first.distance<.70*second.distance:
                owner=int(self.owner[first.trainIdx])
                groups.setdefault(owner,[]).append(first)
        evidence=[]
        for owner,matches in sorted(groups.items(),key=lambda item:len(item[1]),reverse=True)[:8]:
            if len(matches)<4: continue
            src=np.float32([self.points[m.trainIdx] for m in matches])
            dst=np.float32([kp[m.queryIdx].pt for m in matches])
            transform,mask=cv2.findHomography(src,dst,cv2.RANSAC,4)
            if transform is None or mask is None: continue
            inliers=int(mask.sum())
            selected=dst[mask.ravel().astype(bool)]
            coverage=float(cv2.contourArea(cv2.convexHull(selected)))/(gray.shape[0]*gray.shape[1]) if len(selected)>=3 else 0
            row=self.records[owner]
            evidence.append(dict(hsbg_id=row['hsbg_id'],name=row['name'],inliers=inliers,
                                 matches=len(matches),coverage=coverage,owner=owner))
        evidence.sort(key=lambda e:(e['inliers'],e['coverage']),reverse=True)
        empty['alternatives']=[{k:v for k,v in e.items() if k!='owner'} for e in evidence[:3]]
        if not evidence: return empty
        best=evidence[0]
        runner=evidence[1]['inliers'] if len(evidence)>1 else 0
        if best['inliers']<7 or best['inliers']-runner<3 or best['coverage']<.025: return empty
        row=self.records[best['owner']]
        return dict(status='candidate',card_id=None,hsbg_id=row['hsbg_id'],name=row['name'],kind=row['kind'],
                    family_external_id=row['family_external_id'],variant=None,
                    simulator_family=row['simulator'],alternatives=empty['alternatives'],
                    reason='Ilustracja SIFT/RANSAC; wariant i statystyki nieznane, nie podawaj do PPO')
