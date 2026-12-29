from datetime import date
import pytest
from replay_recorded_log_bridge import timed_packets,bind_frame,offset_timezone
from hs_observer.knowledge import fact
from hs_observer.log_scope import SHARED_SCOPE


def packet(start='12:00:00.0000000',end='12:00:10.0000000'):
    return dict(mode='GT_BATTLEGROUNDS_DUO',complete=True,action_scope=SHARED_SCOPE,
        source_id='fixture',game=1,packet_id=1,log_time=start,valid_until_log_time=end,
        local_controller=1,local_entities=[],options=[],shop_entities=[dict(entity_id=20,
            position=1,zone='PLAY',card_id='BG25_001')])


def screen(stamp,card='BG25_001'):
    return dict(timestamp=stamp,current_observation=dict(zones=dict(shop=dict(cards=[
        dict(slot=fact(0,'confirmed'),identity=fact(card,'confirmed'))]))))


def test_explicit_offset_and_entire_uncertainty_interval_are_required():
    tz=offset_timezone('+01:00');views=timed_packets([packet()],date(2026,11,4),tz)
    assert bind_frame(screen('2026-11-04T11:00:05+00:00'),views,tz,.5)[1]
    assert bind_frame(screen('2026-11-04T11:00:00.2+00:00'),views,tz,.5)[1] is None
    assert bind_frame(screen('2026-11-04T11:00:09.8+00:00'),views,tz,.5)[1] is None
    assert bind_frame(screen('2026-11-04T11:00:05+00:00','OTHER'),views,tz,.5)[1] is None


def test_unknown_open_ended_duplicate_or_wrong_scope_cannot_bind():
    tz=offset_timezone('+01:00');r=screen('2026-11-04T11:00:05+00:00')
    for packets in [[packet(end=None)],[dict(packet(),action_scope='full_duos')],[packet(),packet()]]:
        assert bind_frame(r,timed_packets(packets,date(2026,11,4),tz),tz,.5)[1] is None
    with pytest.raises(ValueError):bind_frame(screen('2026-11-04T12:00:05'),[],tz,.5)


@pytest.mark.parametrize('text',['UTC','1','+24:00','+14:01','+00:60','00:00'])
def test_invalid_log_offsets_are_not_guessed(text):
    with pytest.raises(ValueError):offset_timezone(text)


def test_midnight_rollover_is_explicit_but_small_reversal_is_rejected():
    tz=offset_timezone('+01:00')
    rows=timed_packets([packet('23:59:59.0','00:00:02.0'),packet('00:00:03.0','00:00:10.0')],date(2026,11,4),tz)
    assert len(rows)==2 and rows[0]['start']<rows[0]['end']<rows[1]['start']
    assert len(timed_packets([packet('12:00:05.0','12:00:10.0'),packet('12:00:04.0','12:00:09.0')],date(2026,11,4),tz))==1


@pytest.mark.parametrize('suffix,seconds', [
    ('.2+00:00', .2), ('.25+00:00', .25), ('.250+00:00', .25),
    ('.2501+00:00', .2501), ('.25012+00:00', .25012),
    ('.250123+00:00', .250123), ('.2501237+00:00', .250123),
    ('.25Z', .25), ('+00:00', 0),
])
def test_capture_timestamp_fractional_precision_is_portable(suffix, seconds):
    tz=offset_timezone('+00:00')
    baseline=bind_frame(screen('2026-11-04T11:00:05+00:00'),[],tz,.5)[0]
    clock,_=bind_frame(screen('2026-11-04T11:00:05'+suffix),[],tz,.5)
    assert clock-baseline == pytest.approx(seconds, abs=1e-6)


def test_fractional_capture_timestamp_still_requires_explicit_offset():
    with pytest.raises(ValueError):
        bind_frame(screen('2026-11-04T11:00:05.2'),[],offset_timezone('+00:00'),.5)
