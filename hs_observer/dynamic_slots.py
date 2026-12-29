"""Dynamic, identity-free UI geometry. No screenshot hash or labelled positions.

Confirmation means repeated visual geometry, not legality or card identity.
Missing visibility invalidates confirmation immediately.
"""
import copy
from pathlib import Path
import cv2
import numpy as np
from .capture import read_image,crop_region
from .knowledge import fact,known,reconstruct
from .pixel_cache import PixelCache

ROOT=Path(__file__).resolve().parents[1]
CAP={'shop':8,'board':7,'hand':10}
CANON={'shop':(1059,242),'board':(1059,249),'hand':(1059,150)}


def overlap(a,b):
    ax,ay,aw,ah=a;bx,by,bw,bh=b
    intersection=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
    return intersection/(aw*ah+bw*bh-intersection) if intersection else 0.


def components(mask):
    n,labels,stats,_=cv2.connectedComponentsWithStats(mask)
    return [tuple(map(int,s)) for s in stats[1:]]


def shop_positions(image):
    # Tier badges are positional anchors for BOTH minions and tavern spells.
    hsv=cv2.cvtColor(image[300:348,420:1480],cv2.COLOR_BGR2HSV)
    mask=cv2.inRange(hsv,(125,70,55),(175,255,255))
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    anchors=[]
    for x,y,w,h,area in components(mask):
        if 20<=w<=60 and 25<=h<=48 and area>200:
            anchors.append(float(420+x+w/2))
    anchors=sorted(anchors)
    anchors=[x for i,x in enumerate(anchors) if i==0 or x-anchors[i-1]>45]
    n=len(anchors)
    if not 1<=n<=8:return dict(boxes=[],complete=False,reason='Brak jednoznacznego rzedu odznak',signals=anchors)
    expected=np.array([960+(i-(n-1)/2)*140 for i in range(n)])
    error=float(np.max(np.abs(np.array(anchors)-expected)))
    complete=error<=18
    signal=BoardSignal(image)
    outside=[signal.score(x,407) for x in (anchors[0]-140,anchors[-1]+140) if 470<=x<=1450]
    if outside and max(outside)>.32:complete=False
    return dict(boxes=[[x-65,304,130,190] for x in anchors],complete=complete,
                reason='Odznaki i zwarty wycentrowany rzad' if complete else 'Odznaki z lukami, przesunieciem lub animacja',
                signals=dict(centers=anchors,layout_error=error,outside_body_scores=outside))


class BoardSignal:
    def __init__(self,image):
        gray=cv2.GaussianBlur(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),(3,3),0)
        self.gx=cv2.Sobel(gray,cv2.CV_32F,1,0);self.gy=cv2.Sobel(gray,cv2.CV_32F,0,1)
        self.hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
        self.theta=np.linspace(0,2*np.pi,96,endpoint=False)
        self.cache={}

    def score(self,x,y=589):
        key=(x,y)
        if key in self.cache:return self.cache[key]
        t=self.theta;best=0.
        for rx in (52,57,62,67,74):
            for ry in (70,77,84,92,100):
                xx=np.round(x+rx*np.cos(t)).astype(int);yy=np.round(y+ry*np.sin(t)).astype(int)
                dx=self.gx[yy,xx];dy=self.gy[yy,xx]
                nx=np.cos(t)/rx;ny=np.sin(t)/ry
                aligned=np.abs(dx*nx+dy*ny)/(np.hypot(dx,dy)*np.hypot(nx,ny)+1e-6)
                good=(np.hypot(dx,dy)>70)&(aligned>.65)
                score=float(good.mean()*.5+min(good[np.abs(np.cos(t))>.75].mean(),good[np.abs(np.sin(t))>.75].mean())*.5)
                best=max(best,score)
        self.cache[key]=best
        return best

    def empty_background(self):
        patch=self.hsv[530:660,460:1460]
        wood=cv2.inRange(patch,(8,60,65),(28,230,255))>0
        return float(wood.mean())>.97


