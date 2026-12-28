"""Resolve a shop object's base price separately from its payable price."""
from .client_actions import value


LIVE_PRICE_SOURCES = {'visible_shop_price_badge', 'current_shop_price_ocr',
                      'calibrated_shop_price_template'}


def current_value(reading):
    return None if reading.get('retained_from_memory') else value(reading)


def modifier_status(reading, frame_token, window_id):
    modifier = current_value(reading)
    if modifier is None:
        return 'unknown', None, 'modifier_observation_missing_or_unconfirmed'
    if (not frame_token or window_id is None or reading.get('frame_sha256') != frame_token
            or reading.get('window_id') != window_id):
        return 'unknown', None, 'modifier_observation_not_bound_to_capture'
    if not isinstance(modifier, dict) or modifier.get('complete') is not True:
        return 'unknown', None, 'modifier_observation_incomplete'
    applies, delta = modifier.get('applies'), modifier.get('delta')
    if applies is False and (delta is None or type(delta) is int and delta == 0):
        return 'confirmed_absent', 0, None
    if applies is True and type(delta) is int:
        return 'confirmed_applied', delta, None
    return 'unknown', None, 'modifier_value_or_application_unconfirmed'


def purchase_cost(card, frame_token, window_id):
    kind = current_value(card.get('kind', {}))
    object_type = {'minion': 'MINION', 'spell': 'SPELL', 'tavern_spell': 'SPELL'}.get(kind, 'UNKNOWN')
    base_cost = None
    if object_type == 'MINION':
        base_cost = 3
    elif object_type == 'SPELL':
        catalog = card.get('catalog_cost', {})
        printed = current_value(catalog)
        identity = current_value(card.get('identity', {}))
        if (isinstance(identity, str) and identity and catalog.get('source') == 'cached_bg_catalog'
                and type(printed) is int and printed >= 0):
            base_cost = printed

    status, delta, reason = modifier_status(card.get('purchase_cost_modifier', {}), frame_token, window_id)
    reading = card.get('cost', {})
    currency_fact = card.get('purchase_currency', {})
    currency = current_value(currency_fact)
    # A known alternative payment method must not become a gold-priced plan.
    alternate_currency = (isinstance(currency, str) and currency != 'gold'
                          and bool(frame_token) and window_id is not None
                          and currency_fact.get('frame_sha256') == frame_token
                          and currency_fact.get('window_id') == window_id)
    result = dict(object_type=object_type, base_cost=base_cost, cost=None,
                  cost_source=None, cost_reason='buy_cost_object_type_unknown',
                  modifier_status=status, modifier_delta=delta, modifier_reason=reason,
                  price_evidence_status=reading.get('status', 'unknown'),
                  price_evidence_source=reading.get('source'),
                  alternative_payment=currency if alternate_currency else None)
    if object_type == 'UNKNOWN':
        return result
    if alternate_currency:
        return dict(result, cost_reason='buy_alternative_payment_unsupported')
    live = current_value(reading)
    if type(live) is int and live >= 0 and reading.get('source') in LIVE_PRICE_SOURCES:
        return dict(result, cost=live, cost_source=reading['source'], cost_reason=None)
    if base_cost is None:
        return dict(result, cost_reason='buy_spell_base_cost_unconfirmed')

    if delta is None:
        if reason == 'modifier_value_or_application_unconfirmed':
            return dict(result, cost_reason='buy_cost_modifier_value_or_application_unconfirmed')
        return dict(result, cost_reason='buy_cost_modifier_scope_unconfirmed')
    if base_cost + delta < 0:
        return dict(result, cost_reason='buy_cost_modifier_result_invalid')
    return dict(result, cost=base_cost + delta,
                cost_source='base_and_confirmed_purchase_modifiers', cost_reason=None)
