"""Shadow UI validation. This module produces evidence reports only."""
from collections import Counter
from hashlib import sha256
import json
import math
import cv2
from pathlib import Path
from typing import Literal, TypedDict

from .client_actions import contracts, value
from .diagnostic_execution import Calibration, center, inside, slot_geometry, preview
from .ui_freshness import MAX_RECHECK_AGE, MIN_TIMER_MARGIN
from .shop_purchase_cost import current_value, purchase_cost


Status = Literal['confirmed', 'blocked', 'unknown']
from .timing import MAX_AGE_SECONDS, recorded_age_limit
FREEZE_SOURCES = {'current_button_outline_cost', 'calibrated_enabled_control_template'}


class IntentResult(TypedDict):
    intent: str
    action: int
    status: Status
    evidence_status: Status
    evidence_sources: list[str]
    frame_id: str
    window_id: int | None
    coordinates: dict | None
    reasons: list[str]
    evidence_reasons: list[str]
    taverngym_mask_status: Status
    legacy_approved: bool
    age_only_status: Status
    freshness: str


def route_visibility(report, calibration, route, *, details=None, clearance=None):
    state = report['current_observation']
    clear = current_value(state.get('client_ui', {}).get('unobstructed', {}))
    if details is not None:
        details.update(global_clearance=clear, geometry_mapped=route is not None,
                       inspected_previews=[], reason='route_clearance_unconfirmed')
    if clear is False or state.get('transient_card_candidates'):
        if details is not None:
            details['reason'] = 'known_obstruction_or_pending_interaction'
        return 'blocked'
    if route is None:
        return 'unknown'
    start, end = (tuple(map(round, route[key]['client_pixels'])) for key in ('source', 'destination'))
    proof = current_value(clearance or {})
    route_confirmed = (
        isinstance(proof, dict) and bool(state.get('client_evidence_frame'))
        and proof.get('frame_sha256') == state.get('client_evidence_frame')
        and proof.get('source_pixels') == list(start) and proof.get('destination_pixels') == list(end)
        and all(proof.get(key) is True for key in ('source_visible', 'destination_visible', 'blocking_ui_excluded'))
        and bool(clearance.get('source')))
    for obstruction in report.get('card_previews', []):
        try:
            x,y,w,h = obstruction['bbox']
            sx, sy = calibration.width/1920, calibration.height/1080
            x,y,w,h = x*sx,y*sy,w*sx,h*sy
            if not all(math.isfinite(v) for v in (x,y,w,h)) or min(w,h) <= 0:
                return 'unknown'
            a,b,c,d = route['slot_rect']
            source = max(a,x) < min(a+c,x+w) and max(b,y) < min(b+d,y+h)
            target = inside(end,(x,y,w,h))
            corridor = cv2.clipLine((math.floor(x)-8, math.floor(y)-8, math.ceil(w)+17, math.ceil(h)+17),
                                    start, end)[0]
            if details is not None:
                details['inspected_previews'].append(dict(bbox=[x,y,w,h], source=source,
                                                          target=target, corridor=corridor))
            if source or target or corridor:
                if details is not None:
                    details['reason'] = 'preview_intersects_source_destination_or_corridor'
                return 'blocked'
        except (KeyError, TypeError, ValueError):
            return 'unknown'
    if clear is True or route_confirmed:
        if details is not None:
            details['reason'] = 'confirmed_ui_clearance' if clear is True else 'confirmed_frame_bound_route_clearance'
        return 'confirmed'
    if details is not None:
        possible = []
        sx, sy = calibration.width/1920, calibration.height/1080
        for x,y,w,h in report.get('possible_preview_boxes', []):
            if cv2.clipLine((round(x*sx),round(y*sy),round(w*sx),round(h*sy)),start,end)[0]:
                possible.append([x,y,w,h])
        details['possible_preview_corridor_hits'] = possible
        details['reason'] = ('possible_preview_on_route_unresolved' if possible else
                             'no_positive_current_ui_clearance')
    return 'unknown'


