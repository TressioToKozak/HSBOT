"""Physical-aspect hand artwork verification using existing local assets only.

Generic global candidates seed a higher-detail geometric check; no names or
pixel hashes are used to choose a card. A minion's golden variant stays unknown.
"""
import copy
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
import taverngym
from hsbg_catalog.core import DEFAULT_STORE,latest_snapshot
from .capture import read_image
from .knowledge import fact,known
from .pixel_cache import PixelCache


class HandCardVerifier:
    def __init__(self,matcher,store=DEFAULT_STORE):
        self.matcher=matcher;self.previous=None;self.streak=0;self.cache={};self.store=Path(store);self.slot_history={}
        snapshot=latest_snapshot(store)
        self.snapshot=str(snapshot)
        catalog=json.loads((snapshot/'catalog.json').read_text(encoding='utf-8')) if snapshot else {'cards': []}
        if snapshot is None:
            self.matcher=None
        self.rows={r['hsbg_id']:r for r in catalog['cards'] if r['variant']=='normal'}
        self.has_gold={r['hsbg_id'] for r in catalog['cards'] if r['variant']=='golden'}
        assets=json.loads((snapshot/'assets.json').read_text(encoding='utf-8')) if snapshot else []
        self.assets={a['key']:a for a in assets if a['role']=='render' and a['status']=='ok'}
        self.sift=cv2.SIFT_create(nfeatures=1500,contrastThreshold=.012)
        from .live_artwork_memory import LiveArtworkMemory
        self.live_references=LiveArtworkMemory();self.frame_context=None
        self.tier_history={};self.tier_source=None
        self.artwork_cache = PixelCache(64)
        self.detail_cache = PixelCache(64)
        self.detail_features = PixelCache(12)

    def _reference(self,row):
        if row['key'] not in self.cache:
            asset=self.assets.get(row['key'])
            if not asset:return None
            path=self.store/asset['path']
            if hashlib.sha256(path.read_bytes()).hexdigest()!=asset['sha256']:raise ValueError('Uszkodzona grafika referencyjna')
            image=read_image(path);h,w=image.shape[:2]
            art=image[round(h*.119):round(h*.491),round(w*.166):round(w*.86)]
            points,desc=self.sift.detectAndCompute(cv2.cvtColor(art,cv2.COLOR_BGR2GRAY),None)
            self.cache[row['key']]=(points,desc,asset['sha256'])
        return self.cache[row['key']]

    def recognize(self,crop,candidate_ids=(),observed_tier=None):
        if self.matcher is None:return None,[]
        ids=tuple(sorted({card_id for card_id in candidate_ids if card_id in self.rows}))
        tier=observed_tier['value'] if known(observed_tier) and not observed_tier.get('retained_from_memory') else None
        tier=tier if type(tier) is int and 1<=tier<=6 else None
        return self.artwork_cache.read(crop, (ids,tier), lambda: self._recognize(crop,ids,tier))

    def _recognize(self,crop,candidate_ids,tier):
        art=crop[:round(crop.shape[0]*.64)]
        # Only exact crops reuse matching. Temporal confirmation is computed separately.
        ids=set(candidate_ids)
        for query in (crop,art):
            initial=self.matcher.identify(query)
            if not isinstance(initial,dict):continue
            if initial.get('hsbg_id'):ids.add(initial['hsbg_id'])
            ids.update(x['hsbg_id'] for x in initial.get('alternatives',[]) if x.get('hsbg_id'))
        if tier is not None:
            # Retrieval hints only. Matching a name fragment never establishes ID.
            words={self.rows[i]['name'].casefold().split()[-1] for i in ids if i in self.rows and self.rows[i]['name'].split()}
            hints=[i for i,row in self.rows.items() if row.get('tier')==tier and row['kind'] in ('minion','spell','tavern_spell')
                   and row['name'].casefold().split() and row['name'].casefold().split()[-1] in words]
            ids.update(sorted(hints)[:32])
        if not any(i in self.rows and (tier is None or self.rows[i].get('tier') in (None,tier))
                   for i in ids):
            return None,[]
        gray=cv2.cvtColor(art,cv2.COLOR_BGR2GRAY)
        return self.detail_cache.read(gray, (tuple(sorted(ids)),tier),
                                      lambda: self._match_detail(gray,ids,tier))

    def _match_detail(self, gray, ids, tier):
        def extract():
            enlarged=cv2.resize(gray,None,fx=4,fy=4)
            points, descriptors=self.sift.detectAndCompute(enlarged,None)
            return np.float32([p.pt for p in points]), descriptors
        points,dq=self.detail_features.read(gray, (), extract)
        evidence=[]
        if dq is None:return None,evidence
        for card_id in sorted(ids):
            row=self.rows.get(card_id)
            if row is None:continue
            if tier is not None and row.get('tier') is not None and row['tier']!=tier:continue
            reference=self._reference(row)
            if reference is None:continue
            kr,dr,sha=reference
            if dr is None:continue
            pairs=cv2.BFMatcher().knnMatch(dr,dq,k=2)
            matches=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.75*b.distance]
            if len(matches)<4:continue
            src=np.float32([kr[m.queryIdx].pt for m in matches]);dst=np.float32([points[m.trainIdx] for m in matches])
            cv2.setRNGSeed(123)
            transform,mask=cv2.findHomography(src,dst,cv2.RANSAC,5)
            if transform is None or mask is None:continue
            inliers=int(mask.sum());selected=dst[mask.ravel().astype(bool)]
            if not len(selected):continue
            coverage=float(cv2.contourArea(cv2.convexHull(selected)))/(16*gray.shape[0]*gray.shape[1]) if len(selected)>=3 else 0.
            low=selected.min(axis=0)/4;high=selected.max(axis=0)/4
            evidence.append(dict(hsbg_id=card_id,name=row['name'],inliers=inliers,matches=len(matches),coverage=coverage,render_sha256=sha,
                catalog_tier=row.get('tier'),observed_tier=tier,
                matched_art_bbox=[float(low[0]),float(low[1]),float(high[0]-low[0]),float(high[1]-low[1])]))
        evidence.sort(key=lambda e:e['inliers'],reverse=True)
        if not evidence:return None,evidence
        best=evidence[0];runner=evidence[1]['inliers'] if len(evidence)>1 else 0
        if best['inliers']<12 or best['inliers']-runner<6 or best['coverage']<.04 or best['inliers']/best['matches']<.5:
            return None,evidence
        return self.rows[best['hsbg_id']],evidence

    def update_all(self,frame,knowledge,profile,areas=('hand','shop','board'),frame_context=None):
        result=copy.deepcopy(knowledge);reports=[];seen=set()
        self.frame_context=frame_context
        context=frame_context or {}
        self.live_references.begin(context.get('clock'),context.get('source'),
            knowledge.get('phase',{}).get('value') if known(knowledge.get('phase',{})) else None)
        if frame_context and self.tier_source is not None and self.tier_source!=context.get('source'):self.slot_history={}
        if self.live_references.clock is None or self.tier_source!=context.get('source'):self.tier_history={}
        self.tier_source=context.get('source')
        for area in areas:
            for card in result.get('zones',{}).get(area,{}).get('cards',[]):
                zone=result['zones'][area]
                candidate=(area=='hand' and zone.get('geometry_candidate',{}).get('complete') is True
                           and len(zone.get('cards',[]))==1 and card.get('slot',{}).get('value')==0
                           and card.get('present',{}).get('value') is True)
                if not known(card.get('slot',{})) and not candidate:continue
                slot=card['slot']['value'];key=(area,slot);seen.add(key)
                self.previous,self.streak=self.slot_history.get(key,(None,0))
                _,report=self._update_slot(frame,result,profile,slot,area,candidate)
                self.slot_history[key]=(self.previous,self.streak);reports.append(report)
        self.slot_history={k:v for k,v in self.slot_history.items() if k in seen}
        self.tier_history={k:v for k,v in self.tier_history.items() if k in seen}
        self.frame_context=None
        return result,reports

    def update(self,frame,knowledge,profile,hand_slot=0,area='hand',allow_geometry_candidate=False):
        return self._update_slot(frame,copy.deepcopy(knowledge),profile,hand_slot,area,allow_geometry_candidate)

    def _update_slot(self,frame,result,profile,hand_slot,area,allow_geometry_candidate):
        report=dict(slot=hand_slot,area=area,status='unknown',evidence=[],global_client_version='unknown')
        phase=result.get('phase',{})
        cards=result.get('zones',{}).get(area,{}).get('cards',[])
        selected=[c for c in cards if (known(c.get('slot',{})) or allow_geometry_candidate) and c.get('slot',{}).get('value')==hand_slot
                  and (known(c.get('present',{})) or allow_geometry_candidate) and c.get('present',{}).get('value') is True]
        if not known(phase) or phase['value']!='shopping' or len(selected)!=1:
            self.previous=None;self.streak=0;report['reason']=f'Brak potwierdzonej karty {area}[{hand_slot}]';return result,report
        card=selected[0]
        source='physical_'+area+'_artwork_multiframe'
        # Withdraw this recognizer's old facts before reading current pixels.
        for name in ('name','family','kind','identity','catalog_cost','unplayable'):
            if card.get(name,{}).get('source') in (source,'temporal_artwork_candidate','identified_card_printed_unplayable','cached_bg_catalog'):
                card[name]=fact(reason='Potrzebny biezacy dowod rozpoznania')
        card.pop('card_rules_report',None)
        image=frame if frame.shape[:2]==(1080,1920) else cv2.resize(frame,(1920,1080))
        rx,ry,rw,rh=profile['regions'][area]
        canonical_height={'hand':150,'shop':242,'board':249}[area]
        x,y,w,h=card['bbox'];x=round(rx+x*rw/1059);y=round(ry+y*rh/canonical_height);w=round(w*rw/1059);h=round(h*rh/canonical_height)
        crop=image[y:y+h,x:x+w]
        if crop.size==0:
            self.previous=None;self.streak=0;report['reason']='Pusty wycinek';return result,report
        if area=='shop' and self.frame_context and self.live_references.clock is not None:
            from .shop_tier import read_shop_tier
            rect=[round(x+w/2)-22,y-6,44,52]
            reading=read_shop_tier(image,rect)
            n=reading.get('value');key=(area,hand_slot);old=self.tier_history.get(key)
            stable=bool(old and old['value']==n and max(abs(a-b) for a,b in zip(old['bbox'],(x,y,w,h)))<=12)
            streak=old['streak']+1 if stable else 1
            if n is not None:
                self.tier_history[key]=dict(value=n,bbox=(x,y,w,h),streak=streak)
                card['tier']=fact(n,'confirmed' if streak>=2 else 'uncertain',source='current_shop_tier',
                    evidence=[dict(components=reading['evidence'],bbox=rect,consecutive=streak)])
            else:
                self.tier_history.pop(key,None);card['tier']=fact(reason='Brak biezacych gwiazdek obiektu')
        elif card.get('tier',{}).get('source')=='current_shop_tier':card['tier']=fact(reason='Brak aktualnego kontekstu klatki')
        tier=card.get('tier',{})
        report['visible_tier']=copy.deepcopy(tier)
        guarded_tier=tier if area=='shop' and tier.get('source')=='current_shop_tier' else {}
        row,evidence=self.recognize(crop,observed_tier=guarded_tier) if known(guarded_tier) else self.recognize(crop)
        if row is not None and row['kind'] not in ('minion','spell','tavern_spell'):row=None
        report['evidence']=evidence
        if row is None:
            temporal,temporal_evidence=self.live_references.match(crop,area) if area=='shop' and self.frame_context else (None,[])
            if temporal and known(guarded_tier) and temporal.get('catalog_anchor',{}).get('catalog_tier') not in (None,guarded_tier['value']):temporal=None
            if temporal:
                temporal=dict(temporal,current_frame=(self.frame_context or {}).get('frame_id'))
                for key in ('name','kind'):
                    card[key]=fact(temporal[key],'uncertain',source='temporal_artwork_candidate',evidence=[temporal])
                card['family']=fact(temporal['family_id'],'uncertain',source='temporal_artwork_candidate',evidence=[temporal])
                card['identity']=fact(reason='Temporalna hipoteza rodziny; wariant i dokladne ID niepotwierdzone')
                report.update(status='uncertain',name=temporal['name'],family_id=temporal['family_id'],kind=temporal['kind'],
                    evidence=[temporal],recognition_source='temporal_artwork_candidate',
                    reason='Biezacy wzor podobny do wczesniej rozpoznanej karty; hipoteza nie potwierdza legalnosci')
            self.previous=None;self.streak=0
            if temporal is None:report['reason']='Brak wystarczajacego dopasowania ilustracji'
            return result,report
        if allow_geometry_candidate and evidence and evidence[0].get('inliers',0)>=12 and evidence[0].get('coverage',0)>=.04:
            proof=dict(geometry='complete_current_hand',artwork=evidence[0])
            card['slot']=fact(hand_slot,'confirmed',source='current_geometry_and_card_art',evidence=[proof])
            card['present']=fact(True,'confirmed',source='current_geometry_and_card_art',evidence=[proof])
            zone=result['zones'][area]
            zone['count']=fact(1,'confirmed',source='current_geometry_and_card_art',evidence=[proof])
            zone['complete']=fact(True,'confirmed',source='current_geometry_and_card_art',evidence=[proof])
            zone['slot_states']=[dict(index=i,occupied=fact(i==0,'confirmed',source='current_geometry_and_card_art',evidence=[proof])) for i in range(10)]
            report['position_snapshot_confirmed']=True
        self.streak=self.streak+1 if self.previous==row['hsbg_id'] else 1;self.previous=row['hsbg_id']
        status='confirmed' if self.streak>=2 else 'uncertain'
        if area=='shop' and self.frame_context:self.live_references.remember(crop,row,evidence,area,self.frame_context.get('frame_id'),confirmed=status=='confirmed')
        evidence=evidence[:3]
        card['name']=fact(row['name'],status,source=source,evidence=evidence)
        card['family']=fact(row['external_id'],status,source=source,evidence=evidence)
        card['kind']=fact(row['kind'],status,source=source,evidence=evidence)
        if row['hsbg_id'] not in self.has_gold:
            card['identity']=fact(row['external_id'],status,source=source,evidence=evidence)
        else:
            card['identity']=fact(reason='Rodzina rozpoznana, wariant normalny/zloty niepotwierdzony')
        if card.get('unplayable',{}).get('source')=='identified_card_printed_unplayable':card.pop('unplayable')
        # No default golden variant, countdown, generic hand lock or live cost.
        card['catalog_cost']=fact(row['cost'],status,source='cached_bg_catalog') if row['cost'] is not None else fact()
        native=row.get('simulator',{})
        runtime_id=taverngym.card_info(native['embedding_index'])[0] if native.get('runtime_index_verified') else None
        unplayable='unplayable' in row['text'].casefold()
        if unplayable:
            card['unplayable']=fact(True,status,source='identified_card_printed_unplayable',reason='Regula niegrywalnosci karty; nie mylic z licznikiem zablokowania',evidence=evidence)
        report.update(status=status,name=row['name'],hsbg_id=row['hsbg_id'],family_id=row['external_id'],kind=row['kind'],
            exact_variant_known=row['hsbg_id'] not in self.has_gold,consecutive=self.streak,
            catalog_cost=row['cost'],live_payable_cost=None,
            cost_scope='Koszt katalogowy, nie potwierdzona cena legalnego zagrania',remaining_turns=None,
            casting_targets=[] if unplayable else None,
            unplayable=unplayable,catalog_text=row['text'],runtime_id=runtime_id,
            runtime_id_agrees=runtime_id==row['external_id'],snapshot=self.snapshot,
            rules_scope='Cached card rule; global client build and live modifiers are not inferred',
            reason='Wieloklatkowe dopasowanie ilustracji do lokalnej grafiki; wariant stronnikow pozostaje nieznany')
        card['card_rules_report']=copy.deepcopy(report)
        return result,report
