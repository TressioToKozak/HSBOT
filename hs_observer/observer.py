import json
from pathlib import Path

import cv2
import numpy as np
import pytesseract

from .capture import crop_region, read_image
from .recognition import NumberReader, unknown

ROOT = Path(__file__).resolve().parents[1]


def phase_from_words(words):
    phases = {"hero_selection": ('choose your hero','wybierz bohatera'),
              "combat": ('combat','walka'),
              "game_over": ('victory','defeat','zwycięstwo','porażka')}
    hits=[phase for phase,keys in phases.items() if any(k in words for k in keys)]
    return hits[0] if len(hits)==1 else None


def strict_match(image, references, max_error=2, min_margin=5):
    """Near-identical reference only; scores are distances, not probabilities."""
    if not references:
        return unknown("Brak wzorcow")
    gray = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (160, 64)).astype(np.float32)
    errors = {}
    for label, ref in references:
        ref = cv2.resize(cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY), (160, 64)).astype(np.float32)
        error = float(np.abs(gray-ref).mean())
        errors[label] = min(errors.get(label, float('inf')), error)
    order = sorted(errors, key=errors.get)
    best = order[0]
    margin = errors[order[1]]-errors[best] if len(order)>1 else float('inf')
    if errors[best] > max_error or margin < min_margin:
        result = unknown("Obraz poza scislym zakresem wzorcow")
    else:
        result = dict(value=best, status="observed", reason="Niemal identyczny wzorzec; bez gwarancji dla nowych animacji")
    result['evidence'] = [dict(label=k, mean_absolute_error=v) for k,v in errors.items()]
    return result