def buy_evidence(report, profile, calibration, token, window_id, *, image_only=False):
    """Use the current visual observation and a slot-specific interaction proof."""
    state = report['current_observation']
    fields = state.get('fields', {})
    hand = state.get('zones', {}).get('hand', {})
    gold_fact = fields.get('gold', {})
    gold = current_value(gold_fact)
    if isinstance(gold, list):
        gold = gold[0] if gold else None
    phase = current_value(state.get('phase', {}))
    unobstructed = state.get('client_ui', {}).get('unobstructed', {})
    cards = state.get('zones', {}).get('shop', {}).get('cards', [])
    slots = slot_geometry(state, profile, calibration)
    candidates = {c.get('slot', {}).get('value') for c in cards
                  if type(c.get('slot', {}).get('value')) is int and 0 <= c['slot']['value'] < 8}
    for slot in sorted(candidates):
        matches = [c for c in cards if c.get('slot', {}).get('value') == slot]
        negatives, missing = [], []

        def require(condition, reason):
            if not condition:
                missing.append(reason)

        if phase is None:
            missing.append('buy_shopping_phase_unknown')
        elif phase != 'shopping':
            negatives.append('buy_not_shopping')
        hand_count = current_value(hand.get('count', {}))
        hand_space = 'unknown'
        if type(hand_count) is int and hand_count >= 10:
            hand_space = 'blocked'
            negatives.append('buy_hand_full')
        elif type(hand_count) is int and 0 <= hand_count < 10:
            hand_space = 'confirmed'
        else:
            missing.append('buy_hand_space_unconfirmed')
        if len(matches) != 1:
            yield slot, negatives, missing+['buy_slot_ambiguous'], [], None, {}
            continue

        card = matches[0]
        presence = current_value(card.get('present', {}))
        if presence is False:
            negatives.append('buy_slot_empty')
        else:
            require(presence is True, 'buy_slot_presence_unconfirmed')
        pricing = purchase_cost(card, token, window_id)
        require(pricing['object_type'] != 'UNKNOWN', 'buy_object_type_unconfirmed')
        interaction = card.get('interaction', {}).get('buy_enabled', {})
        enabled = current_value(interaction)
        interaction_gaps = []
        if type(enabled) is not bool:
            interaction_gaps.append('buy_enabled_value_unconfirmed')
        if not interaction.get('source'):
            interaction_gaps.append('buy_enabled_source_missing')
        if not image_only and (window_id is None or interaction.get('window_id') != window_id):
            interaction_gaps.append('buy_enabled_window_binding_missing_or_mismatched')
        if not token or interaction.get('frame_sha256') != token:
            interaction_gaps.append('buy_enabled_frame_binding_missing_or_mismatched')
        bound = not interaction_gaps
        if bound and enabled is False:
            negatives.append('buy_interaction_disabled')
        cost = pricing['cost']
        if cost is None:
            if pricing['alternative_payment'] is not None:
                negatives.append('buy_alternative_payment_unsupported')
            else:
                missing.extend(['buy_live_cost_unconfirmed', pricing['cost_reason']])
        valid_gold = type(gold) is int and gold >= 0
        require(valid_gold, 'buy_current_gold_unconfirmed')
        if cost is not None and valid_gold and gold < cost:
            negatives.append('buy_insufficient_gold')

        route = None
        geometry = [r for r in slots if r['area'] == 'shop' and r.get('slot', {}).get('value') == slot]
        try:
            if len(geometry) != 1 or geometry[0]['status'] != 'confirmed' or current_value(card.get('slot', {})) != slot:
                raise ValueError('slot geometry')
            source_rect = geometry[0]['bbox_client']
            hand_rect = calibration.rect(profile['regions']['hand'])
            # Buying drops into a zone. An existing hand card does not occupy
            # a separate drop slot or reduce the validity of this point.
            start, end = ([round(v) for v in center(rect)] for rect in (source_rect, hand_rect))
            if not inside(start, source_rect) or not inside(end, hand_rect):
                raise ValueError('route endpoints')
            route = dict(source=calibration.point(start), destination=calibration.point(end),
                         slot_rect=source_rect, destination_zone='hand', destination_rect=hand_rect)
        except (KeyError, TypeError, ValueError):
            missing.append('buy_slot_or_hand_geometry_unconfirmed')
        route_details = {}
        clearance = state.get('client_ui', {}).get('buy_route_clearance', {}).get(str(slot))
        visibility = route_visibility(report, calibration, route, details=route_details, clearance=clearance)
        route_details['destination_in_hand_zone'] = route is not None
        if route is not None:
            end = route['destination']['client_pixels']
            hand_cards = [item for item in slots if item['area'] == 'hand' and item.get('bbox_client')]
            route_details['destination_over_hand_candidate'] = any(
                inside(end, item['bbox_client']) for item in hand_cards)
        if visibility == 'blocked':
            negatives.append('buy_obstruction_or_pending_interaction')
        else:
            require(visibility == 'confirmed', 'buy_route_visibility_unconfirmed')
        # The visible conditions can establish availability without an outline.
        # A conflicting or stale explicit interaction record still needs review.
        derived = not interaction and not negatives and not missing
        if derived:
            interaction_gaps = []
        elif not bound:
            missing.append('buy_current_slot_interaction_unconfirmed')
        sources = [fact.get('source') for fact in
                   (state.get('phase', {}), card.get('present', {}), card.get('kind', {}),
                    interaction, gold_fact, unobstructed, hand.get('count', {}))]
        sources.append(pricing['cost_source'])
        yield slot, negatives, missing, sources, route, dict(
            **pricing, gold=gold if valid_gold else None, route_visibility=visibility,
            route_evidence=route_details, hand_capacity_evidence=dict(
                status=hand_space, confirmed_count=hand_count, visible_count=hand.get('visible_count'),
                geometry_candidate=hand.get('geometry_candidate')),
            buy_availability=dict(status='confirmed' if derived or bound and enabled else
                                  'blocked' if bound else 'unknown',
                                  gaps=interaction_gaps,
                                  source='confirmed_visible_buy_conditions' if derived else interaction.get('source')),
            affordability='unknown' if not valid_gold or cost is None else 'sufficient' if gold >= cost else 'insufficient',
            identity=current_value(card.get('identity', {})),
            family=current_value(card.get('family', {})))