def board_positions(image):
    signal=BoardSignal(image);layouts=[]
    for n in range(1,8):
        for shift in (-8,0,8):
            centers=[960+(i-(n-1)/2)*140+shift for i in range(n)]
            scores=[signal.score(x) for x in centers]
            layouts.append(dict(count=n,centers=centers,scores=scores,quality=sum(s-.26 for s in scores)))
    layouts.sort(key=lambda l:l['quality'],reverse=True)
    best=layouts[0]
    runner=next(l for l in layouts if l['count']!=best['count'])
    margin=best['quality']-runner['quality']
    if best['quality']<.12 and signal.empty_background():
        return dict(boxes=[],complete=True,reason='Widoczne tlo drewna i brak owalnych ramek',signals=dict(background=True))
    complete=min(best['scores'])>=.255 and margin>=.18 and best['quality']>.15
    # A weak hypothesis is visible, never used as evidence of empty slots.
    boxes=[[x-65,503,130,180] for x,s in zip(best['centers'],best['scores']) if s>=.255]
    return dict(boxes=boxes,complete=complete,reason='Owalne ramki i jednoznaczny uklad rzedu' if complete else 'Niepelne ramki lub niejednoznaczna liczba jednostek',
                signals=dict(count_hypothesis=best['count'],scores=best['scores'],margin=margin))


def correlation(a,b,mask):
    a=a[mask].astype(float);b=b[mask].astype(float)
    if len(a)<100 or np.std(a)<2 or np.std(b)<2:return 0.
    return float(np.corrcoef(a,b)[0,1])


def hand_positions(image,empty_reference):
    if empty_reference is None:
        return dict(boxes=[],complete=False,reason='missing_hand_reference',signals={})
    # Background comparison supplies positive coverage evidence, not card IDs.
    # A merged fan/zoomed card remains incomplete instead of inventing a count.
    x0,y0,w,h=520,925,680,155
    a=cv2.cvtColor(image[y0:y0+h,x0:x0+w],cv2.COLOR_BGR2GRAY).astype(float)
    b=cv2.cvtColor(empty_reference[y0:y0+h,x0:x0+w],cv2.COLOR_BGR2GRAY).astype(float)
    # Robust contrast/brightness normalization tolerates changed lighting.
    aq=np.percentile(a,[25,50,75]);bq=np.percentile(b,[25,50,75])
    scale=(bq[2]-bq[0])/max(1,aq[2]-aq[0]);adjusted=(a-aq[1])*scale+bq[1]
    changed=np.abs(adjusted-b)>27
    am=a[20:]-a[20:].mean(axis=0);bm=b[20:]-b[20:].mean(axis=0)
    column_correlation=(am*bm).mean(axis=0)/(am.std(axis=0)*bm.std(axis=0)+1e-6)
    # A linear lighting change of a background column is not a card.
    changed[:,column_correlation>.90]=False
    columns=(changed[20:].mean(axis=0)>.35).astype(np.uint8)*255
    columns=cv2.morphologyEx(columns[None,:],cv2.MORPH_CLOSE,np.ones((1,15),np.uint8))[0]
    runs=[];start=None
    for i,on in enumerate(list(columns>0)+[False]):
        if on and start is None:start=i
        elif not on and start is not None:
            if i-start>=35:runs.append((start,i))
            start=None
    boxes=[];mask=np.ones(a.shape,bool)
    for left,right in runs:
        if 60<=right-left<=170:
            # Actual foreground extent, with a small observed-border margin.
            left=max(0,left-5);right=min(w,right+5)
            boxes.append([x0+left,930,right-left,150])
            mask[:,max(0,left-15):min(w,right+15)]=False
    background=correlation(a,b,mask)
    bands = []
    for left, right in zip(range(0,w,85), range(85,w+1,85)):
        residual = mask[:,left:right]
        score = correlation(a[:,left:right], b[:,left:right], residual)
        has_foreground = any(max(left,start) < min(right,end) for start,end in runs)
        bands.append(dict(client_x=[x0+left,x0+right],
                          state='foreground_candidate' if has_foreground else
                          'background_candidate' if score>=.90 else 'unknown',
                          background_correlation=score))
    full=background>=.90 and len(boxes)==len(runs) and len(boxes)<=10
    if boxes:
        full=full and all(75<=box[2]<=160 and 535<box[0] and box[0]+box[2]<1185 for box in boxes)
    return dict(boxes=boxes,complete=full,reason='Oddzielne obrysy i widoczne tlo reki' if full else 'Nakladanie kart, podglad lub niepotwierdzone pokrycie reki',
                signals=dict(foreground_runs=runs,background_correlation=background,
                             hand_coverage_bands=bands))


