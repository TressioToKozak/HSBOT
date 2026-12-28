"""V1 partial observation contract. No legacy feature-vector reconstruction."""
import copy
from functools import lru_cache
import numpy as np
from hs_observer.knowledge import fact,known
from hs_observer.schema import card_table,FEATURE_INDEX,CARD_INDEX
from hs_observer.legal import visible_actions

HISTORY=3
VOCAB=4098
GLOBALS=('gold','health','armor','tavern','turn','refresh_price','upgrade_price','free_refreshes')
SCALES=(10,40,20,6,20,2,10,3)
AREAS=(('shop',8),('board',7),('hand',10),('choice',16))
TOKEN_FIELDS=('present','attack','health','golden','tier','slot')
TOKENS=44  # hero, two powers, and 41 positioned card/choice tokens
PHASES=('unknown','hero_selection','shopping','selection','combat','game_over')
DENSE=len(GLOBALS)*3+len(PHASES)+TOKENS*(len(TOKEN_FIELDS)*3+2)+245*2


@lru_cache(maxsize=1)
def tables():
    table=card_table()
    return table,{r['embedding_index']:r for r in table.values()}


def _value(reading,scale=1,log=False):
    """[value, available, confirmed]. Availability separates zero from missing."""
    value=reading.get('value') if isinstance(reading,dict) else None
    status=reading.get('status','unknown') if isinstance(reading,dict) else 'unknown'
    if status not in ('confirmed','uncertain') or value is None: return [0.,0.,0.]
    if isinstance(value,list): value=value[0] if value else None
    if not isinstance(value,(bool,int,float,np.number)) or not np.isfinite(value): return [0.,0.,0.]
    value=float(value)
    value=np.sign(value)*np.log1p(abs(value))/5 if log else value/scale
    return [float(np.clip(value,-10,10)),1.,float(status=='confirmed')]


def encode(state):
    table,_=tables()
    ids=np.ones(TOKENS,np.int64)  # unknown=1, genuinely empty=0
    dense=[]
    for field,scale in zip(GLOBALS,SCALES): dense.extend(_value(state.get('fields',{}).get(field,{}),scale))
    phase=state.get('phase',{}).get('value')
    phase=phase if phase in PHASES and state.get('phase',{}).get('status') in ('confirmed','uncertain') else 'unknown'
    dense.extend(float(p==phase) for p in PHASES)
    tokens=[]
    hero=state.get('hero',{})
    tokens.append(dict(identity=hero.get('identity',{}),family=hero.get('family',{}),present=hero.get('present',{})))
    tokens.extend((hero.get('powers',[])+[{},{}])[:2])
    for area,capacity in AREAS:
        zone=state.get('zones',{}).get(area,{})
        slots=[{} for _ in range(capacity)]
        complete=known(zone.get('complete',{})) and zone['complete']['value'] is True
        count=zone.get('count',{}).get('value') if known(zone.get('count',{})) else None
        if complete and type(count)==int and 0<=count<=capacity:
            slots=[dict(present=fact(False,'confirmed')) if i>=count else {} for i in range(capacity)]
        occupied=set()
        for order,card in enumerate(zone.get('cards',[])):
            position=card.get('slot',{}).get('value') if known(card.get('slot',{})) else card.get('visual_order',{}).get('value',order)
            if type(position)!=int or not 0<=position<capacity: continue
            if position in occupied:
                slots[position]={};continue  # ambiguous overlapping candidates do not become proof
            occupied.add(position);slots[position]=card
        tokens.extend(slots)
    for index,card in enumerate(tokens):
        present=card.get('present',{})
        identity=card.get('identity',{})
        if identity.get('value') is None: identity=card.get('family',{})
        identity_available=identity.get('status') in ('confirmed','uncertain') and isinstance(identity.get('value'),str) and identity['value'] in table
        dense.extend([float(identity_available),float(identity_available and known(identity))])
        if known(present) and present['value'] is False: ids[index]=0
        else:
            row=table.get(identity.get('value')) if isinstance(identity.get('value'),str) else None
            if row and identity.get('status') in ('confirmed','uncertain'):
                ids[index]=row['embedding_index']+2
        for field in TOKEN_FIELDS:
            reading=card.get(field,{})
            if field=='slot' and not known(reading):
                reading=dict(card.get('visual_order',reading))
                if reading.get('value') is not None: reading['status']='uncertain'
            dense.extend(_value(reading,scale=6 if field=='tier' else 10 if field=='slot' else 1,log=field in ('attack','health')))
    actions=visible_actions(state)
    tri=np.asarray(actions['values'],np.int8)
    dense.extend(np.stack([tri==1,tri>=0],axis=1).astype(np.float32).ravel().tolist())
    result=np.asarray(dense,np.float32)
    if len(result)!=DENSE or len(ids)!=TOKENS: raise AssertionError('Partial schema drift')
    return ids,result