def card_intents(report, profile, calibration, legacy_contracts):
    state = report['current_observation']
    slots = slot_geometry(state, profile, calibration)
    for proof in legacy_contracts:
        name = proof['name']
        if name not in ('play', 'sell'):
            continue
        action, source = proof['action'], proof['target']
        missing = [reason for reason in proof['blockers']
                   if reason not in ('Brak dowodu braku modalu/zasloniecia',
                                     'Karta poza slotami; interakcja niezakonczona lub niepewna')]
        negatives, route = [], None
        if name == 'play':
            from .play_validation import check_play
            play = check_play(state, action)
            if play and play['status'] == 'illegal':
                negatives.extend(play['reasons'])
            board = state.get('zones', {}).get('board', {})
            board_slots = [item for item in slots if item['area'] == 'board' and item['status'] == 'confirmed']
            if current_value(board.get('complete', {})) is not True or len(board_slots) != current_value(board.get('count', {})):
                missing.append('play_board_geometry_incomplete')
        try:
            if name == 'sell' and 'sell' not in profile.get('client_targets', {}):
                raise ValueError('sell_target_geometry_unconfirmed')
            mapped = preview(state, profile, calibration, slots, action, ui_contract={'status': 'confirmed'})
        except (KeyError, TypeError, ValueError) as error:
            mapped = dict(status='unknown', reason=str(error))
        if mapped['status'] == 'mapped':
            points = mapped['plan']
            source_rect = next(item['bbox_client'] for item in slots if item['area'] == source['area']
                               and current_value(item['slot']) == source['slot'] and item['status'] == 'confirmed')
            route = dict(source=calibration.point(list(points['from'].values())),
                         destination=calibration.point(list(points['to'].values())), slot_rect=source_rect)
        else:
            missing.append(mapped['reason'])
        visibility = route_visibility(report, calibration, route)
        if visibility == 'blocked':
            negatives.append(f'{name}_route_obstructed')
        elif visibility == 'unknown':
            missing.append(f'{name}_route_visibility_unconfirmed')
        yield proof, negatives, missing, route, visibility


