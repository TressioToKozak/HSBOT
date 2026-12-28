import json

import numpy as np
import pytest

from hs_observer.capture import read_image
from hs_observer.knowledge import fact
from hs_observer.ui_intent_plan import audit_session, buy_overlay, buy_plans
from hs_observer.ui_intent_validator import compare_intents
from test_ui_intent_plan import SESSION


def test_archived_buy_decisions_and_freeze(tmp_path):
    report = audit_session(SESSION, tmp_path/'audit')
    assert len(report['frames']) == 16
    assert report['ui_buy_plan_counts'] == {'blocked': 5, 'unknown': 69}
    assert report['ui_buy_reasons']['buy_live_cost_unconfirmed'] == 74
    assert report['ui_buy_reasons']['buy_current_slot_interaction_unconfirmed'] == 74
    assert report['buy_difference_count'] == 5
    assert report['ui_plan_counts'] == {'planned': 10, 'unknown': 6}
    assert report['legacy_approved'] == 0
    assert all(buy['target'] is None for row in report['frames'] for buy in row['ui_buy_intent_plans'])
    assert report['buy_diagnostics']['availability'] == {'unknown': 74}
    assert report['buy_diagnostics']['modifiers'] == {'unknown': 74}
    frame = report['frames'][1]
    target = next(row for row in frame['buy_evidence'] if row['action'] == 9)
    assert target['status'] == target['route_visibility'] == 'unknown'
    assert 'buy_obstruction_or_pending_interaction' not in target['reasons']
    assert {'buy_object_type_unconfirmed', 'buy_live_cost_unconfirmed'} <= set(target['reasons'])


def test_known_spell_prices_do_not_hide_other_blockers(tmp_path):
    session = SESSION.parents[1] / 'real_pixels_live' / '20261106_104700_9843bd6d'
    report = audit_session(session, tmp_path/'spell_prices')
    cases = report['buy_cases_with_current_price']
    assert [row['frame_id'] for row in cases] == [f'frame_{n:05d}' for n in range(4, 9)]
    for row in cases:
        assert row['cost'] == 1 and row['gold'] == 0
        assert row['modifier_status'] == 'unknown'
        assert row['affordability'] == 'insufficient'
        assert row['buy_availability']['status'] == 'unknown'
        assert {'buy_current_slot_interaction_unconfirmed', 'buy_route_visibility_unconfirmed',
                'buy_insufficient_gold', 'frame_age_outside_limit', 'current_window_not_checked'} <= set(row['reasons'])


