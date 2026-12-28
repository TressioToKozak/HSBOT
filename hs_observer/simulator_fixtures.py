"""Independent decoded fixtures from simulator JSON, explicitly NOT screen evidence."""
import json
from .knowledge import fact
from .schema import CLIENT_VERSION,KEYWORDS,RACES,card_table


def sample_games(seeds=(1,2,11),per_seed=12):
    import taverngym
    for seed in seeds:
        game=taverngym.Game(seed=seed);captured=0
        for _ in range(1000):
            if game.is_over() or captured>=per_seed: break
            for seat in range(game.num_players):
                if not game.needs_action(seat): continue
                if seat==0:
                    captured+=1
                    yield taverngym.Game.from_json(game.state_json())
                game.step(seat,int(game.bot_action(seat)))


def view_from_simulator(game,seat=0):
    raw=json.loads(game.state_json());player=raw['players'][seat]
    table=list(card_table().values())
    def confirmed(value): return fact(value,'confirmed',source='local_simulator_fixture')
    def card_id(index): return table[index & 0x7fff]['id']
    phase={'HeroSelect':'hero_selection','Recruit':'shopping','GameOver':'game_over'}.get(raw['phase'])
    caps=raw['cfg']['turn_action_caps']
    cap=min(caps[min(max(raw['turn'],1)-1,len(caps)-1)],raw['cfg']['max_actions_per_turn']) if caps else 2**32-1
    state=dict(schema_version=2,source='local_simulator_fixture',
        client_version=confirmed(CLIENT_VERSION),phase=confirmed(phase),fields={},zones={},controls={},
        hero=dict(identity=confirmed(card_id(player['hero'])) if player['hero'] is not None else fact()),
        rules=dict(needs_action=confirmed(game.needs_action(seat)),pending=confirmed(bool(player['pending'])),
                   skipping=confirmed(player['skipping']),
                   action_cap_reached=confirmed(not player['uncapped'] and player['actions_this_turn']>=cap)))
    for key,source in [('gold','gold'),('health','health'),('armor','armor'),('tavern','tier')]: state['fields'][key]=confirmed(player[source])
    state['fields']['turn']=confirmed(raw['turn'])
    def minion(m):
        card=dict(identity=confirmed(card_id(m['card'])),kind=confirmed('minion'),present=confirmed(True),
                  golden=confirmed(m['golden']),attack=confirmed(m['atk']),health=confirmed(m['hp']),
                  max_health=confirmed(m['max_hp']),tier=confirmed(m['tier']),
                  attached_count=confirmed(len(m['attached'])),shield_hits=confirmed(m['shield_hits']),
                  keywords={k:confirmed(bool(m['kw']&(1<<i))) for i,k in enumerate(KEYWORDS)},
                  tribes={r:confirmed(bool(m['races']&(1<<i))) for i,r in enumerate(RACES)})
        return card
    for area,capacity in [('board',7),('shop',8),('hand',10)]:
        cards=[]
        for index,row in enumerate(player[area]):
            if area=='board': card=minion(row)
            elif 'Minion' in row['item']: card=minion(row['item']['Minion'])
            else:
                item=row['item']['Spell']
                card=dict(identity=confirmed(card_id(item['card'])),kind=confirmed('spell'),present=confirmed(True))
            card['slot']=confirmed(index)
            if area=='hand':
                for k in ('locked','temporary','combined'): card[k]=confirmed(row[k])
                card['cost']=confirmed(0)
                m=row['item'].get('Minion')
                card['frozen_or_doomed']=confirmed(bool(m and m['doomed_turn']!=0 and m['doomed_turn']==raw['turn']))
                card['kept']=confirmed(False);card['marked']=confirmed(row['group']!=0)
            cards.append(card)
        state['zones'][area]=dict(count=confirmed(len(cards)),complete=confirmed(True),cards=cards,capacity=capacity)
    return state