def compare_intents(report, frame, profile, frame_id, metadata, *, age_seconds,
                    window_current, archived=False, stopped=False, recheck=None,
                    recheck_age=None, image_only=False, max_age=None):
    if max_age is None:
        max_age = recorded_age_limit(report) if archived else MAX_AGE_SECONDS
    state = report['current_observation']
    metadata = {} if image_only else metadata or {}
    window = metadata.get('window', {})
    window_id = window.get('id')
    window_id = window_id if type(window_id) is int and window_id > 0 else None
    shot = metadata.get('screenshot', {})
    height, width = frame.shape[:2]
    calibration = Calibration(frame.shape, profile, metadata)
    token = sha256(frame.tobytes()).hexdigest()
    blocked, unknown, binding = [], [], []
    stale = False
    valid_age = (type(age_seconds) in (float, int)
                 and math.isfinite(age_seconds) and age_seconds >= 0)
    if image_only:
        pass
    elif age_seconds is None:
        unknown.append('frame_age_unknown')
    elif not valid_age or age_seconds > max_age:
        stale = True
    if stopped:
        blocked.append('stop_requested')
    if not image_only and window_current is False:
        blocked.append('window_identity_changed')
    if not image_only and (archived or window_current is None):
        unknown.append('current_window_not_checked')
    if not image_only and (window_id is None or 'hearthstone' not in str(window.get('title', '')).casefold()
                           or metadata.get('source') != 'foreground_client_mss_physical_pixels'):
        binding.append('capture_window_not_bound')
    if not calibration.valid or (not image_only and
            (calibration.origin is None or (shot.get('width'), shot.get('height')) != (width,height))):
        binding.append('capture_geometry_not_bound')
    if state.get('client_evidence_frame') != token:
        binding.append('ui_evidence_not_bound_to_pixels')

    phase = value(state.get('phase', {}))
    enabled = state.get('controls', {}).get('freeze', {}).get('enabled', {})
    price = state.get('fields', {}).get('freeze_price', {})
    freeze_blockers, freeze_unknown = [], []
    if phase is None:
        freeze_unknown.append('shopping_phase_unknown')
    elif phase != 'shopping':
        freeze_blockers.append('not_shopping')
    if state.get('transient_card_candidates'):
        freeze_blockers.append('card_outside_slot')
    if value(state.get('client_ui', {}).get('unobstructed', {})) is False:
        freeze_blockers.append('known_obstruction')
    if value(enabled) is False:
        freeze_blockers.append('freeze_disabled')
    elif (value(enabled) is not True or enabled.get('source') not in FREEZE_SOURCES
          or enabled.get('retained_from_memory')):
        freeze_unknown.append('freeze_enabled_evidence_missing')
    if (type(value(price)) is not int or value(price) != 0
            or price.get('source') not in {'current_control_cost_ocr', 'calibrated_button_cost_template'}
            or price.get('retained_from_memory')):
        freeze_unknown.append('freeze_zero_live_price_unconfirmed')
    coordinates = None
    try:
        if binding:
            raise ValueError('capture binding missing')
        point = center(calibration.rect(profile['controls']['freeze']))
        if not (0 <= round(point[0]) < width and 0 <= round(point[1]) < height):
            raise ValueError('rounded coordinate outside image')
        coordinates = calibration.point(point)
    except (KeyError, TypeError, ValueError):
        freeze_unknown.append('freeze_geometry_unavailable')

    mask = report.get('visible_actions', {}).get('values', [-1]*245)
    recommendation = report.get('recommendation', {})
    gate = report.get('execution_diagnostic', {'executor_gate_passed': False, 'reasons': []})

    def row(intent, action, negatives, missing, sources, point=None) -> IntentResult:
        evidence_status = 'unknown' if binding else 'blocked' if negatives else 'unknown' if missing else 'confirmed'
        status = 'blocked' if blocked else 'unknown' if binding else 'blocked' if negatives else 'unknown' if unknown or missing else 'confirmed'
        age_only_status = 'blocked' if stale else status
        freshness = 'original' if not stale else 'expired'
        freshness_reasons = []
        if stale:
            freshness_reasons.append('frame_age_outside_limit')
            if valid_age and not archived and intent == 'freeze' and status != 'blocked' and recheck is not None:
                timer = recheck.get('timer_seconds', {}).get('current')
                if (status == 'confirmed' and recheck['status'] == 'unchanged' and recheck['intent'] == intent
                        and recheck['source_sha256'] == token and recheck['current_sha256']
                        and recheck_age is not None and 0 <= recheck_age <= MAX_RECHECK_AGE
                        and type(timer) is int and timer - recheck_age > MIN_TIMER_MARGIN):
                    freshness = 'revalidated'
                    sources = [*sources, 'fresh_foreground_freeze_comparison']
                else:
                    status = 'unknown'
                    freshness = 'requires_new_analysis'
                    freshness_reasons += recheck['reasons'] or ['recheck_binding_or_freshness_unconfirmed']
            else:
                status = 'blocked'
        return dict(intent=intent, action=action, status=status, evidence_status=evidence_status,
                    evidence_sources=[s for s in sources if s], frame_id=frame_id,
                    window_id=window_id, coordinates=point,
                    reasons=blocked+unknown+binding+negatives+missing+freshness_reasons,
                    evidence_reasons=binding+negatives+missing,
                    age_only_status=age_only_status, freshness=freshness,
                    taverngym_mask_status={-1: 'unknown', 0: 'blocked', 1: 'confirmed'}[mask[action]],
                    legacy_approved=recommendation.get('action') == action and gate['executor_gate_passed'])

    intents = [row('freeze', 2, freeze_blockers, freeze_unknown,
                   [state.get('phase', {}).get('source'), enabled.get('source'), price.get('source'),
                    metadata.get('source')], coordinates)]
    for slot, negatives, missing, sources, route, details in buy_evidence(
            report, profile, calibration, token, window_id, image_only=image_only):
        buy = row('buy', 8+slot, negatives, missing, sources, route if not binding else None)
        buy.update(slot=slot, **details)
        intents.append(buy)
    for proof, negatives, missing, route, visibility in card_intents(report, profile, calibration, contracts(state)):
        item = row(proof['name'], proof['action'], negatives, missing, [proof['source']], route if not binding else None)
        source_slot = proof['target']['slot']
        price = proof['price']
        if proof['name'] == 'play':
            cards = state.get('zones', {}).get('hand', {}).get('cards', [])
            matches = [card for card in cards if current_value(card.get('slot', {})) == source_slot]
            price = current_value(matches[0].get('cost', {})) if len(matches) == 1 else None
            if type(price) is not int or price < 0:
                item['reasons'].append('play_current_cost_unconfirmed')
                if item['status'] == 'confirmed':
                    item['status'] = 'unknown'
        item.update(slot=source_slot, cost=price, route_visibility=visibility,
                    position=proof['target'].get('position'))
        intents.append(item)

    effects = {'freeze': 'frozen_toggle', 'buy': 'shop_to_hand', 'play': 'hand_to_board', 'sell': 'board_to_tavern'}
    areas = {'freeze': 'control:freeze', 'buy': 'shop', 'play': 'hand', 'sell': 'board'}
    for item in intents:
        name = item['intent']
        item['contract'] = dict(name=name, action=item['action'], status=item['status'],
                                frame_token=token, frame_id=frame_id, window_id=window_id,
                                sources=item['evidence_sources'], blockers=item['reasons'],
                                target=dict(area=areas[name], slot=item.get('slot'), position=item.get('position'),
                                            coordinates=item['coordinates']),
                                price=0 if name == 'freeze' else item.get('cost'), expected_effect=effects[name])
        if image_only:
            item['contract']['scope'] = 'offline_image_pixels'

    differences = []
    mask_counts = Counter()
    approvals = 0
    for intent in intents:
        action = intent['action']
        native_status = intent['taverngym_mask_status']
        mask_counts[native_status] += 1
        old_approved = intent['legacy_approved']
        approvals += old_approved
        mask_differs = intent['status'] != native_status
        plan_differs = (intent['status']=='confirmed') != old_approved
        visual_differs = intent['evidence_status'] == 'confirmed' and not old_approved
        if mask_differs or plan_differs or visual_differs:
            reasons = list(intent['reasons'])
            if mask_differs:
                reasons.append('partial_mask_status_differs')
            if plan_differs:
                reasons.append('legacy_plan_approval_differs')
            if visual_differs:
                reasons.append('visual_evidence_vs_legacy_gate')
            differences.append(dict(action=action, intent=intent['intent'], ui_status=intent['status'],
                ui_evidence_status=intent['evidence_status'], taverngym_mask_status=native_status,
                legacy_approved=old_approved, reasons=reasons,
                legacy_reason=recommendation.get('reason'),
                legacy_gate_reasons=gate['reasons']))
    return dict(scope='offline_image' if image_only else 'archived_capture' if archived else 'current_capture',
                age_seconds=age_seconds, recheck_age_seconds=recheck_age,
                recheck=recheck, intents=intents, differences=differences,
                mask_status_counts=dict(mask_counts), legacy_approved_intents=approvals,
                legacy_plan_approved=gate['executor_gate_passed'],
                input_sent=False, execution_allowed=False)


