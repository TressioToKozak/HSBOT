import json
from pathlib import Path

import pytest

from hs_observer.capture import read_image
from hs_observer.ui_intent_validator import compare_intents, replay_session
from hs_observer.ui_freshness import TIMER, compare_freeze_frames


SESSION = (Path(__file__).resolve().parents[1] / 'runs' / 'real_pixels_live'
           / '20261106_104700_9843bd6d')


def test_archived_real_capture_evidence_and_original_freshness():
    result = replay_session(SESSION)
    freezes = [frame['intents'][0] for frame in result['frames']]
    assert len(freezes) == 8
    assert [row['frame_id'] for row in freezes if row['evidence_status'] == 'confirmed'] == [
        'frame_00002', 'frame_00003', 'frame_00004', 'frame_00007', 'frame_00008']
    assert all(row['status'] == 'blocked' and 'frame_age_outside_limit' in row['reasons']
               for row in freezes)
    assert result['summary']['freeze']['taverngym_mask_confirmed'] == 5
    assert result['summary']['legacy_approved_frames'] == 0
    assert result['summary']['difference_reasons']['visual_evidence_vs_legacy_gate'] == 5
    assert all(not frame['execution_allowed'] for frame in result['frames'])
    assert {row['intent'] for frame in result['frames'] for row in frame['intents']} == {
        'freeze', 'buy', 'sell', 'play'}


@pytest.fixture(scope='module')
def capture():
    frame_id = 'frame_00002'
    report = json.loads((SESSION / f'{frame_id}_report.json').read_text(encoding='utf-8'))
    profile = json.loads((SESSION / 'session.json').read_text(encoding='utf-8'))['profile']
    return report, read_image(SESSION / f'{frame_id}.png'), profile, frame_id, report['capture_metadata']


@pytest.mark.parametrize('age,current,stop,archived,status,reason', [
    (7, True, False, False, 'confirmed', None),
    (7.01, True, False, False, 'blocked', 'frame_age_outside_limit'),
    (1, False, False, False, 'blocked', 'window_identity_changed'),
    (1, True, True, False, 'blocked', 'stop_requested'),
    (1, True, False, True, 'unknown', 'current_window_not_checked'),
])
def test_simulated_clock_and_window(capture, age, current, stop, archived, status, reason):
    result = compare_intents(*capture, age_seconds=age, window_current=current,
                             stopped=stop, archived=archived)
    freeze = result['intents'][0]
    assert freeze['status'] == status
    assert freeze['coordinates']['client_pixels']
    assert not freeze['legacy_approved']
    if reason:
        assert reason in freeze['reasons']
    if status == 'confirmed':
        assert {row['intent'] for row in result['intents'][1:]} == {'buy', 'play'}
        assert all(row['status'] == 'unknown' for row in result['intents'][1:])


def test_evidence_cannot_be_reused_on_other_pixels(capture):
    report, frame, profile, frame_id, metadata = capture
    changed = frame.copy()
    changed[0, 0, 0] ^= 1
    result = compare_intents(report, changed, profile, frame_id, metadata,
                             age_seconds=1, window_current=True)
    freeze = result['intents'][0]
    assert freeze['evidence_status'] == 'unknown'
    assert freeze['coordinates'] is None
    assert 'ui_evidence_not_bound_to_pixels' in freeze['reasons']


def test_out_of_bounds_control_has_no_coordinates(capture):
    report, frame, profile, frame_id, metadata = capture
    profile = {**profile, 'controls': {**profile['controls'], 'freeze': [1920, 20, 10, 10]}}
    result = compare_intents(report, frame, profile, frame_id, metadata,
                             age_seconds=1, window_current=True)
    freeze = result['intents'][0]
    assert freeze['status'] == 'unknown'
    assert freeze['coordinates'] is None
    assert 'freeze_geometry_unavailable' in freeze['reasons']


@pytest.mark.parametrize('change,expected,reason', [
    ('none', 'confirmed', None),
    ('animation', 'confirmed', None),
    ('shop', 'unknown', 'recheck_shop_changed_or_uncertain'),
    ('occlusion', 'unknown', 'recheck_context_changed_or_occluded'),
    ('end_turn', 'unknown', 'recheck_shopping_end_too_close'),
    ('timer_missing', 'unknown', 'recheck_timer_or_shopping_unconfirmed'),
    ('window', 'unknown', 'recheck_window_or_geometry_changed'),
    ('late', 'unknown', 'recheck_binding_or_freshness_unconfirmed'),
])
def test_freshness_comparison_on_saved_pixels(capture, change, expected, reason):
    report, source, profile, frame_id, metadata = capture
    current = source.copy()
    fresh_metadata = metadata
    timer = (32, 25)
    # Reproduce controlled changes on a lossless real screenshot; stub timer OCR.
    x, y, _, _ = TIMER
    current[y:y+8, x:x+8] ^= 255
    if change == 'shop':
        x, y, _, _ = profile['regions']['shop']
        current[y:y+24, x:x+24] ^= 255
    elif change == 'occlusion':
        current[165:240, 500:650] ^= 255
    elif change == 'animation':
        current[50:80, 500:540] ^= 3
    elif change == 'end_turn':
        timer = (8, 1)
    elif change == 'timer_missing':
        timer = (32, None)
    elif change == 'window':
        fresh_metadata = {**metadata, 'window': {**metadata['window'], 'id': 999}}

    readings = iter(timer)
    check = compare_freeze_frames(source, current, profile, metadata, fresh_metadata, 7,
                                  read_timer=lambda _: next(readings))
    result = compare_intents(*capture, age_seconds=7.5, window_current=True, recheck=check,
                             recheck_age=2.1 if change == 'late' else 0.5)
    freeze = result['intents'][0]
    assert freeze['age_only_status'] == 'blocked'
    assert freeze['status'] == expected, check
    if reason:
        assert reason in freeze['reasons']
    else:
        assert freeze['freshness'] == 'revalidated'
        assert 'shopping_countdown' in check['confirmed_regions']
    assert all(row['freshness'] != 'revalidated' for row in result['intents'][1:])
    assert not result['execution_allowed']


def test_recheck_does_not_turn_unknown_evidence_into_confirmation(capture):
    from copy import deepcopy

    report, source, profile, frame_id, metadata = capture
    modified = deepcopy(report)
    modified['current_observation']['fields']['freeze_price'] = {}
    readings = iter((32, 25))
    check = compare_freeze_frames(source, source, profile, metadata, metadata, 7,
                                  read_timer=lambda _: next(readings))
    result = compare_intents(modified, source, profile, frame_id, metadata, age_seconds=7.5,
                             window_current=True, recheck=check, recheck_age=0.5)
    assert result['intents'][0]['evidence_status'] == 'unknown'
    assert result['intents'][0]['status'] != 'confirmed'