@pytest.mark.parametrize('fault,status,reason', [
    ('none', 'planned', None),
    ('without_outline', 'planned', None),
    ('occupied_drop_zone', 'planned', None),
    ('hand_0', 'planned', None),
    ('hand_5', 'planned', None),
    ('hand_9', 'planned', None),
    ('discount', 'planned', None),
    ('spell', 'planned', None),
    ('catalog_cost', 'unknown', 'buy_live_cost_unconfirmed'),
    ('gold', 'blocked', 'buy_insufficient_gold'),
    ('old_proof', 'unknown', 'buy_current_slot_interaction_unconfirmed'),
    ('disabled', 'blocked', 'buy_interaction_disabled'),
    ('wrong_window', 'unknown', 'buy_current_slot_interaction_unconfirmed'),
    ('occlusion', 'blocked', 'buy_obstruction_or_pending_interaction'),
    ('full_hand', 'blocked', 'buy_hand_full'),
    ('unknown_type', 'unknown', 'buy_object_type_unconfirmed'),
    ('bad_geometry', 'unknown', 'buy_slot_or_hand_geometry_unconfirmed'),
    ('expired', 'unknown', 'plan_frame_outside_freshness_limit'),
    ('stop', 'blocked', 'stop_requested'),
    ('focus', 'blocked', 'window_identity_changed'),
])
def test_buy_gates_with_explicit_test_evidence(fault, status, reason):
    # Controlled facts on a saved pixel frame. This is not proof of a real Buy.
    frame_id = 'frame_00003'
    frame = read_image(SESSION/(frame_id+'.png'))
    report = json.loads((SESSION/(frame_id+'_report.json')).read_text(encoding='utf-8'))
    profile = json.loads((SESSION/'session.json').read_text(encoding='utf-8'))['profile']
    metadata = report['capture_metadata']
    state = report['current_observation']
    card = state['zones']['shop']['cards'][0]
    card.update(slot=fact(0, 'confirmed'), present=fact(True, 'confirmed'), kind=fact('minion', 'confirmed'),
                identity=fact(), family=fact('test-family', 'confirmed'),
                cost=fact(3, 'confirmed', source='cached_bg_catalog' if fault == 'catalog_cost' else 'current_shop_price_ocr'))
    card['interaction'] = {'buy_enabled': {
        **fact(fault != 'disabled', 'confirmed', source='test_direct_ui_signal'),
        'window_id': 123 if fault == 'wrong_window' else metadata['window']['id'],
        'frame_sha256': 'prior' if fault == 'old_proof' else state['client_evidence_frame']}}
    counts = {'hand_0': 0, 'occupied_drop_zone': 1, 'hand_5': 5, 'hand_9': 9, 'full_hand': 10}
    if fault == 'without_outline' or fault in counts:
        card.pop('interaction')
    if fault == 'discount':
        card['cost'] = fact()
        card['purchase_cost_modifier'] = {
            **fact(dict(complete=True, applies=True, delta=-1), 'confirmed'),
            'frame_sha256': state['client_evidence_frame'], 'window_id': metadata['window']['id']}
    elif fault == 'spell':
        card.update(kind=fact('tavern_spell', 'confirmed'),
                    cost=fact(5, 'confirmed', source='visible_shop_price_badge'))
    state['client_ui']['unobstructed'] = fact(fault != 'occlusion', 'confirmed')
    if fault in counts:
        count = counts[fault]
        state['zones']['hand'] = dict(count=fact(count, 'confirmed'), cards=[
            dict(slot=fact(index, 'confirmed'), present=fact(True, 'confirmed'), bbox=[460, 30, 140, 100])
            for index in range(count)])
    if fault == 'unknown_type':
        card['kind'] = fact()
    state['fields']['gold'] = fact([2 if fault == 'gold' else 6, 10], 'confirmed')
    if fault == 'bad_geometry':
        card['bbox'] = [-1, 0, 10, 10]
    report['ui_intent_validation'] = compare_intents(
        report, frame, profile, frame_id, metadata, age_seconds=1, window_current=True)
    intent = next(row for row in report['ui_intent_validation']['intents']
                  if row['intent'] == 'buy' and row['slot'] == 0)
    if fault == 'catalog_cost':
        assert intent['cost'] is None and intent['buy_availability']['status'] == 'confirmed'
    elif fault == 'disabled':
        assert intent['cost'] == 3 and intent['buy_availability']['status'] == 'blocked'
    elif fault == 'without_outline':
        assert intent['buy_availability']['source'] == 'confirmed_visible_buy_conditions'
    if fault in counts:
        assert intent['route_evidence']['destination_in_hand_zone']
        assert intent['route_evidence']['destination_over_hand_candidate'] == (counts[fault] > 0)
        assert intent['route_visibility'] == 'confirmed'
        assert intent['hand_capacity_evidence']['status'] == ('blocked' if fault == 'full_hand' else 'confirmed')
    plan = next(plan for plan in buy_plans(
        report, frame, profile, frame_id, window_current=fault != 'focus', stopped=fault == 'stop',
        source_age=7.01 if fault == 'expired' else 1) if plan['slot'] == 0)
    assert plan['status'] == status
    assert not plan['input_sent'] and not plan['execution_allowed']
    if reason:
        assert reason in plan['reasons'] and plan['target'] is None
    else:
        assert plan['target']['cost'] == {'discount': 2, 'spell': 5}.get(fault, 3)
        assert plan['target']['gold'] == 6
        assert plan['target']['family'] == 'test-family' and plan['target']['identity'] is None
        assert not np.array_equal(buy_overlay(frame, plan), frame)
        assert not report['execution_diagnostic']['executor_gate_passed']
