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


def test_shadow_waits_for_late_effect_and_blocks_stale_plans():
    report = fixture()
    report['current_observation']['fields']['frozen'] = fact(False, 'confirmed')
    cycle = ShadowCycle()
    assert cycle.update(report, 'frame_00002', 'a', window_current=True)['plan']
    uncertain = cycle.update(report, 'frame_00003', 'b', window_current=True)
    assert uncertain['plan'] is None and cycle.pending
    report['current_observation']['fields']['frozen'] = fact(True, 'confirmed')
    assert cycle.update(report, 'frame_00004', 'c', window_current=True)['previous_plan_verification']['status'] == 'confirmed'
    report['ui_intent_validation']['age_seconds'] = 7.01
    assert ShadowCycle().update(report, 'frame_00002', 'd', window_current=True)['plan'] is None


def test_offline_wait_keeps_lower_ranked_freeze_visible_and_rejects_stale_binding():
    from hs_observer.shadow_cycle import offline_choice
    report = fixture()
    report['live_frame'] = False
    report['ui_intent_plan']['scope'] = 'offline_image_pixels'
    report['move_report']['selection'] = dict(selected=dict(action=0,status='diagnostic_legal_ui_proposal'),
        ranking=[dict(rank=1,action=0),dict(rank=2,action=2)])
    result = offline_choice(report,'frame_00002')
    assert result['action'] == 0 and result['reason'] == 'wait_outranks_available_plan'
    report['ui_intent_plan']['contract']['frame_token'] = 'wrong'
    assert offline_choice(report,'frame_00002')['reason'] == 'only_wait_confirmed'


def test_reviewed_refresh_geometry_participates_in_offline_ranking():
    from hs_observer.shadow_cycle import offline_control_plans, offline_choice
    report=fixture()
    report.update(live_frame=False,card_previews=[])
    state=report['current_observation']
    state['transient_card_candidates'] = []
    state['controls']['refresh']['enabled']=fact(True,'confirmed',source='current_button_outline_cost')
    state['fields'].update(gold=fact([1,9],'confirmed'), refresh_price=fact(1,'confirmed'))
    profile=dict(reference_size=[1920,1080], controls=dict(refresh=[1072,104,104,144]))
    report['offline_control_plans']=offline_control_plans(report,'frame_3',(1080,1920,3),profile)
    report['move_report']['selection']=dict(selected=dict(action=0,status='diagnostic_legal_ui_proposal'),
        ranking=[dict(rank=1,action=1),dict(rank=2,action=0)])
    assert offline_choice(report,'frame_3')['action']==1
    state['fields']['gold']=fact([0,9],'confirmed')
    assert not offline_control_plans(report,'frame_3',(1080,1920,3),profile)


def test_three_distinct_inconclusive_frames_end_verification_without_another_plan():
    report = fixture()
    report['current_observation']['fields']['frozen'] = fact(False, 'confirmed')
    cycle = ShadowCycle()
    assert cycle.update(report, 'frame_00002', 'start', window_current=True)['plan']
    for digest in ('a','a','b'):
        step = cycle.update(report, 'next', digest, window_current=True)
        assert step['previous_plan_verification'] is None and cycle.pending
    last = cycle.update(report, 'next', 'c', window_current=True)
    assert 'resync_after_unverified_effect' in last['reasons']
    assert last['plan'] is None and cycle.pending is None
