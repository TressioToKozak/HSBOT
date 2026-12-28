"""Clearly labelled synthetic screen-observation sequence, not extracted gameplay."""
import copy
import json
from pathlib import Path
from PIL import Image,ImageDraw

from .knowledge import fact
from .schema import KEYWORDS,RACES,card_table


def confirmed(value): return fact(value,'confirmed',source='synthetic_ground_truth_fixture')


def unit(identity='BG20_100',track='unit-A'):
    return dict(track_id=confirmed(track),identity_continuity=confirmed(True),
        slot=confirmed(0),present=confirmed(True),identity=confirmed(identity),name=confirmed(identity),
        kind=confirmed('minion'),golden=confirmed(False),attack=confirmed(2),health=confirmed(1),
        max_health=confirmed(1),tier=confirmed(1),attached_count=confirmed(0),shield_hits=confirmed(0),
        locked=confirmed(0),cost=confirmed(0),temporary=confirmed(False),combined=confirmed(False),
        frozen_or_doomed=confirmed(False),kept=confirmed(False),marked=confirmed(False),
        keywords={k:confirmed(False) for k in KEYWORDS},tribes={r:confirmed(r=='QUILBOAR') for r in RACES})


def zone(cards=()):
    cards=copy.deepcopy(list(cards))
    for i,card in enumerate(cards): card['slot']=confirmed(i)
    return dict(cards=cards,count=confirmed(len(cards)),complete=confirmed(True))


def base():
    table=card_table();hero=table['TB_BaconShop_HERO_95']
    # Explicit local fixture identity, not inferred from a real screenshot.
    power_id=hero.get('hero_power')
    if not power_id:
        power_id=next((x for x in hero.get('assoc',[]) if x in table and table[x]['kind']=='hero_power'),None)
    return dict(schema_version=2,source='synthetic_fixture',
        client_version=confirmed('36.6.3.253932'),phase=confirmed('shopping'),
        fields={k:confirmed(v) for k,v in dict(gold=3,health=30,armor=16,tavern=1,turn=1).items()},
        hero=dict(identity=confirmed(hero['id']),name=confirmed(hero['name']),
                  powers=[dict(identity=confirmed(power_id) if power_id else fact())]),
        zones=dict(shop=zone([unit()]),board=zone(),hand=zone()),controls={},rules={})


def demo_observations():
    first=base();frames=[first]
    buy=copy.deepcopy(first);buy['fields']['gold']=confirmed(0)
    buy['zones']['shop']=zone();buy['zones']['hand']=zone([unit()]);frames.append(buy)
    play=copy.deepcopy(buy);play['zones']['hand']=zone();play['zones']['board']=zone([unit()])
    for key in ('identity','golden','kind','name'): play['zones']['board']['cards'][0][key]=fact()
    frames.append(play)
    buff=copy.deepcopy(play);card=buff['zones']['board']['cards'][0]
    card['attack']=confirmed(5);card['health']=confirmed(3);card['max_health']=confirmed(3)
    card['modifiers']=fact(reason='Observed change, modifier cause unknown')
    frames.append(buff)
    combat=copy.deepcopy(buff);combat['phase']=confirmed('combat');combat['combat_stage']=confirmed('start')
    combat['opponent']=dict(relative_index=confirmed(0),board=zone([unit(track='enemy-A')]))
    frames.append(combat)
    occluded=copy.deepcopy(combat);occluded.pop('opponent');occluded['combat_stage']=fact()
    occluded['hero']=dict(identity=fact(),name=fact(),powers=[dict(identity=fact())])
    occluded['client_version']=fact();occluded['fields']['gold']=fact()
    occluded['zones']['board']=dict(cards=[],count=fact(),complete=fact())
    frames.append(occluded)
    next_turn=copy.deepcopy(buff);next_turn['fields']['turn']=confirmed(2);next_turn['fields']['gold']=confirmed(4)
    next_turn['hero']=copy.deepcopy(occluded['hero']);next_turn['client_version']=fact()
    next_turn['combat_result']=fact(reason='No explicit result banner observed')
    frames.append(next_turn)
    sell=copy.deepcopy(next_turn);sell['zones']['board']=zone();sell['fields']['gold']=confirmed(5)
    unknown=unit('UNRECOGNIZED_CARD','unit-B');unknown['identity']=fact();unknown['name']=fact();unknown['golden']=fact()
    sell['zones']['shop']=zone([unknown]);frames.append(sell)
    return frames


def write_demo(directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=False)
    entries=[]
    for index,state in enumerate(demo_observations()):
        path=directory/f'observation_{index:02d}.json'
        with path.open('x',encoding='utf-8') as f: json.dump(state,f,ensure_ascii=False,indent=2)
        image=Image.new('RGB',(960,540),'#132033');draw=ImageDraw.Draw(image)
        draw.text((20,20),'SYNTHETIC LABELLED TEST FIXTURE - NOT A HEARTHSTONE CAPTURE',fill='white')
        draw.text((20,50),f'Frame {index} | phase {state["phase"]["value"]} | turn {state["fields"]["turn"]["value"]}',fill='white')
        for row,area in enumerate(('shop','board','hand')):
            draw.text((20,100+row*130),area.upper(),fill='white')
            for slot,card in enumerate(state['zones'][area]['cards']):
                x=100+slot*145;y=90+row*130
                draw.rectangle((x,y,x+140,y+110),outline='#fbbf24',width=2)
                draw.text((x+5,y+10),str(card.get('identity',{}).get('value') or 'UNKNOWN'),fill='white')
                draw.text((x+5,y+45),f'ATK {card["attack"]["value"]} / HP {card["health"]["value"]}',fill='white')
        image.save(directory/f'frame_{index:02d}.png')
        entries.append(dict(id=f'fixture-{index}',timestamp=f'2026-11-01T12:00:{index:02d}+01:00',
                            image=f'frame_{index:02d}.png',observation=path.name))
    manifest=dict(schema_version=1,input_kind='labelled_fixture',session_id='synthetic-demo',
                  timestamp_kind='synthetic_replay_clock',frames=entries)
    with (directory/'sequence.json').open('x',encoding='utf-8') as f: json.dump(manifest,f,indent=2)
    return directory/'sequence.json'
