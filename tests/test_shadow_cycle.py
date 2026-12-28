import json
from pathlib import Path

from hs_observer.knowledge import fact
from hs_observer.shadow_cycle import ShadowCycle


def fixture():
    path = (Path(__file__).resolve().parents[1]/'runs'/'ui_freshness_live_dry_run'
            /'20261107_085007_f37a39be'/'frame_00002_report.json')
    report = json.loads(path.read_text(encoding='utf-8'))
    report['ui_intent_plan'] = dict(intent='freeze', status='planned', frame_id='frame_00002',
                                    target={'kind': 'click_preview'}, contract=dict(
                                        status='confirmed', action=2, frame_token=report['current_observation']['client_evidence_frame'],
                                        price=0, target={'slot': None}, expected_effect='frozen_toggle'))
    return report


def test_saved_frame_does_not_authorize_even_a_mapped_plan():
    report = fixture()
    report['live_frame'] = False
    cycle = ShadowCycle()
    result = cycle.update(report, 'frame_00002', 'source', window_current=None)
    assert sum(result['action_status_counts'].values()) == 245
    assert not result['input_sent'] and result['plan'] is None
    assert 'archived_capture_no_current_window_or_freshness' in result['reasons']
    assert cycle.summary()['plans_prepared'] == 0


def test_shadow_plan_requires_new_frame_and_never_attributes_an_effect():
    report = fixture()
    # Exercise the lifecycle on a saved state with controlled live metadata
    # and a simulated Freeze toggle. No transport is available.
    report['current_observation']['fields']['frozen'] = fact(False, 'confirmed')
    cycle = ShadowCycle()
    first = cycle.update(report, 'frame_00002', 'source', window_current=True)
    assert first['plan']['action'] == 2
    assert not first['plan']['execution_allowed']
    duplicate = cycle.update(report, 'frame_00002', 'source', window_current=True)
    assert duplicate['previous_plan_verification'] is None and duplicate['plan'] is None
    report['current_observation']['fields']['frozen'] = fact(True, 'confirmed')
    next_frame = cycle.update(report, 'frame_00003', 'different', window_current=True)
    assert next_frame['previous_plan_verification']['status'] == 'confirmed'
    assert next_frame['previous_plan_verification']['attribution'] == 'unknown_no_input_sent'
    assert cycle.summary()['plans_prepared'] == 1
