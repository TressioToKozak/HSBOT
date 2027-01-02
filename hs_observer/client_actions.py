"""Frame-bound, per-interaction UI contracts. No input transport or native mask.

Unknown rule evidence is kept unknown. A selectable object alone is not proof
that a sale, purchase or targeted play is legal.
"""
import copy
import hashlib
import cv2
import numpy as np
import pytesseract
from .knowledge import fact,known


def value(reading):return reading.get('value') if known(reading) else None


def control_outline(crop):
    mask=cv2.inRange(cv2.cvtColor(crop,cv2.COLOR_BGR2HSV),(35,150,200),(85,255,255))>0
    measurements=dict(green_fraction=float(mask.mean()),left=float(mask[:,:20].mean()),
        right=float(mask[:,-20:].mean()),bottom=float(mask[-22:,:].mean()))
    enabled=measurements['green_fraction']>.015 and measurements['left']>.015 and measurements['right']>.012 and measurements['bottom']>.025
    return enabled,measurements


def read_spell_price_badge(badge,reader):
    if not badge.size:return {}
    mask=cv2.inRange(cv2.cvtColor(badge,cv2.COLOR_BGR2HSV),(15,90,110),(45,255,255))
    stats=cv2.connectedComponentsWithStats(mask)[2][1:]
    circles=[s for s in stats if 15<=s[2]<=40 and 18<=s[3]<=45 and s[4]>=50 and s[0]<12]
    if len(circles)!=1:return {}
    x,y,w,h,_=map(int,circles[0])
    return reader.read_white(badge[y:y+h,x:x+w],maximum=20)


