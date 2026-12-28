"""Short-lived visual references. Matches yield uncertain family candidates only.

Temporary effects can share features across cards. No match here confirms an ID,
slot, price, live rule, or legal action, and candidates never become references.
"""
import hashlib
import math
import cv2
import numpy as np


class LiveArtworkMemory:
    def __init__(self,ttl=8,max_references=16):
        self.ttl=ttl;self.max_references=max_references;self.references=[];self.source=None;self.clock=None
        self.sift=cv2.SIFT_create(nfeatures=800,contrastThreshold=.012)

    def begin(self,clock,source,phase):
        valid=type(clock) in (int,float) and math.isfinite(clock) and bool(source) and phase=='shopping'
        if not valid or source!=self.source or (self.clock is not None and clock<=self.clock):self.references=[]
        self.source=source;self.clock=clock if valid else None
        if not valid:return False
        self.references=[r for r in self.references if 0<=clock-r['clock']<=self.ttl]
        return True

    def features(self,crop):
        h,w=crop.shape[:2]
        x,y=round(w*.18),round(h*.20)
        art=crop[y:round(h*.64),x:round(w*.85)]
        if not art.size:return [],None,None,(x,y)
        gray=cv2.resize(cv2.cvtColor(art,cv2.COLOR_BGR2GRAY),None,fx=4,fy=4)
        points,desc=self.sift.detectAndCompute(gray,None)
        return points,desc,gray,(x,y)

    def remember(self,crop,row,evidence,area,frame_id,confirmed=False):
        if self.clock is None or not confirmed or not evidence:return
        # Shared illustrations cannot establish special rules. Do not amplify an
        # unverified special variant via a second, purely visual reference.
        if row.get('is_timewarped') or row.get('is_skin'):return
        anchor=evidence[0]
        if anchor.get('inliers',0)<12 or anchor.get('coverage',0)<.04:return
        points,desc,gray,_=self.features(crop)
        if desc is None or len(points)<16:return
        family=row['external_id']
        related=[r for r in self.references if r['area']==area and r['family_id']==family]
        if len(related)>=2:self.references=[r for r in self.references if r is not related[0]]
        self.references.append(dict(points=points,desc=desc,gray_shape=gray.shape,area=area,clock=self.clock,
            family_id=family,name=row['name'],kind=row['kind'],frame_id=frame_id,anchor=anchor,
            reference_sha256=hashlib.sha256(crop.tobytes()).hexdigest()))
        self.references=self.references[-self.max_references:]

    def match(self,crop,area):
        if self.clock is None:return None,[]
        points,desc,gray,(ox,oy)=self.features(crop)
        if desc is None:return None,[]
        by_family={}
        for ref in self.references:
            if ref['area']!=area:continue
            pairs=cv2.BFMatcher().knnMatch(ref['desc'],desc,k=2)
            good=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.7*b.distance]
            if len(good)<16:continue
            src=np.float32([ref['points'][m.queryIdx].pt for m in good]);dst=np.float32([points[m.trainIdx].pt for m in good])
            cv2.setRNGSeed(123)
            transform,mask=cv2.findHomography(src,dst,cv2.RANSAC,4)
            if transform is None or mask is None:continue
            count=int(mask.sum());selected=dst[mask.ravel().astype(bool)]
            coverage=float(cv2.contourArea(cv2.convexHull(selected)))/(gray.shape[0]*gray.shape[1]) if len(selected)>=3 else 0.
            if count<16 or count/len(good)<.6 or coverage<.12:continue
            # Same aspect/size slot crop: a wildly displaced match is not continuity.
            rh,rw=ref['gray_shape'];corners=np.float32([[0,0],[rw,0],[rw,rh],[0,rh]])
            projected=cv2.perspectiveTransform(corners[None],transform)[0]
            if not np.isfinite(projected).all() or np.max(np.abs(projected-corners))>60:continue
            low=selected.min(axis=0)/4;high=selected.max(axis=0)/4
            evidence=dict(family_id=ref['family_id'],name=ref['name'],kind=ref['kind'],inliers=count,
                matches=len(good),coverage=coverage,source='current_to_past_visual_match',
                reference_frame=ref['frame_id'],reference_age=self.clock-ref['clock'],
                reference_sha256=ref['reference_sha256'],catalog_anchor=ref['anchor'],
                matched_art_bbox=[ox+float(low[0]),oy+float(low[1]),float(high[0]-low[0]),float(high[1]-low[1])])
            old=by_family.get(ref['family_id'])
            if old is None or old['inliers']<count:by_family[ref['family_id']]=evidence
        evidence=sorted(by_family.values(),key=lambda r:r['inliers'],reverse=True)
        if not evidence:return None,[]
        if len(evidence)>1 and evidence[0]['inliers']-evidence[1]['inliers']<6:return None,evidence
        return evidence[0],evidence
