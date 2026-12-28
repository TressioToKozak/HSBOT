"""Pixel-bound visual slot reviews. Never transfer proof to a similar frame."""
import copy
import hashlib
import json
from pathlib import Path
import numpy as np
from .capture import read_image
from .knowledge import fact,reconstruct

ROOT=Path(__file__).resolve().parents[1]
CAPACITIES={'shop':8,'board':7,'hand':10}
SIZES={'shop':(1059,242),'board':(1059,249),'hand':(1059,150)}


def digest(frame):
    return hashlib.sha256(np.ascontiguousarray(frame).tobytes()).hexdigest()


def overlap(a,b):
    ax,ay,aw,ah=a;bx,by,bw,bh=b
    intersection=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
    return intersection/(aw*ah+bw*bh-intersection) if intersection else 0.


class SlotReviews:
    def __init__(self,path):
        self.reviews={}
        payload=json.loads(Path(path).read_text(encoding='utf-8'))
        if payload.get('schema_version')!=1:raise ValueError('Nieznany schemat review slotow')
        for item in payload['frames']:
            image=read_image(ROOT/item['image'])
            self.reviews[digest(image)]=item

    def apply(self,frame,knowledge):
        result=copy.deepcopy(knowledge)
        item=self.reviews.get(digest(frame))
        if item is None:return result,dict(applied=False,reason='Brak review dla dokladnych pikseli; sloty nie sa potwierdzane przez podobienstwo')
        blank=dict(fields={},phase=dict(value=None,status='unknown'))
        for area in CAPACITIES:blank[area]=dict(candidates=[])
        evidence=dict(frame_sha256=digest(frame),review_image=item['image'],method='manual_visible_slot_review')
        source='exact_pixel_slot_review'
        changed={}
        for area,review in item['areas'].items():
            if type(review.get('complete')) is not bool:raise ValueError('Pokrycie strefy wymaga jawnej wartosci bool')
            cw,ch=SIZES[area];boxes=review['boxes'];capacity=CAPACITIES[area]
            if len(boxes)>capacity:raise ValueError('Review przekracza pojemnosc strefy')
            if any(len(b)!=4 or not all(type(v) in (int,float) and np.isfinite(v) for v in b)
                   or min(b[:2])<0 or min(b[2:])<=0 or b[0]+b[2]>cw or b[1]+b[3]>ch for b in boxes):
                raise ValueError('Nieprawidlowy bbox review')
            if any(overlap(a,b)>.4 for i,a in enumerate(boxes) for b in boxes[i+1:]):raise ValueError('Nakladajace sie sloty review')
            old=result['zones'][area].get('cards',[]);cards=[]
            for index,box in enumerate(boxes):
                candidates=sorted([(overlap(box,c['bbox']),c) for c in old if 'bbox' in c],key=lambda x:x[0],reverse=True)
                if candidates and candidates[0][0]>.45:
                    card=copy.deepcopy(candidates[0][1])
                else:
                    temporary=copy.deepcopy(blank);temporary[area]=dict(candidates=[dict(bbox=box)])
                    card=reconstruct(temporary)['zones'][area]['cards'][0]
                card['bbox']=box
                card['visual_order']=fact(index,'confirmed',source=source,evidence=[evidence])
                card['present']=fact(True,'confirmed',source=source,evidence=[evidence])
                card['slot']=fact(index,'confirmed' if review['complete'] else 'uncertain',source=source,
                    reason='Pelny widoczny rzad' if review['complete'] else 'Kolejnosc widocznych kart; pelna reka niepotwierdzona',evidence=[evidence])
                if area=='board':card['kind']=fact('minion','confirmed',source=source,evidence=[evidence])
                cards.append(card)
            zone=result['zones'][area];zone['cards']=cards
            zone['visible_count']=fact(len(cards),'confirmed',source=source,evidence=[evidence])
            if review['complete']:
                zone['count']=fact(len(cards),'confirmed',source=source,evidence=[evidence])
                zone['complete']=fact(True,'confirmed',source=source,evidence=[evidence])
            changed[area]=dict(visible=len(cards),complete=review['complete'],confirmed_slots=len(cards) if review['complete'] else 0)
        result['slot_review']=evidence
        return result,dict(applied=True,areas=changed,source=source,
            reason='Potwierdzono tylko widoczne sloty dokladnej klatki; identyfikatory i modyfikatory bez zmian')