def contracts(state):
    """Pure checks; every result has its own blockers and explicit UI binding."""
    phase=value(state.get('phase',{}));fields=state.get('fields',{})
    token=state.get('client_evidence_frame')
    result=[]
    def add(action,name,target,checks,price=None,semantic=None):
        missing=[reason for passed,reason in checks if passed is not True]
        result.append(dict(action=action,name=name,status='unknown' if missing else 'confirmed',
            reason='; '.join(missing) if missing else 'Wszystkie warunki kontraktu UI potwierdzone w biezacej klatce',
            blockers=missing,target=target,price=price,frame_token=token,
            source='per_action_client_contract_v1',semantic=semantic or name,executable=False,
            version_scope='Only observed interaction; not full native rules or effect equivalence'))
    common=[(phase=='shopping','Niepotwierdzona faza zakupow'),
            (not bool(state.get('transient_card_candidates')),'Karta poza slotami; interakcja niezakonczona lub niepewna'),
            (value(state.get('client_ui',{}).get('unobstructed',{})) is True,'Brak dowodu braku modalu/zasloniecia'),
            (bool(token),'Brak biezacego powiazania z klatka')]
    gold=value(fields.get('gold',{}))
    if isinstance(gold,list):gold=gold[0] if gold else None
    for name,action in [('refresh',1),('upgrade',3),('freeze',2)]:
        control=state.get('controls',{}).get(name,{})
        price=value(fields.get(name+'_price',{}))
        enabled=control.get('enabled',{})
        button_common=[(phase=='shopping','Niepotwierdzona faza zakupow'),(bool(token),'Brak powiazania z klatka'),
            (not bool(state.get('transient_card_candidates')),'Karta poza slotami; interakcja niezakonczona lub niepewna'),
            (enabled.get('source') in ('current_button_outline_cost','calibrated_enabled_control_template','offline_contract_fixture'),
             'Brak bezposredniego kontraktu aktywnego przycisku')]
        checks=button_common+[(value(enabled) is True,'Niepotwierdzony aktywny przycisk '+name),
            (type(price) is int and price>=0,'Niepotwierdzony biezacy koszt '+name),
            (type(gold) is int and type(price) is int and gold>=price,'Niepotwierdzone wystarczajace zloto')]
        if name=='freeze':checks=checks[:-1]  # free toggle still requires confirmed price zero
        if name=='freeze':checks.append((price==0,'Zamrozenie wymaga potwierdzonej ceny zero'))
        add(action,name,dict(area='control:'+name),checks,price)
    zones=state.get('zones',{})
    board_count=value(zones.get('board',{}).get('count',{}))
    hand_count=value(zones.get('hand',{}).get('count',{}))
    for area in ('shop','board','hand'):
        for card in zones.get(area,{}).get('cards',[]):
            slot=value(card.get('slot',{}))
            if type(slot) is not int or not 0<=slot<{'shop':8,'board':7,'hand':10}[area]:continue
            kind=value(card.get('kind',{}))
            allowed=('minion','spell','tavern_spell') if area=='shop' else ('minion',)
            base=common+[(value(card.get('present',{})) is True,'Niepotwierdzona obecnosc obiektu'),
                         (kind in allowed,'Niepotwierdzony obslugiwany typ obiektu')]
            evidence=card.get('interaction',{})
            if area=='shop':
                price=value(card.get('cost',{}))
                add(8+slot,'buy',dict(area=area,slot=slot,bbox=card.get('bbox')),base+[
                    (value(evidence.get('buy_enabled',{})) is True,'Brak bezposredniego dowodu dostepnosci zakupu'),
                    (type(price) is int and price>=0 and card.get('cost',{}).get('source')!='cached_bg_catalog','Niepotwierdzona aktualna cena zakupu'),
                    (type(gold) is int and type(price) is int and gold>=price,'Niepotwierdzone wystarczajace zloto'),
                    (type(hand_count) is int and hand_count<10,'Niepotwierdzone miejsce w rece')],price)
            elif area=='board':
                add(16+slot,'sell',dict(area=area,slot=slot,bbox=card.get('bbox')),base+[
                    (value(evidence.get('sell_enabled',{})) is True,'Brak bezposredniego dowodu dopuszczalnosci sprzedazy; sam obrys nie wystarcza')])
            else:
                price=value(card.get('cost',{}))
                for position in range(8):
                    add(46+slot*8+position,'play',dict(area=area,slot=slot,position=position,bbox=card.get('bbox')),base+[
                        (value(evidence.get('play_enabled',{})) is True,'Brak potwierdzenia grywalnosci konkretnej karty'),
                        (value(evidence.get('requires_target',{})) is False,'Niepotwierdzone wymagania celu'),
                        (value(card.get('unplayable',{})) is False,'Niepotwierdzony brak zasady Unplayable'),
                        (value(card.get('locked',{}))==0,'Niepotwierdzony brak blokady'),
                        (type(price) is int and price>=0 and card.get('cost',{}).get('source')!='cached_bg_catalog','Niepotwierdzony aktualny koszt zagrania'),
                        (type(gold) is int and type(price) is int and gold>=price,'Niepotwierdzone zloto na zagranie'),
                        (type(board_count) is int and 0<=board_count<7 and position<=board_count,'Niepotwierdzone miejsce wstawienia')])
    choices=state.get('hero_selection',{})
    options=choices.get('options',[])
    complete=value(choices.get('complete',{})) is True
    available=[o for o in options if value(o.get('available',{})) is True]
    for index,option in enumerate(available):
        add(30+index,'select_hero',dict(area='hero_option',physical_slot=option['physical_slot'],
            bbox=option['bbox'],name=option.get('name'),identity=option.get('identity')),[(phase=='hero_selection','Niepotwierdzony ekran wyboru bohatera'),
            (complete,'Niepotwierdzona lista opcji i kolejnosc dostepnych wyborow'),(bool(token),'Brak powiazania z klatka')],
            semantic='SelectHeroOption_then_verify_accept_separately')
    selection=state.get('client_selection',{})
    for option in selection.get('options',[]):
        add(30+option['slot'],'choose_card',dict(area='choice_option',physical_slot=option['slot'],bbox=option['bbox'],identity=None),[
            (phase=='selection','Niepotwierdzony modal wyboru'),
            (value(selection.get('complete',{})) is True,'Niepotwierdzona pelna geometria trzech opcji'),
            (value(option.get('available',{})) is True,'Niepotwierdzony aktywny obrys opcji'),
            (bool(token),'Brak powiazania z biezaca klatka')],semantic='ChooseVisibleOption_card_identity_unknown')
    add(0,'wait',dict(area='none'),[(phase in ('shopping','combat'),'Brak potwierdzonej fazy pozwalajacej czekac')],semantic='NoInputNotNativeEndTurn')
    return result


def current_contract(state,action):
    token=state.get('client_evidence_frame')
    if not token:return None
    matches=[r for r in contracts(state) if r['action']==action]
    return matches[0] if len(matches)==1 else None


def shop_frost(image, state):
    """Only score a complete, unoccluded row in the normalized client image."""
    geometry = state.get('zones', {}).get('shop', {}).get('geometry_candidate', {})
    signals = geometry.get('signals')
    centers = signals.get('centers', []) if isinstance(signals, dict) else []
    if (geometry.get('complete') is not True or not 3 <= len(centers) <= 8
            or state.get('transient_card_candidates') or state.get('shop_overlay_candidates')):
        return None, []
    edges = []
    for center in centers:
        if not 70 <= center <= image.shape[1]-70:
            return None, []
        body = image[350:435, int(center)-70:int(center)+70]
        for strip in (body[:, :22], body[:, -22:]):
            b, g, r = cv2.split(strip)
            light = strip.max(axis=2)
            edges.append(dict(ice=float(((b>224) & (g>194) & (r<225)).mean()),
                              white=float((strip.min(axis=2)>200).mean()),
                              dark=float((light<140).mean()), contrast=float(light.std())))
    # Every card must have the same appearance on BOTH sides. A cyan
    # outline, one blue artwork or a missing template is not enough.
    if all(e['ice']>.26 and e['white']>.04 for e in edges):
        return True, edges
    if all(e['ice']<.04 and e['dark']>.055 and e['contrast']>18 for e in edges):
        return False, edges
    return None, edges