def card_candidates(image, reader, area='board', read_stats=True):
    """Heuristic cyan outlines only. A candidate is NOT a confirmed card/slot."""
    image=cv2.resize(image,(1059,{'shop':242,'board':249,'hand':150}[area]))
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (80,90,100), (110,255,255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9,9),np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes=[]
    for contour in contours:
        x,y,w,h = cv2.boundingRect(contour)
        if not (50 <= w <= (360 if area=='hand' else 200) and (50 if area=='hand' else 90) <= h <= 240):
            continue
        boxes.append((x,y,w,h))
    method='Kontur koloru'
    if area=='shop':
        badges=cv2.inRange(hsv,(125,70,55),(175,255,255))
        badges[:30]=0
        badges[95:]=0
        badges=cv2.morphologyEx(badges,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
        contours,_=cv2.findContours(badges,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        anchors=[]
        for contour in contours:
            x,y,w,h=cv2.boundingRect(contour)
            if 20<=w<=55 and 25<=h<=65 and cv2.contourArea(contour)>200:
                center=x+w//2
                if 65<=center<=image.shape[1]-65: anchors.append((center-65,40,130,190))
        if anchors:
            boxes=anchors
            method='Odznaka obiektu sklepu (moze byc zakleciem)'
    result = []
    for x,y,w,h in boxes:
        card = image[y:y+h,x:x+w]
        attack = reader.read(card[int(h*.68):int(h*.96), :max(1,int(w*.38))], 999,reject_abbreviations=True) if read_stats else unknown('Szybki podglad: brak OCR statystyk')
        health = reader.read(card[int(h*.68):int(h*.96), int(w*.65):], 999,reject_abbreviations=True) if read_stats else unknown('Szybki podglad: brak OCR statystyk')
        cost=reader.read(card[:max(1,int(h*.40)),:max(1,int(w*.40))],100) if area=='shop' and read_stats else unknown('Brak odczytu kosztu')
        result.append(dict(bbox=[x,y,w,h], status="candidate", card_id=None,
                           attack=attack, health=health,cost=cost,
                           reason=method+"; niepotwierdzona tozsamosc i kolejnosc slotow"))
    return sorted(result, key=lambda c:c['bbox'][0])


class Observer:
    def __init__(self, profile=None, tesseract=None, catalog_store=None):
        self.profile = json.loads(Path(profile or Path(__file__).with_name('profile.json')).read_text(encoding='utf-8'))
        self.reader = NumberReader(tesseract)
        from .cards import CardReferences
        self.card_references=CardReferences(self.profile.get('card_references',[]))
        from hsbg_catalog.core import DEFAULT_STORE
        from hsbg_catalog.vision import ArtworkMatcher,latest_index
        index=latest_index(catalog_store or DEFAULT_STORE)
        self.artwork_matcher=ArtworkMatcher(index) if index else None
        self.references = []
        for ref in self.profile.get('visual_references', []):
            if not (ROOT/ref['image']).is_file():
                continue
            self.references.append((ref, crop_region(read_image(ROOT/ref['image']), ref['rect'])))
        self.gold_refs = []
        import re
        gold_paths=sorted((ROOT/'vision_data/gold_samples').glob('*.png')) if self.profile.get('use_gold_templates',True) else []
        for path in gold_paths:
            if re.fullmatch(r'\d+_\d+',path.stem):
                self.gold_refs.append((path.stem.replace('_','/'),read_image(path)))

    def analyze(self, frame, *, scene_confirmed=False, non_play=False):
        state = dict(schema_version=1, image_size=[frame.shape[1],frame.shape[0]],
                     fields={}, phase=unknown("Brak dowodu fazy"),
                     shop=unknown("Niepotwierdzony sklad sklepu"),
                     board=unknown("Niepotwierdzony sklad planszy"),
                     hand=unknown('Niepotwierdzony sklad reki'),hero=unknown('Nieznany bohater'),controls={},warnings=[])
        state['bg_catalog']=dict(scope='battlegrounds_only',artwork_index=str(self.artwork_matcher.path) if self.artwork_matcher else None,
                                 variant_and_live_stats_verified=False)
        if non_play:
            state['fields']={name:unknown('HUD outside shopping') for name in
                ('health','armor','gold','tavern','refresh_price','upgrade_price','freeze_price')}
            return state
        regions = self.profile['regions']
        crops = {}
        for name, rect in regions.items():
            try: crops[name] = crop_region(frame,rect,self.profile['reference_size'])
            except ValueError as exc: state['warnings'].append(str(exc))
        for name in ('gold','health','armor','tavern','refresh_price','upgrade_price'):
            state['fields'][name] = unknown("Brak regionu lub wzorca")
        names=[name for name in ('health','armor','gold','refresh_price','upgrade_price','freeze_price') if name in crops]
        def read_field(name):
            white=name in self.profile.get('white_hud',[])
            try:
                if white and name.endswith('_price') and self.profile.get('tight_control_digits'):
                    reading=self.reader.read_control(crops[name],100)
                else:reading=self.reader.read_white(crops[name],100,name=='gold') if white else self.reader.read(crops[name],100,name=='gold')
                if white:reading['source']='frame_hud_white_ocr'
                return reading
            except RuntimeError as error:return unknown('OCR pola niedostepny: '+str(error))
        from concurrent.futures import ThreadPoolExecutor
        workers=max(1,min(3,int(self.profile.get('ocr_workers',1))))
        if workers>1:
            with ThreadPoolExecutor(max_workers=workers) as pool:readings=list(pool.map(read_field,names))
        else:readings=[read_field(name) for name in names]
        for name,reading in zip(names,readings):
            if name=='gold':
                template = strict_match(crops[name],self.gold_refs) if self.profile.get('use_gold_templates',True) else unknown('Wzorce konkretnych pikseli wylaczone; tylko OCR')
                if template['value'] is not None:
                    value = [int(x) for x in template['value'].split('/')]
                    if reading['value'] is not None and reading['value'] != value:
                        reading = unknown("Konflikt OCR i wzorca")
                    else:
                        template['value'] = value
                        reading = template
            state['fields'][name] = reading
        for field in ('tavern','phase'):
            candidates = []
            for ref, image in self.references:
                if ref['field'] != field: continue
                try:
                    reading = strict_match(crop_region(frame,ref['rect'],self.profile['reference_size']),[(ref['value'],image)])
                    if reading['value'] is not None: candidates.append(reading)
                except ValueError: pass
            result = candidates[0] if len(candidates)==1 else unknown("Brak jednoznacznego wzorca")
            if field=='phase': state['phase']=result
            else: state['fields'][field]=result
        # Other phases require explicit words, not an inference from missing shop objects.
        if state['phase']['value'] is None and crops and not (
                scene_confirmed() if callable(scene_confirmed) else scene_confirmed):
            scaled = cv2.resize(frame,(960,540))
            try:
                data = pytesseract.image_to_data(scaled,config='--psm 11',
                                                 output_type=pytesseract.Output.DICT,timeout=4)
                words = ' '.join(t.casefold() for t,c in zip(data['text'],data['conf']) if float(c)>=70)
                phase=phase_from_words(words)
                if phase:
                    state['phase']=dict(value=phase,status='candidate',reason='Tekst OCR; wymaga potwierdzenia',evidence=[words])
            except RuntimeError as exc: state['warnings'].append(str(exc))
        if 'hero' in crops and self.artwork_matcher:
            hero=self.artwork_matcher.identify(crops['hero'])
            if hero.get('kind')=='hero': state['hero']['artwork_identity']=hero
            else: state['hero']['reason']='Brak jednoznacznego dopasowania portretu bohatera/skinow'
        for name,rect in self.profile.get('controls',{}).items():
            from .knowledge import fact
            try:
                crop=crop_region(frame,rect,self.profile['reference_size'])
                hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
                green=float((cv2.inRange(hsv,(35,120,140),(85,255,255))>0).mean())
                state['controls'][name]=dict(enabled=fact(green>.01,'uncertain',
                    reason='Heurystyka zielonego obrysu; nie potwierdza legalnosci',evidence=[dict(green_fraction=green)]))
            except ValueError: state['controls'][name]=dict(enabled=fact())
        for name in ('shop','board','hand'):
            state[name]['candidates'] = card_candidates(crops[name],self.reader,name,self.profile.get('read_card_stats',True)) if name in crops else []
            if name in crops:
                canonical=cv2.resize(crops[name],(1059,{'shop':242,'board':249,'hand':150}[name]))
                for candidate in state[name]['candidates']:
                    x,y,w,h=candidate['bbox']
                    candidate['identity']=self.card_references.identify(canonical[y:y+h,x:x+w])
                    candidate['card_id']=candidate['identity']['card_id']
                    if self.artwork_matcher and not self.profile.get('defer_card_identity',False):
                        candidate['artwork_identity']=self.artwork_matcher.identify(canonical[y:y+h,x:x+w])
                        # Artwork family != verified normal/golden card. Never promote to card_id.
                        candidate['family_hsbg_id']=candidate['artwork_identity'].get('hsbg_id')
        return state
