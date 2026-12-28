import json
from pathlib import Path

import pytest

from hs_observer.capture import crop_region, read_image
from hs_observer.observer import ROOT, strict_match
from hs_observer.ui_intent_plan import audit_session, freeze_plan
from hs_observer.ui_intent_validator import compare_intents


SESSION = (Path(__file__).resolve().parents[1] / 'runs' / 'ui_freshness_live_dry_run'
           / '20261107_085007_f37a39be')


def test_real_freeze_can_be_drawn_without_a_window():
    frame_id = 'frame_00002'
    frame = read_image(SESSION/(frame_id+'.png'))
    report = json.loads((SESSION/(frame_id+'_report.json')).read_text(encoding='utf-8'))
    profile = json.loads((SESSION/'session.json').read_text(encoding='utf-8'))['profile']
    report['ui_intent_validation'] = compare_intents(
        report, frame, profile, frame_id, None, age_seconds=None, window_current=None, image_only=True)
    plan = freeze_plan(report, frame, profile, frame_id, window_current=None, image_only=True)
    assert plan['status'] == 'planned'
    assert plan['target']['screen_logical'] is None and plan['window_id'] is None
    assert not plan['input_sent'] and not plan['execution_allowed']
    assert freeze_plan(report, frame, profile, frame_id, window_current=True, source_age=1)['target'] is None


def test_audit_live_recording(tmp_path):
    output = tmp_path/'audit'
    audit = audit_session(SESSION, output)
    assert audit['ui_plan_counts'] == {'planned': 10, 'unknown': 6}
    assert audit['legacy_approved'] == 0
    assert audit['freeze_plan_approval_differences'] == 10
    planned = []
    profile = json.loads((SESSION/'session.json').read_text(encoding='utf-8'))['profile']
    refs = [(ref['rect'], crop_region(read_image(ROOT/ref['image']), ref['rect'], profile['reference_size']))
            for ref in profile['enabled_control_references'] if ref['name'] == 'freeze' and ref['cost'] == 0]
    for row in audit['frames']:
        plan = row['ui_intent_plan']
        assert not plan['execution_allowed'] and not plan['input_sent']
        if plan['status'] == 'planned':
            planned.append(row['frame_id'])
            assert plan['window_id'] == row['capture_metadata']['window']['id'] == 459850
            assert plan['target']['client_pixels'] == [1238, 176]
            assert plan['visual_check']['outline']
            assert row['freeze_price']['value'] == 0
            frame = read_image(SESSION/(row['frame_id']+'.png'))
            assert any(strict_match(crop_region(frame, rect, profile['reference_size']),
                                    [(True, template)], max_error=4)['value'] is True
                       for rect, template in refs)
            assert (output/plan['overlay']).is_file()
        else:
            assert plan['reasons'] and plan['target'] is None
    assert planned == [f'frame_{n:05d}' for n in (2, 3, 4, 5, 8, 11, 12, 13, 14, 15)]


@pytest.mark.parametrize('failure,reason', [
    ('focus', 'window_identity_changed'),
    ('stop', 'stop_requested'),
    ('age', 'plan_frame_outside_freshness_limit'),
    ('frame_id', 'plan_frame_or_window_binding_invalid'),
    ('pixels', 'plan_frame_or_window_binding_invalid'),
    ('coordinates', 'plan_freeze_geometry_or_coordinates_invalid'),
])
def test_safety_gates_on_recorded_freeze(failure, reason):
    frame_id = 'frame_00002'
    frame = read_image(SESSION/(frame_id+'.png'))
    report = json.loads((SESSION/(frame_id+'_report.json')).read_text(encoding='utf-8'))
    profile = json.loads((SESSION/'session.json').read_text(encoding='utf-8'))['profile']
    if failure == 'pixels':
        frame[0, 0, 0] ^= 1
    if failure == 'coordinates':
        report['ui_intent_validation']['intents'][0]['coordinates']['client_pixels'] = [10, 10]
    plan = freeze_plan(report, frame, profile, 'wrong' if failure == 'frame_id' else frame_id,
                       window_current=failure != 'focus', stopped=failure == 'stop',
                       source_age=7.1 if failure == 'age' else 2)
    assert plan['target'] is None and reason in plan['reasons']