def stack_history(frames):
    frames=frames[-HISTORY:]
    ids=np.ones((HISTORY,TOKENS),np.int64);dense=np.zeros((HISTORY,DENSE),np.float32)
    for i,(card_ids,values) in enumerate(frames): ids[i]=card_ids;dense[i]=values
    return ids,dense,len(frames)


def project_game(game,seed=0,decision=0,profile='screen_like'):
    """Whitelist only screen-level fields; structured occlusions persist within a turn.

    This is a synthetic visibility model, not a claim of calibrated OCR errors.
    No opponent internals, counters, RNG, max HP, hidden effects or native legal mask.
    """
    import taverngym
    _,by_index=tables()
    raw_f,raw_c=game.observe(0)
    f=np.frombuffer(raw_f,dtype='<f4');c=np.frombuffer(raw_c,dtype='<i4')
    def observed(value): return fact(value,'confirmed',source='simulator_screen_projection')
    turn=round(float(f[0])*20)
    pending=int(np.argmax(f[59:68]))
    phase='hero_selection' if f[1]>.5 else 'game_over' if f[2]>.5 else 'selection' if pending else 'shopping'
    state=dict(schema_version=2,source='synthetic_visibility_projection',client_version=observed(taverngym.game_version()),
        fields={},phase=observed(phase),hero={},zones={},rules={},controls={})
    for key,index,scale in [('gold',7,10),('health',5,40),('armor',6,20),('tavern',10,6),('turn',0,20),('refresh_price',12,2),('upgrade_price',11,10)]:
        state['fields'][key]=observed(round(float(f[index])*scale,4))
    def identity(index):
        row=by_index.get(int(index))
        return observed(row['id']) if row else fact()
    state['hero']=dict(identity=identity(c[0]),present=observed(bool(c[0])),
                       powers=[dict(identity=identity(c[i]),present=observed(bool(c[i]))) for i in (1,2)])
    for area,capacity in AREAS:
        cards=[]
        for i in range(capacity):
            base=f'{area}[{i}]';start=FEATURE_INDEX[base+'.present']
            if f[start]<.5: continue
            row=by_index.get(int(c[CARD_INDEX[base]]))
            card=dict(slot=observed(i),present=observed(True),identity=identity(c[CARD_INDEX[base]]),
                      kind=observed(row['kind']) if row else fact())
            prefix=base+'.' if area=='board' else base+'.payload.'
            if row and row['kind']=='minion':
                for key,scale in [('attack',10),('health',10),('golden',1),('tier',6)]:
                    value=float(f[FEATURE_INDEX[prefix+key]])*scale
                    card[key]=observed(bool(value>.5) if key=='golden' else round(value))
            if area=='shop': card['cost']=observed(round(float(f[start+2])*5))
            cards.append(card)
        state['zones'][area]=dict(cards=cards,count=observed(len(cards)),complete=observed(True))
    if profile=='clear': return state
    if profile=='minimal':
        for area,_ in AREAS: state['zones'][area]=dict(cards=[],count=fact(),complete=fact())
        for key in ('turn','refresh_price','upgrade_price'): state['fields'][key]=fact()
        return state
    if profile not in ('screen_like','cropped'): raise ValueError('Unknown visibility profile')
    scene=(seed*31+turn*7)%4
    # A hand fan hides identities/stats in a contiguous part, not iid numeric dropout.
    hand=state['zones']['hand']
    for i,card in enumerate(hand['cards']):
        if i>=max(0,len(hand['cards'])-3):
            for key in ('identity','attack','health','golden','tier'): card[key]=fact()
    if phase in ('hero_selection','selection'):
        for area in ('shop','board'): state['zones'][area]=dict(cards=[],count=fact(),complete=fact())
    if scene==0 or profile=='cropped':
        for area in ('shop','board'):
            zone=state['zones'][area]
            zone['cards']=zone['cards'][:-2] if len(zone['cards'])>=2 else []
            zone['count']=fact();zone['complete']=fact()
    elif scene==1 and decision%6<2:
        state['zones']['shop']=dict(cards=[],count=fact(),complete=fact())
    elif scene==2:
        for card in state['zones']['shop']['cards']:
            identity_reading=card.get('identity',{})
            if known(identity_reading):
                card['family']=fact(identity_reading['value'],'uncertain',source='ambiguous_artwork_projection')
                card['identity']=fact();card['golden']=fact()
    else:
        state['fields']['gold']=fact();state['fields']['refresh_price']=fact()
    if profile=='cropped':
        for key in ('gold','armor','health'): state['fields'][key]=fact()
        state['hero']=dict(identity=fact(),powers=[])
    return state