def summarize_intents(comparisons):
    counts = Counter(confirmed=0, unknown=0, blocked=0)
    evidence = Counter(confirmed=0, unknown=0, blocked=0)
    freeze, differences, legacy, mask = Counter(), Counter(), Counter(), Counter()
    age_only, freshness, recheck_reasons = Counter(), Counter(), Counter()
    legacy_approvals = difference_count = legacy_frames = 0
    buy_intents = []
    for comparison in comparisons:
        if comparison.get('recheck'):
            recheck_reasons.update(comparison['recheck']['reasons'])
        for intent in comparison['intents']:
            age_only[intent.get('age_only_status', intent['status'])] += 1
            freshness[intent.get('freshness', 'unreported')] += 1
            counts[intent['status']] += 1
            evidence[intent['evidence_status']] += 1
            if intent['intent'] == 'buy':
                buy_intents.append(intent)
            if intent['intent'] == 'freeze':
                freeze[intent['status']] += 1
                freeze['evidence_'+intent['evidence_status']] += 1
                freeze['taverngym_mask_'+intent['taverngym_mask_status']] += 1
        for diff in comparison['differences']:
            differences.update(set(diff['reasons']))
            if diff['legacy_reason']:
                legacy[diff['legacy_reason']] += 1
        mask.update(comparison.get('mask_status_counts', {}))
        legacy_approvals += comparison.get('legacy_approved_intents', 0)
        legacy_frames += comparison['legacy_plan_approved']
        difference_count += len(comparison['differences'])
    return dict(status_counts=dict(counts), evidence_counts=dict(evidence),
                buy_diagnostics=summarize_buy_evidence(buy_intents),
                age_only_status_counts=dict(age_only), freshness_counts=dict(freshness),
                recheck_reasons=dict(recheck_reasons),
                freeze=dict(freeze), difference_reasons=dict(differences),
                legacy_reasons_on_differences=dict(legacy), taverngym_mask_counts=dict(mask),
                difference_count=difference_count, legacy_approved_frames=legacy_frames,
                legacy_approved_intents=legacy_approvals)


