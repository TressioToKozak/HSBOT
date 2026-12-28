import copy
from hs_observer.power_options import PowerOptionsParser, PREFIX
from hs_observer.log_effects import verify


def fixture(raw_zone='HAND', ui_zone='HAND', initialized=True):
    p=PowerOptionsParser('test-source')
    lines=['GameState.DebugPrintPower() - CREATE_GAME',
           'GameState.DebugPrintGame() - GameType=GT_BATTLEGROUNDS']
    if initialized:
        lines += ['GameState.DebugPrintPower() - GameEntity EntityID=1',
                  'GameState.DebugPrintPower() - Player EntityID=2 PlayerID=1']
    lines += ['GameState.DebugPrintPower() - FULL_ENTITY - Creating ID=50 CardID=BG25_001']
    lines += ['GameState.DebugPrintPower() - tag='+k+' value='+v for k,v in
              [('CONTROLLER','1'),('ZONE',raw_zone),('ZONE_POSITION','1'),('CARDTYPE','MINION')]]
    lines += [PREFIX+'id=1',
              PREFIX+'option 0 type=POWER mainEntity=[entityName=PRIVATE id=10 zone=PLAY zonePos=0 cardId=TB_BaconShop_8p_Reroll_Button player=1] error=NONE errorParam=',
              PREFIX+f'option 1 type=POWER mainEntity=[entityName=PRIVATE id=50 zone={ui_zone} zonePos=1 cardId=BG25_001 player=1] error=NONE errorParam=',
              'PowerTaskList.DebugPrintPower() - harmless']
    for n,line in enumerate(lines):p.feed(line,n)
    return p


def test_server_zone_overrides_lagging_hand_metadata():
    p=fixture('PLAY','HAND')
    assert not any(c['kind']=='play' for c in p.snapshots[0]['candidates'])
    assert 50 in p.snapshots[0]['metadata_lag_entities']


def test_server_hand_can_produce_leftmost_play_despite_ui_lag():
    packet=fixture('HAND','PLAY').snapshots[0]
    play=next(c for c in packet['candidates'] if c['kind']=='play')
    assert play['action']==46 and play['position']==0 and not play['executable']
    assert packet['board_count']==0 and packet['hand_count']==1


def test_missing_initial_state_never_means_empty_board():
    packet=fixture(initialized=False).snapshots[0]
    assert packet['board_count'] is None and not packet['board_complete']
    assert not any(c['kind']=='play' for c in packet['candidates'])


def test_numeric_show_preserves_zone_but_resets_old_semantics():
    p=fixture()
    p.power_state('SHOW_ENTITY - Updating Entity=50 CardID=BGS_119',100)
    assert p.entities[50]['tags']==dict(CONTROLLER='1',ZONE='HAND',ZONE_POSITION='1')
    assert p.entities[50]['card_id']=='BGS_119'


def test_effect_requires_matching_event_and_transition_and_source():
    before=fixture().snapshots[0]
    candidate=next(c for c in before['candidates'] if c['kind']=='play')
    after=copy.deepcopy(before)
    after['byte_offset']=100
    after['events_before']=[dict(type='PLAY',actor=50,target=0,byte_offset=90)]
    after['local_entities'][0]['zone']='PLAY'
    result=verify(before,after,candidate)
    assert result['status']=='compatible_observed_effect'
    assert result['attribution']=='historical_client_not_bot'
    for change in [dict(source_id='other'),dict(game=99),dict(mode='GT_RANKED'),
                   dict(events_before=[]),dict(local_controller=None),dict(complete=False)]:
        assert verify(before,dict(after,**change),candidate)['status']=='unknown'
    after['local_entities'][0]['zone']='HAND'
    assert verify(before,after,candidate)['status']=='unknown'


def test_state_mutation_closes_validity_before_next_options():
    p=fixture()
    p.feed('D 01:02:03.123 GameState.DebugPrintPower() - TAG_CHANGE Entity=50 tag=ZONE value=PLAY',99)
    assert p.snapshots[0]['valid_until_log_time']=='01:02:03.123'
    assert p.snapshots[0]['valid_until_offset']==99