class ClientActionObserver:
    def __init__(self,reader=None,matcher=None):
        from .scene_reader import SceneReader
        self.scene_reader = SceneReader()
        from .pixel_cache import PixelCache
        self.hero_text_cache = PixelCache(32)
        self.reader=reader;self.matcher=matcher;self.previous={};self.hero_options=[];self.last_selection=None
        self.option_art={};self.sift=cv2.SIFT_create(nfeatures=1000,contrastThreshold=.012)

    def phase(self,frame,scene):
        self.phase_result=self.scene_reader.read(frame,scene)
        self.phase_evidence=self.phase_result['evidence']
        return self.phase_result['value']

    def legacy_phase(self,frame,scene):
        self.phase_evidence=None
        if scene is not None:return scene
        from .dynamic_slots import shop_positions
        image=cv2.resize(frame,(1920,1080))
        title=pytesseract.image_to_string(image[110:165,785:1145],lang='pol',config='--psm 7',timeout=4).casefold()
        if 'wybierz' in title and 'bohater' in title:
            visible=[]
            for x in (322,666,1010,1354):
                plate=cv2.cvtColor(image[572:666,x+10:x+260],cv2.COLOR_BGR2GRAY)
                visible.append(float(plate.mean())>40 and float(plate.std())>20)
            if all(visible):
                self.phase_evidence=dict(hero_title=title,four_visible_option_plates=True)
                return 'hero_selection'
        text=pytesseract.image_to_string(image[460:530,1480:1615],lang='pol',config='--psm 7',timeout=4).casefold()
        green=cv2.inRange(cv2.cvtColor(image[104:248,1198:1279],cv2.COLOR_BGR2HSV),(35,150,200),(85,255,255))
        if 'sek' in text and (green>0).mean()>.02 and shop_positions(image)['boxes']:
            self.phase_evidence=dict(timer_text=text,active_control_outline=True,shop_badges=True)
            return 'shopping'
        return None

    def stable(self,key,signature):
        old=self.previous.get(key);n=old[1]+1 if old and old[0]==signature else 1
        self.previous[key]=(signature,n)
        return n>=2

    def accept_button(self,image,profile=None):
        import re
        rect=[891,810,155,90];x,y,w,h=rect;crop=image[y:y+h,x:x+w]
        try:
            text=self.hero_text_cache.read(crop,(pytesseract.pytesseract.tesseract_cmd,'accept','pol'),lambda:
                pytesseract.image_to_string(cv2.resize(crop,None,fx=3,fy=3),lang='pol',config='--psm 7',timeout=4).casefold().strip())
        except RuntimeError:
            self.previous.pop('accept_label',None)
            self.previous.pop('accept_verified_style',None)
            return fact(reason='Accept OCR unavailable'),fact(reason='Accept label unavailable')
        hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
        gray_fraction=float((hsv[:,:,1]<55).mean())
        gold_fraction=float((cv2.inRange(hsv,(15,90,110),(45,255,255))>0).mean())
        label=any(len(word)==8 and sum(a!=b for a,b in zip(word,'akceptuj'))<=1 for word in re.findall('[a-z]+',text))
        appearance = 'gray' if gray_fraction>.75 and gold_fraction<.05 else 'gold' if gold_fraction>.18 else None
        if not label or appearance != 'gold':
            self.previous.pop('accept_verified_style',None)
        if label and appearance:
            stable=self.stable('accept_label',appearance)
        else:
            self.previous.pop('accept_label',None)
            stable=False
        evidence=[dict(text=text,gray_fraction=gray_fraction,gold_fraction=gold_fraction)]
        bbox=fact(rect,'confirmed' if stable else 'uncertain',source='accept_label_geometry',evidence=evidence) if label else fact()
        if label and stable and gray_fraction>.75 and gold_fraction<.05:
            enabled=fact(False,'confirmed',source='observed_gray_accept_button',evidence=evidence,
                         reason='Widoczna szara wersja przycisku; brak potwierdzonego zatwierdzenia')
        elif label and gold_fraction>.18:
            # Positive styles must come from a reviewed active button capture.
            from .observer import ROOT, strict_match
            from .capture import reference_crop
            references=[]
            for item in (profile or {}).get('hero_accept_references', []):
                if item.get('reviewed_active') is not True:
                    continue
                try:
                    patch=reference_crop(ROOT/item['image'],rect,(1920,1080))
                except (KeyError,OSError,ValueError):
                    continue
                references.append((True,patch))
            hit=strict_match(crop,references,max_error=2)
            if hit.get('value') is True:
                if self.stable('accept_verified_style',True):
                    return fact(True,'confirmed',source='reviewed_active_accept',
                                evidence=evidence+hit['evidence']),bbox
            else:
                self.previous.pop('accept_verified_style',None)
            enabled=fact(True,'uncertain',source='uncalibrated_gold_accept_candidate',evidence=evidence,
                         reason='Barwny kandydat; brak rzeczywistych pozytywnych klatek do walidacji')
        else:enabled=fact(reason='Brak potwierdzonego stylu aktywnego przycisku',evidence=evidence)
        return enabled,bbox

    def selected_hero(self, image, profile, options, enabled):
        """Match a reviewed selected row including its highlight and alternatives."""
        from .capture import reference_crop
        from .observer import ROOT, strict_match
        hits = {}
        if value(enabled) is True:
            for ref in profile.get('hero_accept_references', []):
                slot = ref.get('selected_slot')
                marker = ref.get('selection_marker_xywh')
                if (ref.get('reviewed_active') is not True or type(slot) is not int or not 0 <= slot < 4
                        or not isinstance(marker, list) or len(marker) != 4
                        or any(type(n) is not int for n in marker)):
                    continue
                dx,dy,w,h = marker
                if min(dx,dy) < 0 or min(w,h) < 8 or dx+w > 280 or dy+h > 360:
                    continue
                # A reviewed border marker is compared against both the selected
                # and unselected appearances from the same reference screenshot.
                if dx >= 20 and dy >= 20 and dx+w <= 260 and dy+h <= 340:
                    continue
                try:
                    refs = [(i == slot, reference_crop(ROOT/ref['image'], [x+dx,320+dy,w,h], (1920,1080)))
                            for i,x in enumerate((322,666,1010,1354))]
                except (KeyError, OSError, ValueError):
                    continue
                labels = []
                for i,x in enumerate((322,666,1010,1354)):
                    patch = image[320+dy:320+dy+h,x+dx:x+dx+w]
                    hit = strict_match(patch, refs, max_error=2)
                    labels.append(hit.get('value'))
                if labels.count(True) == 1 and labels.count(False) == 3:
                    hits[labels.index(True)] = labels
        if len(hits) == 1:
            slot,labels = next(iter(hits.items()))
            if any(o['physical_slot'] == slot and value(o['available']) is True for o in options):
                stable = self.stable('reviewed_selected_slot', slot)
                return fact(slot, 'confirmed' if stable else 'uncertain', source='reviewed_selected_row',
                            evidence=[dict(selected_markers=labels)])
        self.previous.pop('reviewed_selected_slot', None)
        return fact(reason='No reviewed selected row matches the current available portraits')

    def update(self,frame,state,profile, *, offline_spell_art=None):
        result=copy.deepcopy(state);image=cv2.resize(frame,(1920,1080))
        result['client_evidence_frame']=hashlib.sha256(frame.tobytes()).hexdigest()
        if abs(frame.shape[1]/frame.shape[0]-16/9)>.03:
            self.previous={};self.option_art={};self.last_selection=None
            result['client_evidence_frame']=None;result.pop('hero_selection',None)
            return result,dict(actions=contracts(result),confirmed_types=[],hero_selection=None,
                reason='Nieobslugiwane proporcje okna; brak potwierdzonych kontraktow')
        for control in result.get('controls',{}).values():
            if control.get('enabled',{}).get('source')=='current_button_outline_cost':
                control['enabled']=fact(reason='Potrzebny nowy dowod aktywnego przycisku')
        phase=value(result.get('phase',{}));result['client_ui']={}
        result.setdefault('fields',{}).pop('frozen',None)
        result.pop('hero_choice_verification',None)
        if phase!='selection':result.pop('client_selection',None)
        if phase!='hero_selection':result.pop('hero_selection',None)
        if self.previous.get('_phase')!=phase:
            self.previous={};self.previous['_phase']=phase
            if phase=='hero_selection':self.option_art={};self.last_selection=None
        if phase=='hero_selection':
            options=[]
            for slot,x in enumerate((322,666,1010,1354)):
                box=[x,320,280,360];plate=image[572:666,x+10:x+260]
                hsv=cv2.cvtColor(plate,cv2.COLOR_BGR2HSV)
                purple=float((cv2.inRange(hsv,(125,85,45),(170,255,255))>0).mean())
                # Positive unlocked plate evidence; no inference from a missing lock.
                lock=image[495:561,x+102:x+165]
                dark=float((cv2.cvtColor(lock,cv2.COLOR_BGR2HSV)[:,:,1]<55).mean())
                gray_lock=cv2.cvtColor(lock,cv2.COLOR_BGR2GRAY)
                visible_lock=40<float(gray_lock.mean())<200 and float(gray_lock.std())>15
                available=True if purple>.24 and dark<.72 else False if purple<.08 and dark>.72 and visible_lock else None
                stable=self.stable('hero'+str(slot),(available,))
                try:
                    text=self.hero_text_cache.read(plate,(pytesseract.pytesseract.tesseract_cmd,'plate','pol'),lambda:
                        pytesseract.image_to_string(plate,lang='pol',config='--psm 6',timeout=4).strip())
                except RuntimeError:
                    text=''
                identity={}
                if self.matcher is not None:
                    candidate=self.matcher.identify(image[330:570,x+30:x+235])
                    if isinstance(candidate,dict) and candidate.get('kind')=='hero':identity=candidate
                portrait_token = hashlib.sha256(image[330:570,x+30:x+235].tobytes()).hexdigest()
                options.append(dict(physical_slot=slot,bbox=box,portrait_token=portrait_token,name=fact(text,'uncertain') if text else fact(),
                    identity=fact(identity.get('card_id'),'uncertain') if identity.get('card_id') else fact(),
                    family=fact(identity.get('family_external_id'),'uncertain') if identity.get('family_external_id') else fact(),
                    available=fact(available,'confirmed' if stable else 'uncertain',source='positive_hero_plate_and_lock_region',
                        evidence=[dict(purple_fraction=purple,lock_gray_fraction=dark)]) if available is not None else fact()))
            complete=all(known(o['available']) for o in options)
            accept_enabled,accept_bbox=self.accept_button(image,profile)
            result['hero_selection']=dict(options=options,complete=fact(True,'confirmed') if complete else fact(),
                accept_enabled=accept_enabled,accept_bbox=accept_bbox,
                selected_option=self.selected_hero(image,profile,options,accept_enabled))
            self.last_selection=copy.deepcopy(result)
            for option in options:
                if value(option['available']) is True:
                    x=option['bbox'][0]
                    keypoints,descriptors=self.sift.detectAndCompute(cv2.cvtColor(image[330:570,x+30:x+235],cv2.COLOR_BGR2GRAY),None)
                    self.option_art[option['physical_slot']]=(keypoints,descriptors)
        elif phase=='selection':
            from .choice_slots import choice_slots
            options=choice_slots(image)
            # Position continuity is not an assertion of card identity.
            prior=self.previous.get('choice_geometry')
            from .dynamic_slots import overlap
            # A glow changes edge width; the safe interior and ordering must persist.
            stable=bool(prior and len(prior)==len(options)==3 and all(
                overlap(a['bbox'],b['bbox'])>=.85 and
                abs((a['bbox'][0]+a['bbox'][2]/2)-(b['bbox'][0]+b['bbox'][2]/2))<=20
                for a,b in zip(prior,options)))
            self.previous['choice_geometry']=copy.deepcopy(options)
            for option in options:option['available']=fact(True,'confirmed' if stable else 'uncertain',source='three_choice_green_sides',evidence=[dict(left=option['left_support'],right=option['right_support'])])
            result['client_selection']=dict(options=options,complete=fact(True,'confirmed') if stable else fact())
            result.setdefault('zones',{})['choice']=dict(count=fact(3,'confirmed') if stable else fact(),
                complete=fact(True,'confirmed') if stable else fact(),cards=[dict(slot=fact(o['slot'],'confirmed' if stable else 'uncertain'),
                    present=fact(True,'confirmed' if stable else 'uncertain'),identity=fact(reason='Nie zidentyfikowano karty wyboru'),
                    bbox=o['bbox']) for o in options])
        elif phase=='shopping':
            frost, edges = shop_frost(image, result)
            key = 'shop_frost'
            if frost is None:
                self.previous.pop(key, None)
                result['fields']['frozen'] = fact(reason='Niejednoznaczne krawedzie sklepu', evidence=edges)
            else:
                token = result['client_evidence_frame']
                previous = self.previous.get(key)
                signature = (frost, len(edges))
                consistent = previous and previous[0] == signature
                stable = consistent and (previous[1] != token or previous[2])
                self.previous[key] = (signature, token, bool(stable))
                result['fields']['frozen'] = fact(frost, 'confirmed' if stable else 'uncertain',
                    source='shop_edges_multiframe', evidence=edges)
            # Only exact multi-anchor scene evidence currently supplies shopping.
            # It does not prove that no transparent modal covers another region.
            result['client_ui']['unobstructed']=fact(reason='Sam HUD/faza nie dowodzi braku modalu')
            for name in ('refresh','upgrade','freeze'):
                rect=profile['regions'].get(name+'_price',[1220,111,37,40] if name=='freeze' else None)
                if rect and self.reader is not None:
                    x,y,w,h=rect
                    prior=result.get('fields',{}).get(name+'_price',{})
                    if 'konflikt' in prior.get('reason','').casefold():
                        self.previous.pop(name+'_cost',None);continue
                    reuse=prior.get('source') in ('frame_hud_white_ocr','calibrated_button_cost_template') and not prior.get('retained_from_memory')
                    if reuse:reading=prior
                    elif profile.get('tight_control_digits'):reading=self.reader.read_control(image[y:y+h,x:x+w],maximum=20)
                    else:reading=self.reader.read_white(image[y:y+h,x:x+w],maximum=20)
                    if isinstance(reading,dict) and reading.get('value') is not None:
                        n=reading['value'];stable=self.stable(name+'_cost',n)
                        result['fields'][name+'_price']=fact(n,'confirmed' if stable else 'uncertain',source='current_control_cost_ocr',evidence=reading.get('evidence',[]))
                    else:
                        self.previous.pop(name+'_cost',None)
                        if result.get('fields',{}).get(name+'_price',{}).get('source')=='current_control_cost_ocr':
                            result['fields'][name+'_price']=fact(reason='Biezacy koszt niewidoczny')
            for name,rect in profile.get('controls',{}).items():
                x,y,w,h=rect;crop=image[y:y+h,x:x+w]
                outlined,measurements=control_outline(crop)
                if outlined and self.stable('button_'+name,True):
                    result.setdefault('controls',{})[name]=dict(enabled=fact(True,'confirmed',source='current_button_outline_cost',
                        evidence=[measurements],reason='Aktywny obrys z lewej, prawej i od dolu w dwoch obserwacjach; koszt sprawdzany osobno'))
                elif not outlined:self.previous.pop('button_'+name,None)
            # Printed shop spell prices are live UI facts, never catalog costs.
            if self.reader is not None:
                rx,ry,rw,rh=profile['regions']['shop']
                shop = result.get('zones', {}).get('shop', {})
                for card in shop.get('cards', []):
                    if card.get('cost',{}).get('source')=='visible_shop_price_badge':card['cost']=fact(reason='Potrzebny biezacy odczyt ceny')
                    regular = value(card.get('kind',{})) in ('spell','tavern_spell') and known(card.get('slot',{}))
                    candidate = (offline_spell_art is not None and not result.get('transient_card_candidates')
                                 and shop.get('geometry_candidate', {}).get('complete') is True
                                 and card.get('present', {}).get('value') is True
                                 and type(card.get('slot', {}).get('value')) is int
                                 and known(card.get('visual_order'))
                                 and card['visual_order']['value'] == card['slot']['value']
                                 and value(card.get('kind', {})) in (None, 'spell', 'tavern_spell'))
                    if not regular and not candidate:
                        continue
                    x,y,w,h=card['bbox'];x=round(rx+x*rw/1059);y=round(ry+y*rh/242)
                    badge=image[y+25:y+80,x:x+38]
                    reading=read_spell_price_badge(badge,self.reader)
                    key='shop_price_'+str(card['slot']['value'])
                    if isinstance(reading,dict) and type(reading.get('value')) is int:
                        n=reading['value']
                        if candidate and reading.get('status') == 'observed':
                            width, height = round(w*rw/1059), round(h*rh/242)
                            matched, evidence = offline_spell_art(image[y:y+height, x:x+width])
                            if matched and matched['kind'] in ('spell', 'tavern_spell') and evidence:
                                proof = [dict(roi=[x,y,width,height], price_roi=[x,y+25,38,55],
                                              artwork=evidence[0], price_ocr=reading.get('evidence', []))]
                                source = 'current_shop_geometry_spell_art_and_price_badge'
                                card['slot'] = fact(card['slot']['value'], 'confirmed', source=source, evidence=proof)
                                card['present'] = fact(True, 'confirmed', source=source, evidence=proof)
                                card['kind'] = fact(matched['kind'], 'confirmed', source=source, evidence=proof)
                                card['cost'] = fact(n, 'confirmed', source='visible_shop_price_badge', evidence=proof)
                                continue
                        if not regular:
                            continue
                        stable=self.stable(key,(value(card.get('identity',{})),n))
                        card['cost']=fact(n,'confirmed' if stable else 'uncertain',source='visible_shop_price_badge',evidence=reading.get('evidence',[]))
                    else:self.previous.pop(key,None)
        if self.last_selection and phase=='shopping':
            result['hero_choice_verification']=verify_hero_accept(self.last_selection,result)
            # Observe which offered portrait actually appears in the player HUD.
            # This confirms the observed choice, never that a proposal was executed.
            x,y,w,h=profile['regions']['hero'];portrait=image[y:y+h,x:x+w]
            kp,desc=self.sift.detectAndCompute(cv2.cvtColor(portrait,cv2.COLOR_BGR2GRAY),None)
            matches=[]
            if desc is not None:
                for slot,(ref_kp,ref_desc) in self.option_art.items():
                    if ref_desc is None:continue
                    pairs=cv2.BFMatcher().knnMatch(ref_desc,desc,k=2)
                    good=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.75*b.distance]
                    if len(good)<4:continue
                    cv2.setRNGSeed(123)
                    _,mask=cv2.findHomography(np.float32([ref_kp[m.queryIdx].pt for m in good]),
                        np.float32([kp[m.trainIdx].pt for m in good]),cv2.RANSAC,5)
                    n=int(mask.sum()) if mask is not None else 0
                    matches.append(dict(physical_slot=slot,inliers=n,matches=len(good)))
            matches.sort(key=lambda m:m['inliers'],reverse=True)
            if matches and matches[0]['inliers']>=12 and matches[0]['inliers']/matches[0]['matches']>=.5 and matches[0]['inliers']-(matches[1]['inliers'] if len(matches)>1 else 0)>=6:
                slot=matches[0]['physical_slot'];stable=self.stable('hero_after_choice',slot)
                result['hero_choice_verification']=dict(status='confirmed' if stable else 'uncertain',physical_slot=slot,
                    source='offered_portrait_to_player_hud_multiframe',evidence=matches,
                    reason='Wybrany portret zaobserwowany w HUD; nie jest to dowod wykonania propozycji modelu',
                    exact_card_id_verified=False,accept_input_verified=False)
                result.setdefault('hero',{})['selected_physical_option']=fact(slot,'confirmed' if stable else 'uncertain',
                    source='offered_portrait_to_player_hud_multiframe',evidence=matches)
            else:self.previous.pop('hero_after_choice',None)
        if phase in ('lobby','game_over'):
            self.last_selection=None;self.option_art={}
        report=dict(actions=contracts(result),hero_selection=result.get('hero_selection'),
            client_selection=result.get('client_selection'),
            hero_choice_verification=result.get('hero_choice_verification'),
            source='current_frame_client_contracts',client_version=result.get('client_version'))
        report['confirmed_types']=sorted({r['name'] for r in report['actions'] if r['status']=='confirmed' and r['action']!=0})
        return result,report


