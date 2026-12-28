"""Read-only per-crop artwork benchmark. Experimental matchers are offline only."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import cv2
import numpy as np

from hs_observer.capture import read_image
from hs_observer.card_preview import floating_boxes, inspect_floating_cards, inspect_previews, preview_boxes
from hs_observer.hand_cards import HandCardVerifier
from hsbg_catalog.vision import ArtworkMatcher, latest_index


def preview_border_candidates(image, boxes):
    """Experimental two-edge test on normalized frames."""
    retained = []
    for x,y,w,h in boxes:
        gray = cv2.cvtColor(image[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY)
        lines = cv2.HoughLinesP(cv2.Canny(gray,60,150),1,np.pi/180,40,
                               minLineLength=max(40,round(.22*h)),maxLineGap=9)
        if lines is None:
            continue
        sides = set()
        for x1,y1,x2,y2 in lines.reshape(-1,4):
            if abs(x2-x1)<=.12*abs(y2-y1):
                sides.add('left' if (x1+x2)/2 < w/2 else 'right')
        if len(sides)==2:
            retained.append([x,y,w,h])
    return retained


class AuditVerifier(HandCardVerifier):
    def __init__(self, matcher, method, rows):
        super().__init__(matcher)
        self.method, self.measurements = method, rows
        self.orb = cv2.ORB_create(nfeatures=1500)
        self.orb_refs = {}

    def recognize(self, crop, candidate_ids=(), observed_tier=None):
        start = perf_counter()
        self.detail_ms = 0
        self.detail_calls = 0
        hits = self.artwork_cache.hits
        result, evidence = super().recognize(crop, candidate_ids, observed_tier)
        self.measurements.append(dict(frame=self.frame_name, area=self.area,
            probe=self.probe_index, crop_size=list(crop.shape[:2]),
            wall_ms=(perf_counter()-start)*1000, detail_ms=self.detail_ms,
            detail_calls=self.detail_calls,
            cache_hit=self.artwork_cache.hits>hits, match=result['external_id'] if result else None,
            compared_families=[e['hsbg_id'] for e in evidence]))
        self.probe_index += 1
        return result, evidence

    def update(self, frame, knowledge, profile, hand_slot=0, area='hand', allow_geometry_candidate=False):
        self.area = area
        return super().update(frame,knowledge,profile,hand_slot,area,allow_geometry_candidate)

    def _match_detail(self, gray, ids, tier):
        start = perf_counter()
        try:
            if self.method == 'sift4':
                return super()._match_detail(gray,ids,tier)
            return self._experimental(gray,ids,tier)
        finally:
            self.detail_ms += (perf_counter()-start)*1000
            self.detail_calls += 1

    def _orb_reference(self, row):
        key = row['key']
        if key not in self.orb_refs:
            asset = self.assets.get(key)
            if asset is None:
                return None
            # Reuse the production asset integrity check before reading it.
            reference = self._reference(row)
            image = read_image(self.store / asset['path'])
            h,w = image.shape[:2]
            art = image[round(h*.119):round(h*.491),round(w*.166):round(w*.86)]
            points,desc = self.orb.detectAndCompute(cv2.cvtColor(art,cv2.COLOR_BGR2GRAY),None)
            self.orb_refs[key] = points,desc,reference[2]
        return self.orb_refs[key]

    def _experimental(self, gray, ids, tier):
        scale = 2
        image = cv2.resize(gray,None,fx=scale,fy=scale)
        binary = self.method == 'orb2'
        extractor = self.orb if binary else self.sift
        points, desc = extractor.detectAndCompute(image,None)
        if desc is None:
            return None,[]
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING if binary else cv2.NORM_L2)
        evidence = []
        for card_id in sorted(ids):
            row = self.rows.get(card_id)
            if row is None or (tier is not None and row.get('tier') not in (None,tier)):
                continue
            ref = self._orb_reference(row) if binary else self._reference(row)
            if ref is None or ref[1] is None:
                continue
            ref_points, ref_desc, digest = ref
            pairs = matcher.knnMatch(ref_desc,desc,k=2)
            matches = [pair[0] for pair in pairs if len(pair)==2 and pair[0].distance<.75*pair[1].distance]
            if len(matches)<4:
                continue
            src=np.float32([ref_points[m.queryIdx].pt for m in matches])
            dst=np.float32([points[m.trainIdx].pt for m in matches])
            cv2.setRNGSeed(123)
            _,mask=cv2.findHomography(src,dst,cv2.RANSAC,2.5)
            if mask is None:
                continue
            selected=dst[mask.ravel().astype(bool)]
            if not len(selected):
                continue
            coverage=cv2.contourArea(cv2.convexHull(selected))/image.size if len(selected)>=3 else 0.
            low,high=selected.min(axis=0)/scale,selected.max(axis=0)/scale
            evidence.append(dict(hsbg_id=card_id,name=row['name'],inliers=len(selected),
                matches=len(matches),coverage=coverage,render_sha256=digest,catalog_tier=row.get('tier'),
                observed_tier=tier,matched_art_bbox=[*map(float,low),*map(float,high-low)]))
        evidence.sort(key=lambda e:e['inliers'],reverse=True)
        if not evidence:
            return None,evidence
        best=evidence[0]
        runner=evidence[1]['inliers'] if len(evidence)>1 else 0
        if best['inliers']<12 or best['inliers']-runner<6 or best['coverage']<.04 or best['inliers']/best['matches']<.5:
            return None,evidence
        return self.rows[best['hsbg_id']],evidence


def run_pass(frames, profile, labels, method):
    measurements, outputs = [], []
    verifier = AuditVerifier(ArtworkMatcher(latest_index()),method,measurements)
    frame_ms = []
    for index,(name,image,state) in enumerate(frames):
        start = perf_counter()
        verifier.frame_name, verifier.probe_index = name, 0
        large, moving = preview_boxes(image), floating_boxes(image)
        verifier.area = 'preview'
        previews = inspect_previews(image,verifier,boxes=large)
        verifier.area = 'floating'
        floating = inspect_floating_cards(image,verifier,boxes=moving)
        _,cards=verifier.update_all(image,state,profile,frame_context=dict(
            clock=float(index),source='artwork_benchmark',frame_id=name))
        outputs.append(dict(frame=name,preview_candidates=len(large),floating_candidates=len(moving),
            previews=[p['family_id'] for p in previews],floating=[p['family_id'] for p in floating],
            cards={f"{c['area']}:{c['slot']}":c.get('family_id') for c in cards if c['status']=='confirmed'}))
        frame_ms.append((perf_counter()-start)*1000)
    fp=fn=0
    for row in outputs:
        expected=labels[row['frame']]['overlays']
        for field,label in [('previews','card_previews'),('floating','floating_cards')]:
            delta=len(row[field])-expected[label]
            fp+=max(0,delta)
            fn+=max(0,-delta)
    return dict(method=method,median_ms=median(frame_ms),p95_ms=quantiles(frame_ms,n=100,method='inclusive')[94],
        extra_overlay_detections=fp,missed_overlay_detections=fn,
        frames=outputs,probes=measurements)


def summarize_results(results):
    by_method = defaultdict(list)
    differences = defaultdict(Counter)
    for batch in results:
        baseline = next(row for row in batch if row['method']=='sift4')
        for run in batch:
            method = run['method']
            by_method[method].append(run)
            for before, after in zip(baseline['frames'], run['frames']):
                expected, observed = before['cards'], after['cards']
                differences[method]['missing_slot_family'] += len(expected.keys()-observed.keys())
                differences[method]['additional_slot_family'] += len(observed.keys()-expected.keys())
                differences[method]['changed_slot_family'] += sum(
                    expected[key] != observed[key] for key in expected.keys() & observed.keys())
    result = {}
    for method, runs in by_method.items():
        areas = defaultdict(list)
        for run in runs:
            for probe in run['probes']:
                areas[probe['area']].append(probe)
        result[method] = dict(
            repeats=[{key:round(run[key],2) for key in ('median_ms','p95_ms')} for run in runs],
            extra_overlay_detections=sum(run['extra_overlay_detections'] for run in runs),
            missed_overlay_detections=sum(run['missed_overlay_detections'] for run in runs),
            first_frame_floating_families=[run['frames'][0]['floating'] for run in runs],
            slot_family_differences_vs_sift4=dict(differences[method]),
            areas={area:dict(probes=len(items), wall_median_ms=round(median(p['wall_ms'] for p in items),2),
                wall_p95_ms=round(quantiles([p['wall_ms'] for p in items],n=100,method='inclusive')[94],2),
                detail_calls=sum(p['detail_calls'] for p in items),
                detail_total_ms=round(sum(p['detail_ms'] for p in items),2),
                exact_crop_hits=sum(p['cache_hit'] for p in items))
                for area,items in areas.items()})
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session',type=Path)
    parser.add_argument('labels',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    profile=json.loads((args.session/'session.json').read_text(encoding='utf-8'))['profile']
    labels=json.loads(args.labels.read_text(encoding='utf-8'))
    frames=[]
    for name in sorted(labels):
        report=json.loads((args.session/(name+'_report.json')).read_text(encoding='utf-8'))
        frames.append((name,read_image(args.session/(name+'.png')),report['current_observation']))
    methods=('sift4','sift2','orb2')
    results=[]
    with args.output.open('x',encoding='utf-8') as stream:
        for repeat in range(3):
            batch=[]
            for method in methods[repeat:]+methods[:repeat]:
                run=run_pass(frames,profile,labels,method)
                batch.append(run)
                print(repeat+1,method,round(run['median_ms'],1),round(run['p95_ms'],1),
                      run['extra_overlay_detections'],run['missed_overlay_detections'],flush=True)
            results.append(batch)
            stream.seek(0)
            json.dump(results,stream,ensure_ascii=False)
            stream.truncate()
            stream.flush()
    summary = args.output.with_name(args.output.stem+'_summary.json')
    summary.write_text(json.dumps(summarize_results(results),ensure_ascii=False,indent=2),
                       encoding='utf-8')


if __name__=='__main__':
    main()
