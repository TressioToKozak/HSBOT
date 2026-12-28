import copy
from hs_observer.session_guard import ObservationGuard,replay_images,semantic_digest
from hs_observer.knowledge import fact


def state(gold=3,card='A'):
    def f(v):return fact(v,'confirmed',source='offline_contract_fixture')
    return dict(phase=f('shopping'),fields=dict(gold=f(gold),refresh_price=f(1)),client_evidence_frame='fixture',
        controls=dict(refresh=dict(enabled=f(True))),zones=dict(shop=dict(complete=f(True),cards=[dict(identity=f(card))])))


def selection():return dict(selected=dict(action=1,status='diagnostic_legal_action'))


def test_duplicate_images_and_animation_never_repeat_an_active_advisory():
    guard=ObservationGuard();s=state()
    assert guard.update(s,selection(),'one',0)['new_advisory']
    assert guard.update(s,selection(),'one',1)['status']=='duplicate_frame'
    assert not guard.update(s,selection(),'animation',2)['new_advisory']
    assert guard.update(s,selection(),'animation',20)['status']=='stale_frame_hold'


def test_correlated_effect_is_not_claimed_as_execution():
    guard=ObservationGuard();guard.update(state(),selection(),'one',0)
    report=guard.update(state(2,'B'),selection(),'two',1)
    assert report['compatible_observed_effect']
    assert report['attribution']=='unknown_no_input_sent'
    assert not report['executed'] and not report['input_sent']


def test_duplicate_frame_cannot_confirm_state_changes_injected_into_payload():
    guard=ObservationGuard();guard.update(state(),selection(),'same',0)
    result=guard.update(state(2,'B'),selection(),'same',1)
    assert 'effect_verification' not in result and not result['executed']


def test_timeout_unknown_phase_clock_and_terminal_are_safe():
    guard=ObservationGuard();guard.update(state(),selection(),'one',10)
    assert guard.update(state(),selection(),'two',30)['status']=='uncertainty_hold'
    assert guard.update(state(),selection(),'three',5)['status']=='uncertainty_hold'
    s=state();s['phase']=fact('combat','confirmed')
    assert guard.update(s,selection(),'four',31)['status']=='observe_combat'
    s['phase']=fact('game_over','confirmed')
    assert guard.update(s,selection(),'five',32)['status']=='complete'


def test_raw_proposal_is_not_accepted_by_lifecycle():
    result=ObservationGuard().update(state(),dict(selected=dict(action=1,status='unverified_proposal')),'one',0)
    assert not result['new_advisory']


def test_replay_filters_generated_images_and_uses_numeric_frame_order(tmp_path):
    for name in ['frame_00002.png','frame_00001.png','frame_00001_panel.png','frame_00001_failure_gold.png','latest_panel.png']:
        (tmp_path/name).write_bytes(b'fixture')
    assert [p.name for p in replay_images(tmp_path)]==['frame_00001.png','frame_00002.png']


def test_semantic_digest_ignores_timestamps_and_evidence():
    s=state();other=copy.deepcopy(s);other['fields']['gold']['evidence']=[{'debug':'changed'}]
    other['fields']['gold']['observed_at']='later'
    assert semantic_digest(s)==semantic_digest(other)
