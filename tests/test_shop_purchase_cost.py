import pytest

from hs_observer.knowledge import fact
from hs_observer.shop_purchase_cost import purchase_cost


def confirmed(value, source='screen'):
    return fact(value, 'confirmed', source=source)


def modifiers(**value):
    return {**confirmed(dict(complete=True, **value)), 'window_id': 7, 'frame_sha256': 'current'}


@pytest.mark.parametrize('modifier,expected', [
    (modifiers(applies=False), 3),
    (modifiers(applies=True, delta=-2), 1),
    (modifiers(applies=True, delta=2), 5),
    (modifiers(applies=True), None),
    (modifiers(applies=None, delta=-2), None),
    ({**modifiers(applies=False), 'frame_sha256': 'old'}, None),
    ({}, None),
])
def test_minion_cost_uses_only_a_complete_current_modifier_snapshot(modifier, expected):
    result = purchase_cost({'kind': confirmed('minion'), 'purchase_cost_modifier': modifier}, 'current', 7)
    assert result['object_type'] == 'MINION'
    assert result['base_cost'] == 3
    assert result['cost'] == expected
    assert result['modifier_status'] == (
        'unknown' if expected is None else 'confirmed_absent' if expected == 3 else 'confirmed_applied')


@pytest.mark.parametrize('printed', [0, 2, 5])
def test_spell_catalog_and_current_prices(printed):
    spell = dict(kind=confirmed('tavern_spell'), identity=confirmed(f'spell-{printed}'),
                 catalog_cost=confirmed(printed, 'cached_bg_catalog'))
    pricing = purchase_cost(spell, 'current', 7)
    assert pricing['object_type'] == 'SPELL' and pricing['base_cost'] == printed
    assert pricing['cost'] is None
    spell['purchase_cost_modifier'] = modifiers(applies=False)
    assert purchase_cost(spell, 'current', 7)['cost'] == printed
    spell['cost'] = confirmed(printed+1, 'visible_shop_price_badge')
    assert purchase_cost(spell, 'current', 7)['cost'] == printed+1
    spell['identity'] = fact()
    assert purchase_cost(spell, 'current', 7)['base_cost'] is None


def test_unknown_type_and_direct_minion_price():
    card = dict(kind=fact('minion', 'uncertain'), cost=confirmed(2, 'current_shop_price_ocr'))
    unknown = purchase_cost(card, 'current', 7)
    assert unknown['object_type'] == 'UNKNOWN'
    assert unknown['base_cost'] is unknown['cost'] is None
    card['kind'] = confirmed('minion')
    live = purchase_cost(card, 'current', 7)
    assert live['base_cost'] == 3 and live['cost'] == 2
    assert live['modifier_status'] == 'unknown'


def test_current_alternative_currency_cannot_be_compared_to_gold():
    card = dict(kind=confirmed('minion'), cost=confirmed(2, 'current_shop_price_ocr'),
                purchase_currency={**confirmed('health'), 'frame_sha256': 'current', 'window_id': 7})
    result = purchase_cost(card, 'current', 7)
    assert result['base_cost'] == 3 and result['cost'] is None
    assert result['alternative_payment'] == 'health'
    assert result['cost_reason'] == 'buy_alternative_payment_unsupported'
    assert purchase_cost(card, 'later', 7)['cost'] == 2
