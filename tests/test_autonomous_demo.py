import json

import pytest

from autonomous_demo import CHECKPOINT, mouse_plan, preflight_checks, replay, run_headless
from hs_observer.action_execution import autonomous_loop
from partial_agent.inference import PartialRecommender


@pytest.fixture(scope='module')
def agent():
    return PartialRecommender(CHECKPOINT)


def run(agent, stop, **kwargs):
    events = []

    def log(event, payload):
        events.append(json.loads(json.dumps(dict(event=event, payload=payload))))

    return run_headless(agent, stop, log, **kwargs), events


def test_bc_cycle_and_log_replay(agent, tmp_path):
    outcome, events = run(agent, tmp_path/'STOP')
    assert outcome == 'game_over'
    issued = [e['payload']['action'] for e in events if e['event'] == 'input_submitted']
    assert issued[0] in range(30, 34)
    assert issued[1:] == [8, 46, 16, 1, 2, 3, 0]
    assert [e['payload']['action'] for e in events if e['event'] == 'verification'
            and e['payload']['status'] == 'confirmed'] == issued
    commands = [e['payload'] for e in events if e['event'] == 'mouse_command']
    assert [e['command']['kind'] for e in commands] == ['click', 'drag', 'drag', 'drag',
                                                       'click', 'click', 'click', 'click']
    assert replay(events) == ('game_over', 16)
    commands[0]['command']['point']['x'] = 0
    with pytest.raises(ValueError, match='mouse commands'):
        replay(events)


def test_missing_effect_stops_without_resending(agent, tmp_path):
    outcome, events = run(agent, tmp_path/'STOP', drop_input=True)
    assert outcome == 'unverified_stop'
    assert sum(e['event'] == 'input_submitted' for e in events) == 1


def test_existing_stop_prevents_input(agent, tmp_path):
    stop = tmp_path/'STOP'
    stop.touch()
    outcome, events = run(agent, stop)
    assert outcome == 'source_exhausted'
    assert all(e['event'] != 'mouse_command' for e in events)


def test_preflight_reports_hash_age_focus_and_geometry_independently():
    original = dict(window={'id': 7}, screenshot={'originX': 0}, sha256='original')
    observation = dict(frame_id='frame-1', clock=10, pixel_sha256='original', capture_metadata=original)
    decision = dict(action=31, geometry={'31': dict(frame_id='frame-1', pixel_sha256='original')})
    assert all(row['ok'] for row in preflight_checks(observation, decision, original, 7, 11, 7).values())
    changed = dict(window={'id': 8}, screenshot={'originX': 100}, sha256='changed')
    checks = preflight_checks(observation, decision, changed, 8, 16, 7)
    assert {name for name, row in checks.items() if not row['ok']} == {
        'capture_sha256', 'window', 'geometry', 'foreground_hwnd', 'age_seconds'}
    assert checks['capture_sha256'] == dict(expected='original', actual='changed', ok=False)
    assert mouse_plan(31)['point'] == dict(x=275, y=230)


def test_rejected_preflight_replans_before_any_input():
    state = dict(phase=dict(status='confirmed', value='shopping'))
    observations = iter(dict(state=state, frame_id=str(i), clock=i, pixel_sha256='same')
                        for i in range(2))
    dispatched = []
    visited = []

    def preflight(observation, decision):
        visited.append(observation['frame_id'])
        return observation['frame_id'] == '1'

    outcome = autonomous_loop(lambda: next(observations),
                              lambda _: dict(status='ready', action=0,
                                             legality_source='confirmed_visible_constraints'),
                              dispatched.append, lambda *_: None, preflight=preflight)
    assert outcome == 'source_exhausted'
    assert visited == ['0', '1']
    assert dispatched == [dict(kind='wait')]


def test_gym_gestures_unambiguous_and_in_bounds():
    from autonomous_demo import SIZE, decode_gesture, gym_points
    for action in range(245):
        points = gym_points(action)
        assert all(0 <= x < SIZE[0] and 0 <= y < SIZE[1] for x,y in points)
        assert decode_gesture(range(245), points[0], points[-1]) == action
    with pytest.raises(ValueError):
        decode_gesture([8], *gym_points(9))


def test_gym_full_match_and_receipt_replay(agent,tmp_path):
    from autonomous_demo import GymSession, native_match, replay_gym
    events = []
    def log(event,payload):
        events.append(dict(event=event,payload=payload))
    session = GymSession(1701,tmp_path/'STOP',log)
    result = native_match(agent,1701,sandbox=session)
    summary = result['summary']
    assert summary['completed'] and session.verified == summary['decisions']
    assert summary['skipped_first_proposal'] and not summary['illegal_actions']
    assert all(not e['payload']['input_sent'] for e in events if e['event']=='gym_gesture')
    log('gym_summary',dict(summary,verified=session.verified))
    log('outcome',dict(status='game_over'))
    assert replay_gym(events) == 0
    events[2]['payload']['end'] = [0,0]
    with pytest.raises(ValueError):
        replay_gym(events)


def test_gym_stop_and_mismatched_transition(agent,tmp_path):
    from autonomous_demo import GymSession, native_match
    stop = tmp_path/'STOP'
    stop.touch()
    session = GymSession(1701,stop,lambda *_:None)
    with pytest.raises(RuntimeError, match='STOP'):
        native_match(agent,1701,sandbox=session)
    assert session.verified == 0

    class BrokenSession(GymSession):
        def verify(self,env,obs,done,info):
            obs['features'][0] += 1
            super().verify(env,obs,done,info)
    events = []
    session = BrokenSession(1701,tmp_path/'unused',lambda name,_:events.append(name))
    with pytest.raises(RuntimeError, match='transition mismatch'):
        native_match(agent,1701,sandbox=session)
    assert events.count('gym_gesture') == 1 and session.verified == 0