def summarize_buy_evidence(intents):
    price, modifiers, availability, gaps, blockers = (Counter() for _ in range(5))
    for intent in intents:
        price['confirmed' if intent.get('cost') is not None else 'unknown'] += 1
        modifiers[intent.get('modifier_status', 'unknown')] += 1
        interaction = intent.get('buy_availability', {})
        availability[interaction.get('status', 'unknown')] += 1
        gaps.update(interaction.get('gaps', []))
        if intent['status'] != 'confirmed':
            blockers.update(set(intent['reasons']))
    return dict(price=dict(price), modifiers=dict(modifiers), availability=dict(availability),
                availability_gaps=dict(gaps), blocker_counts=dict(blockers.most_common()))


def summarize_buy_by_type(intents):
    return {kind: summarize_buy_evidence(row for row in intents if row.get('object_type', 'UNKNOWN') == kind)
            for kind in ('MINION', 'SPELL', 'UNKNOWN')}


def replay_session(session):
    """Audit stored recognition against the original, lossless capture."""
    from .capture import read_image

    profile = json.loads((session / 'session.json').read_text(encoding='utf-8'))['profile']
    comparisons = []
    for path in sorted(session.glob('frame_?????_report.json')):
        report = json.loads(path.read_text(encoding='utf-8'))
        frame_id = path.stem.removesuffix('_report')
        frame = read_image(session / (frame_id + '.png'))
        comparisons.append(compare_intents(
            report, frame, profile, frame_id, report.get('capture_metadata'),
            age_seconds=report.get('frame_age_seconds'), window_current=None, archived=True))
    if not comparisons:
        raise ValueError(f'No frame reports in {session}')
    return dict(frames=comparisons, summary=summarize_intents(comparisons))


if __name__ == '__main__':
    from argparse import ArgumentParser

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--session', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = replay_session(args.session)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2))