def verify_hero_accept(before,after):
    selection=before.get('hero_selection',{})
    chosen=value(selection.get('selected_option',{}))
    options=selection.get('options',[])
    option=next((o for o in options if o['physical_slot']==chosen),None)
    if option is None:return dict(status='unknown',reason='Brak zaobserwowanej zaznaczonej opcji')
    expected=value(option.get('identity',{}));actual=value(after.get('hero',{}).get('identity',{}))
    if value(after.get('phase',{}))=='shopping' and expected and actual==expected:
        return dict(status='confirmed',hero=actual,reason='Wybrana opcja i aktualny bohater zgodni po przejsciu do zakupow')
    return dict(status='unknown',reason='Przejscie fazy bez zgodnej tozsamosci bohatera nie potwierdza wyboru')


def verify_effect(before,after,action,*,ui_contract=None):
    """Correlated observed effects; a changed screenshot alone proves nothing."""
    if 30<=action<46:
        contract=current_contract(before,action)
        if contract and contract.get('name')=='choose_card':
            return dict(status='unknown',reason='Zamkniecie modalu lub portret bohatera nie dowodzi, ktora nierozpoznana karte wybrano')
        visual=after.get('hero_choice_verification',{})
        if contract and contract['status']=='confirmed' and value(after.get('phase',{}))=='shopping' and visual.get('status')=='confirmed' and visual.get('physical_slot')==contract['target']['physical_slot']:
            return dict(status='confirmed',reason='Proponowany dostepny portret zaobserwowany w HUD',scope='observed_choice_not_input_execution')
        if contract and contract.get('name') == 'select_hero':
            return dict(status='unknown',reason='Brak potwierdzenia wybranego portretu w HUD')
        return verify_hero_accept(before,after)
    def freeze_changed():
        a,b = (s.get('fields',{}).get('frozen',{}) for s in (before,after))
        if a.get('source') == 'shop_edges_multiframe':
            if (b.get('source') != a['source'] or not a.get('evidence')
                    or len(a['evidence']) != len(b.get('evidence',[]))):
                return False
        return type(value(a)) is bool and type(value(b)) is bool and value(a)!=value(b)
    def scalar(state,name):
        n=value(state.get('fields',{}).get(name,{}))
        return n[0] if isinstance(n,list) and n else n
    def count(state,area):return value(state.get('zones',{}).get(area,{}).get('count',{}))
    def changed(area,delta):
        a,b=count(before,area),count(after,area)
        return type(a) is int and type(b) is int and b==a+delta
    contract=ui_contract if ui_contract is not None else current_contract(before,action)
    if not contract or contract['status']!='confirmed':return dict(status='unknown',reason='Brak potwierdzonego kontraktu przed ruchem')
    if ui_contract is not None and (contract.get('action') != action
            or contract.get('frame_token') != before.get('client_evidence_frame')):
        return dict(status='unknown',reason='Kontrakt skutku nie jest powiazany z obserwacja zrodlowa')
    if action!=0:
        if value(after.get('phase',{}))!='shopping':return dict(status='unknown',reason='Zmiana fazy nie jest dowodem skutku aktywnego ruchu')
        turn0,turn1=scalar(before,'turn'),scalar(after,'turn')
        if turn0 is not None and turn1 is not None and turn0!=turn1:
            return dict(status='unknown',reason='Przejscie do innej tury: brak dowodu skutku w tej samej turze')
    a,b=scalar(before,'gold'),scalar(after,'gold');price=contract['price']
    spent=type(a) is int and type(b) is int and type(price) is int and a-b==price
    verified=False
    def transferred(source,destination=None,slot=0):
        from collections import Counter
        def identities(state,area):
            zone=state.get('zones',{}).get(area,{})
            cards=zone.get('cards',[]);ids=[value(c.get('identity',{})) for c in cards]
            if value(zone.get('complete',{})) is not True or count(state,area)!=len(cards) or any(x is None for x in ids):return None
            return Counter(ids)
        matches=[c for c in before.get('zones',{}).get(source,{}).get('cards',[]) if value(c.get('slot',{}))==slot]
        selected=value(matches[0].get('identity',{})) if len(matches)==1 else None
        a0,a1=identities(before,source),identities(after,source)
        if selected is None or a0 is None or a1 is None or a0[selected]-a1[selected]!=1:return False
        if destination is None:return True
        b0,b1=identities(before,destination),identities(after,destination)
        return b0 is not None and b1 is not None and b1[selected]-b0[selected]==1
    if ui_contract is not None:
        slot = contract['target']['slot']
        expected = contract['expected_effect']
        if expected == 'shop_to_hand':
            verified = spent and changed('hand',1) and changed('shop',-1) and transferred('shop','hand',slot)
        elif expected == 'board_to_tavern':
            verified = type(a) is int and type(b) is int and b>a and changed('board',-1) and transferred('board',slot=slot)
        elif expected == 'hand_to_board':
            board = after.get('zones', {}).get('board', {}).get('cards', [])
            source = before.get('zones', {}).get('hand', {}).get('cards', [])
            identity = next((value(card.get('identity', {})) for card in source if value(card.get('slot', {})) == slot), None)
            at_position = any(value(card.get('slot', {})) == contract['target']['position']
                              and value(card.get('identity', {})) == identity for card in board)
            verified = spent and changed('hand',-1) and changed('board',1) and transferred('hand','board',slot) and at_position
        elif expected == 'frozen_toggle':
            verified=freeze_changed()
    elif action==0:verified=value(after.get('phase',{})) in ('combat','game_over')
    elif 8<=action<16:verified=spent and changed('hand',1) and changed('shop',-1) and transferred('shop','hand',action-8)
    elif 16<=action<23:verified=type(a) is int and type(b) is int and b>a and changed('board',-1) and transferred('board',slot=action-16)
    elif 46<=action<126:verified=changed('hand',-1) and changed('board',1) and transferred('hand','board',(action-46)//8)
    elif action==3:
        tier0,tier1=scalar(before,'tavern'),scalar(after,'tavern')
        verified=spent and type(tier0) is int and type(tier1) is int and tier1==tier0+1
    elif action==2:
        verified=freeze_changed()
    elif action==1:
        def ids(state):
            zone=state.get('zones',{}).get('shop',{})
            readings=[value(c.get('identity',{})) for c in zone.get('cards',[])]
            return readings if value(zone.get('complete',{})) is True and readings and all(readings) else None
        ids0,ids1=ids(before),ids(after)
        verified=spent and ids0 is not None and ids1 is not None and ids0!=ids1
    return dict(status='confirmed' if verified else 'unknown',reason='Zgodny widoczny skutek' if verified else 'Brak pelnego dowodu skutku; nie ponawiaj wejscia')
