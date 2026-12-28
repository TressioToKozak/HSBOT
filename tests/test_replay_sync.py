from hs_observer.replay_sync import synchronize, seconds, different_states, intersect
from hs_observer.knowledge import fact


def report(t, second='B'):
    cards=[dict(slot=fact(i,'confirmed'),identity=fact(c,'confirmed')) for i,c in enumerate(['A',second])]
    return dict(video_observation=dict(video_seconds=t,video_source='fixture',frame_index=t),
                current_observation=dict(phase=fact('shopping','confirmed'),zones=dict(shop=dict(cards=cards))))


def packet(i,start,end,second='B',game=1):
    return dict(mode='GT_BATTLEGROUNDS',complete=True,source_id='fixture',game=game,packet_id=i,
                log_time=start,valid_until_log_time=end,local_controller=1,options=[],local_entities=[],
                shop_entities=[dict(entity_id=n,position=n,card_id=c,zone='PLAY') for n,c in enumerate(['A',second],1)])


def test_two_distinct_states_align_without_arbitrary_point_offset():
    result=synchronize([report(0),report(10,'C')],[packet(1,'01:00:00','01:00:02'),packet(2,'01:00:10','01:00:12','C')])
    assert result['status']=='consistent_historical_alignment'
    assert result['offset_intervals']==[(3600.0,3602.0)]
    assert [b['packet_id'] for b in result['bindings']]==[1,2]
    assert not result['executable'] and not result['proves_live_readiness']


def test_same_state_and_more_available_information_are_not_change_evidence():
    assert not different_states(dict(ids=[('shop',0,'A')],counts=[]),dict(ids=[('shop',0,'A'),('shop',1,'B')],counts=[]))
    assert synchronize([report(0),report(1)],[packet(1,'01:00:00','01:00:10')])['status']=='blocked'


def test_multiple_games_are_ambiguous_and_open_interval_is_not_usable():
    packets=[packet(1,'01:00:00','01:00:02'),packet(2,'01:00:10','01:00:12','C')]
    frames=[report(0),report(10,'C')]
    assert synchronize(frames,packets+[dict(p,game=2) for p in packets])['status']=='blocked'
    assert synchronize(frames,[dict(p,valid_until_log_time=None) for p in packets])['status']=='blocked'


def test_invalid_video_clocks_and_conflicting_ids_fail_closed():
    packets=[packet(1,'01:00:00','01:00:02'),packet(2,'01:00:10','01:00:12','C')]
    for t in (float('nan'),float('inf'),-1):
        assert synchronize([report(0),report(t,'C')],packets)['status']=='blocked'
    assert synchronize([report(0),report(10,'D')],packets)['status']=='blocked'
    assert seconds('25:00:00') is None and seconds('00:00:nan') is None
    assert intersect([(0,2)],[(2,3)])==[]