class DynamicSlots:
    def __init__(self,empty_background=None):
        path=Path(empty_background) if empty_background is not None else ROOT/'vision_data/hearthstone_screen.png'
        self.empty_reference=read_image(path) if empty_background is not None or path.is_file() else None
        self.previous={};self.phase=None
        self.geometry_cache=PixelCache(12)

    def detect(self, frame):
        image=cv2.resize(frame,(1920,1080),interpolation=cv2.INTER_AREA)
        # Full-width bands cover all samples, including the blur and Sobel halo.
        # The returned geometry is detached before applying current occlusions.
        return dict(
            shop=self.geometry_cache.read(image[296:512], ('shop',), lambda: shop_positions(image)),
            board=self.geometry_cache.read(image[485:694], ('board',), lambda: board_positions(image)),
            hand=self.geometry_cache.read(image[925:1080,520:1200], ('hand',),
                                          lambda: hand_positions(image,self.empty_reference)))

    def update(self,frame,knowledge,profile,occlusions=(),unassigned_cards=False,*,detections=None,
               offline_hand_art=None, possible_occlusions=()):
        result=copy.deepcopy(knowledge)
        phase=knowledge.get('phase',{});phase_value=phase.get('value') if known(phase) else None
        if phase_value!=self.phase:self.previous={}
        self.phase=phase_value
        if phase_value!='shopping' or abs(frame.shape[1]/frame.shape[0]-16/9)>.03:
            self.previous={}
            for area in CAP:
                zone=result.get('zones',{}).get(area,{})
                zone.pop('geometry_candidate',None)
                zone['count']=fact(reason='Brak aktualnego potwierdzenia geometrii')
                zone['complete']=fact(reason='Brak aktualnego potwierdzenia pokrycia')
                zone['slot_states']=[dict(index=i,occupied=fact()) for i in range(CAP[area])]
                for card in zone.get('cards',[]):
                    card['slot']=fact(reason='Pozycja niepotwierdzona w aktualnej fazie')
                    if card.get('present',{}).get('source')=='dynamic_geometry':
                        card['present']=fact(True,'uncertain',reason='Brak aktualnego dowodu obecnosci')
            return result,dict(method='dynamic_geometry',applied=False,reason='Brak potwierdzonej fazy zakupow lub proporcji 16:9',areas={})
        detections=self.detect(frame) if detections is None else copy.deepcopy(detections)
        report=dict(method='dynamic_geometry',applied=True,areas={},requires_exact_pixels=False)
        blank=dict(fields={},phase=dict(value=None,status='unknown'),**{a:dict(candidates=[]) for a in CAP})
        for area,detection in detections.items():
            # A recognized preview may cover a zone, but cannot occupy its slots.
            rx,ry,rw,rh=profile['regions'][area]
            covering=[b for b in occlusions if overlap(b,[rx,ry,rw,rh])>0]
            if covering:
                detection['complete']=False
                detection['reason']='Powiekszony podglad zaslania strefe; indeks i liczba kart niepotwierdzone'
                detection['signals']=dict(geometry=detection['signals'],preview_occlusions=covering)
            if area=='hand' and unassigned_cards:
                detection['complete']=False
                detection['reason']='Karta poza slotami; liczba kart w rece w trakcie interakcji niepotwierdzona'
            boxes=detection['boxes'];prior=self.previous.get(area)
            stable=bool(prior and prior['complete'] and detection['complete'] and len(prior['boxes'])==len(boxes)
                and all(np.max(np.abs(np.array(a)-np.array(b)))<=12 for a,b in zip(prior['boxes'],boxes)))
            streak=prior['streak']+1 if stable else 1
            confirmed=detection['complete'] and streak>=2
            self.previous[area]=dict(boxes=boxes,complete=detection['complete'],streak=streak)
            zone=result['zones'][area];old=zone.get('cards',[]);cards=[]
            rx,ry,rw,rh=profile['regions'][area];cw,ch=CANON[area]
            canonical_boxes=[[(b[0]-rx)*cw/rw,(b[1]-ry)*ch/rh,b[2]*cw/rw,b[3]*ch/rh] for b in boxes]
            valid_boxes=[min(b[:2])>=0 and b[0]+b[2]<=cw+.1 and b[1]+b[3]<=ch+.1 for b in canonical_boxes]
            confirmed=confirmed and all(valid_boxes)
            coverage = None
            if area == 'hand' and offline_hand_art is not None and not confirmed:
                signals = detection['signals']
                bands = signals.get('hand_coverage_bands', [])
                coverage = dict(status='unknown', reason='hand_full_region_not_verified')
                region = [rx,ry,rw,rh]
                if any(overlap(box, region) > 0 for box in possible_occlusions):
                    coverage['reason'] = 'hand_possible_occlusion'
                elif (detection['complete'] and all(valid_boxes) and len(bands) == 8
                      and all(band['state'] != 'unknown' for band in bands)):
                    if not boxes and all(band['state'] == 'background_candidate' for band in bands):
                        confirmed = True
                        coverage = dict(status='confirmed', reason='whole_hand_matches_empty_reference')
                    elif len(boxes) == 1:
                        x,y,w,h = boxes[0]
                        image = cv2.resize(frame, (1920,1080), interpolation=cv2.INTER_AREA)
                        match, evidence = offline_hand_art(image[y:y+h,x:x+w])
                        if match and evidence:
                            confirmed = True
                            coverage = dict(status='confirmed', reason='isolated_card_and_complete_hand_background',
                                            artwork=evidence[0])
                        else:
                            coverage['reason'] = 'hand_single_foreground_not_corroborated_as_one_card'
                    else:
                        coverage['reason'] = 'hand_multiple_cards_need_stable_count'
            for index,canonical in enumerate(canonical_boxes):
                if not valid_boxes[index]:continue
                matches=sorted([(overlap(canonical,c['bbox']),c) for c in old if 'bbox' in c],key=lambda p:p[0],reverse=True)
                if matches and matches[0][0]>.45:card=copy.deepcopy(matches[0][1])
                else:
                    temporary=copy.deepcopy(blank);temporary[area]=dict(candidates=[dict(bbox=canonical)])
                    card=reconstruct(temporary)['zones'][area]['cards'][0]
                evidence=[dict(method='dynamic_geometry',consecutive=streak,reason=detection['reason'])]
                card['bbox']=canonical
                card['visual_order']=fact(index,'confirmed',source='dynamic_geometry',reason='Kolejnosc wykrytych obiektow')
                status='confirmed' if confirmed else 'uncertain'
                card['present']=fact(True,status,source='dynamic_geometry',evidence=evidence)
                card['slot']=fact(index,status,source='dynamic_geometry',evidence=evidence)
                # Do not infer identity, golden variant, costs or hidden effects.
                cards.append(card)
            # Never retain unseen cards as current confirmed geometry.
            zone['cards']=cards
            zone['geometry_candidate']=dict(complete=bool(detection['complete'] and all(valid_boxes)),
                source='current_dynamic_geometry',signals=detection['signals'])
            if coverage is not None:
                zone['geometry_candidate']['single_frame_coverage'] = coverage
            zone['visible_count']=fact(len(cards),'confirmed' if confirmed else 'uncertain',source='dynamic_geometry',reason='Liczba wykrytych kandydatow; nie dowod pustej strefy')
            zone['count']=fact(len(cards),'confirmed',source='dynamic_geometry') if confirmed else fact(reason='Niepotwierdzone pelne pokrycie')
            zone['complete']=fact(True,'confirmed',source='dynamic_geometry') if confirmed else fact(reason='Oczekiwanie na stabilny kompletny uklad')
            zone['slot_states']=[dict(index=i,occupied=fact(i<len(cards),'confirmed',source='dynamic_geometry') if confirmed
                else fact(reason='Brak dowodu zajetosci lub pustego slotu')) for i in range(CAP[area])]
            report['areas'][area]=dict(visible=len(cards),confirmed_slots=len(cards) if confirmed else 0,
                confirmed_empty=CAP[area]-len(cards) if confirmed else 0,complete=confirmed,
                consecutive=streak,reason=detection['reason'],signals=detection['signals'])
        return result,report
