"""Negative proofs are useful even with an incomplete state. No mouse calls."""
from .knowledge import known


def check_play(state,action):
    if type(action) is not int or not 46<=action<126:return None
    hand,position=divmod(action-46,8)
    zone=state.get('zones',{}).get('hand',{})
    cards=[c for c in zone.get('cards',[]) if known(c.get('slot',{})) and c['slot']['value']==hand and known(c.get('present',{})) and c['present']['value'] is True]
    result=dict(action=action,hand_slot=hand,position=position,status='unknown',reasons=[],target=None,executable=False,
                position_scope='Indeks wstawienia stronnika; nie identyfikator celu zaklecia')
    count=state.get('zones',{}).get('board',{}).get('count',{})
    n=count['value'] if known(count) and type(count['value']) is int and 0<=count['value']<=7 else None
    result['board_count']=count
    if n is not None:
        result['geometric_insertion_positions']=list(range(n+1)) if n<7 else []
        result['position_fits_minion_insertion']=n<7 and position<=n
        # A spell uses position zero. No supported Play can use pos > n,
        # regardless of whether the hand card's family has been identified.
        if position>n:
            result['reasons'].append('Indeks wstawienia poza zakresem aktualnej planszy')
    if len(cards)!=1:
        if result['reasons']:result['status']='illegal'
        else:result['reasons']=['Niepotwierdzona karta w slocie reki']
        return result
    card=cards[0];kind=card.get('kind',{});unplayable=card.get('unplayable',{})
    result['card']=dict(name=card.get('name'),identity=card.get('identity'),family=card.get('family'),kind=kind,
                        catalog_cost=card.get('catalog_cost'),live_cost=card.get('cost'),generic_lock=card.get('locked'),unplayable=unplayable)
    if known(unplayable) and unplayable['value'] is True:
        result['reasons'].append('UNPLAYABLE: tej karty nie mozna zagrywac; otwarcie jest efektem odliczania, nie Play')
        result['casting_targets']=[]
    if known(kind) and kind['value'] in ('spell','tavern_spell') and position!=0:
        result['reasons'].append('TavernGym koduje zagranie zaklecia tylko z pos=0; pos=6 nie jest wyborem celu zaklecia')
    if known(kind) and kind['value']=='minion' and n==7:
        result['reasons'].append('Plansza pelna: 7 jednostek; zwykle Play nie ma miejsca')
    locked=card.get('locked',{})
    if known(locked) and locked['value']>0:result['reasons'].append('Karta ma potwierdzona blokade w rece')
    if result['reasons']:result['status']='illegal'
    else:result['reasons']=['Brak pelnego potwierdzenia zasad, kosztu, blokad i ewentualnych celow; sama geometria nie dowodzi legalnosci']
    return result
