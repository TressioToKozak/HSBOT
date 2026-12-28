from copy import deepcopy
import json

import pytest

from hs_observer.capture import read_image
from hs_observer.client_actions import current_contract, verify_effect
from hs_observer.knowledge import fact
from hs_observer.ui_intent_plan import card_plans
from hs_observer.ui_intent_validator import compare_intents
from test_ui_intent_plan import SESSION


def known(value):
    return fact(value, 'confirmed')


def card(kind, price):
    return dict(slot=known(0), present=known(True), kind=known(kind), identity=known('exact'),
                bbox=[450,30,120,150], cost=fact(price,'confirmed',source='visible_shop_price_badge'),
                locked=known(0), unplayable=known(False),
                interaction=dict(play_enabled=known(True), requires_target=known(False), sell_enabled=known(True)))


def zone(cards):
    return dict(cards=cards, count=known(len(cards)), complete=known(True))


@pytest.mark.parametrize('name,action,source,dest,price,delta', [
    ('buy', 8, 'shop', 'hand', 2, -2),
    ('play', 46, 'hand', 'board', 0, 0),
    ('sell', 16, 'board', None, 0, 1),
])
@pytest.mark.parametrize('image_only', [False, True])
def test_same_contract_plans_and_verifies(name, action, source, dest, price, delta, image_only):
    frame_id = 'frame_00002'
    frame = read_image(SESSION/(frame_id+'.png'))
    report = json.loads((SESSION/(frame_id+'_report.json')).read_text(encoding='utf-8'))
    profile = json.loads((SESSION/'session.json').read_text(encoding='utf-8'))['profile']
    profile['client_targets'] = {'sell': [890,100,145,170]}
    report['card_previews'] = []
    before = report['current_observation']
    before['client_ui']['unobstructed'] = known(True)
    before['fields']['gold'] = known(5)
    before['zones'] = {area: zone([]) for area in ('shop','hand','board')}
    item = card('tavern_spell' if name == 'buy' else 'minion', price)
    if name == 'play':
        item['bbox'] = [450, 0, 120, 120]
    before['zones'][source] = zone([item])
    if name == 'buy':
        assert current_contract(before, action)['status'] == 'unknown'
    report['ui_intent_validation'] = compare_intents(
        report, frame, profile, frame_id, report['capture_metadata'],
        age_seconds=None if image_only else 1, window_current=None if image_only else True,
        image_only=image_only)
    plan = next(p for p in card_plans(report, frame, profile, frame_id,
                                    window_current=None if image_only else True,
                                    source_age=None if image_only else 1, image_only=image_only)
                if p['action'] == action)
    assert plan['status'] == 'planned', plan['reasons']
    assert not plan['execution_allowed']
    if image_only:
        assert plan['window_id'] is None
        assert plan['target']['source']['screen_logical'] is None
        assert plan['contract']['scope'] == 'offline_image_pixels'
    after = deepcopy(before)
    after['fields']['gold'] = known(5+delta)
    after['zones'][source] = zone([])
    if dest:
        after['zones'][dest] = zone([item])
    assert verify_effect(before, after, action, ui_contract=plan['contract'])['status'] == 'confirmed'
    assert verify_effect(before, before, action, ui_contract=plan['contract'])['status'] == 'unknown'
