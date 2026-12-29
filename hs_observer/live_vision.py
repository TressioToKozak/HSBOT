"""Calibrated live HUD and UI evidence. No inferred simulator counters."""
import cv2
from .capture import crop_region,read_image
from .observer import strict_match,ROOT
from .knowledge import fact


def tier_reading(frame,profile):
    patch=crop_region(frame,profile['regions']['tavern'],profile['reference_size'])
    patch=cv2.resize(patch,(53,53))
    mask=cv2.inRange(cv2.cvtColor(patch,cv2.COLOR_BGR2HSV),(18,120,145),(38,255,255))
    n,labels,stats,_=cv2.connectedComponentsWithStats(mask)
    stars=[list(map(int,s)) for s in stats[1:] if 7<=s[2]<=21 and 7<=s[3]<=21 and 35<=s[4]<=180]
    if not 1<=len(stars)<=6: return dict(value=None,status='unknown',reason='Niejednoznaczne gwiazdki karczmy',evidence=stars)
    return dict(value=len(stars),status='candidate',reason='Liczba oddzielnych gwiazdek skalibrowanej odznaki; wymaga kolejnej klatki',evidence=stars)


def enrich(raw,frame,profile,scene):
    if scene not in ('shopping','combat'): return raw
    raw['phase']=dict(value=scene,status='observed',reason='Dwa zgodne statyczne regiony wzorca sceny')
    if scene=='combat':
        for name in ('gold','tavern','refresh_price','upgrade_price','freeze_price'):
            raw['fields'][name]=dict(value=None,status='unknown',reason='Pole nie jest wiarygodne podczas walki')
        raw['shop']=dict(candidates=[],value=None,status='unknown',reason='Gorny rzad to przeciwnik, nie sklep')
        raw['controls']={}
        return raw
    if profile.get('tier_components'): raw['fields']['tavern']=tier_reading(frame,profile)
    for ref in profile.get('enabled_control_references',[]):
        if not (ROOT/ref['image']).is_file():
            raw.setdefault('missing_references',[]).append(ref['image'])
            continue
        image=read_image(ROOT/ref['image'])
        match=strict_match(crop_region(frame,ref['rect'],profile['reference_size']),
                           [(True,crop_region(image,ref['rect'],profile['reference_size']))],max_error=4)
        green=raw.get('controls',{}).get(ref['name'],{}).get('enabled',{}).get('value') is True
        if match['value'] is True and green:
            field=ref['name']+'_price';prior=raw.get('fields',{}).get(field,{})
            if prior.get('value') is not None and prior['value']!=ref['cost']:
                raw['fields'][field]=dict(value=None,status='unknown',reason='Konflikt ceny OCR i wzorca przycisku')
                raw['controls'][ref['name']]=dict(enabled=fact(reason='Konflikt ceny; brak potwierdzenia przycisku'))
                continue
            raw['controls'][ref['name']]=dict(enabled=fact(True,'confirmed',source='calibrated_enabled_control_template',
                reason='Skalibrowany wzorzec aktywnego przycisku wraz z kosztem',evidence=match['evidence']))
            if prior.get('value')==ref['cost']:
                raw['fields'][field]=prior
            else:raw['fields'][field]=dict(value=ref['cost'],status='observed',source='calibrated_button_cost_template',reason='Koszt odczytany z dokladnie dopasowanego wzorca przycisku',evidence=match['evidence'])
    return raw
