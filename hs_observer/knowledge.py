"""Explicit three-state knowledge; no numeric pseudo-probabilities."""
from .schema import KEYWORDS

STATUSES={'confirmed','uncertain','unknown'}


def fact(value=None,status='unknown',source='screen',reason='',evidence=None):
    if status not in STATUSES: raise ValueError('Invalid knowledge status')
    if status=='confirmed' and value is None: raise ValueError('Confirmed value cannot be null')
    if status=='unknown' and value is not None: raise ValueError('Unknown value must be null')
    return dict(value=value,status=status,source=source,reason=reason,evidence=evidence or [],
                calibrated_probability=None)


def known(reading):
    return isinstance(reading,dict) and reading.get('status')=='confirmed' and reading.get('value') is not None


def legacy(reading):
    reading=reading or {}
    status={'observed':'confirmed','candidate':'uncertain'}.get(reading.get('status'),reading.get('status','unknown'))
    if reading.get('value') is None: status='unknown'
    return fact(reading.get('value'),status,source=reading.get('source','screen'),reason=reading.get('reason',''),evidence=reading.get('evidence',[]))


def reconstruct(raw):
    """Separate visible order from a verified TavernGym slot index.

    Missing contours never establish complete/empty shop, board or hand.
    """
    result=dict(schema_version=2,fields={k:legacy(v) for k,v in raw['fields'].items()},
                phase=legacy(raw['phase']),client_version=fact(reason='Wersja klienta nie jest widoczna'),
                hero={},zones={},controls=raw.get('controls',{}),rules={},source='screen')
    for area,capacity in [('shop',8),('board',7),('hand',10)]:
        cards=[]
        candidates=raw.get(area,{}).get('candidates',[])
        candidates=sorted(candidates,key=lambda c:c['bbox'][0])
        for index,card in enumerate(candidates):
            art=card.get('artwork_identity',{})
            identity=card.get('identity',{})
            exact=identity.get('card_id')
            cards.append(dict(
                visual_order=fact(index,'confirmed',reason='Kolejnosc wykrytych prostokatow od lewej; nie jest indeksem slotu'),
                slot=fact(reason='Niepotwierdzone pozostale obiekty i przesloniecia'),
                present=fact(True,'uncertain',reason=card.get('reason','Kandydat detektora')),
                identity=fact(exact,'uncertain' if exact else 'unknown',reason='Wzorzec wymaga sprawdzenia wariantu i slotu'),
                family=fact(art.get('family_external_id'),'uncertain' if art.get('family_external_id') else 'unknown',
                            reason=art.get('reason','Brak dopasowania'),evidence=art.get('alternatives',[])),
                name=fact(art.get('name') or identity.get('name'),'uncertain' if art.get('name') or identity.get('name') else 'unknown'),
                kind=fact(art.get('kind') or identity.get('kind'),'uncertain' if art.get('kind') or identity.get('kind') else 'unknown'),
                golden=fact(reason='Ilustracja nie rozstrzyga wariantu'),
                attack=legacy(card.get('attack')),health=legacy(card.get('health')),
                max_health=fact(reason='Brak odczytu maksymalnego zdrowia'),
                cost=legacy(card.get('cost')),tier=fact(),attached_count=fact(),shield_hits=fact(),
                keywords={k:fact() for k in KEYWORDS},
                modifiers=fact(reason='Modyfikatory bez tooltipu lub historii nie sa rozstrzygniete'),
                bbox=card['bbox']))
        result['zones'][area]=dict(cards=cards,count=fact(),complete=fact(),capacity=capacity,
                                  reason='Brak dowodu pelnego pokrycia; zero detekcji nie oznacza pustej strefy')
    hero=raw.get('hero',{}).get('artwork_identity',{})
    result['hero']=dict(identity=fact(),name=fact(hero.get('name'),'uncertain' if hero.get('name') else 'unknown'),
                        family=fact(hero.get('family_external_id'),'uncertain' if hero.get('family_external_id') else 'unknown'),
                        powers=[dict(identity=fact()) for _ in range(2)],
                        reason='Portret i skin wymagaja potwierdzenia dokladnego bohatera')
    return result
