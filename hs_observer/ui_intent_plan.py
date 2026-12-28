"""Diagnostic Freeze target, deliberately separate from executable mouse plans."""
from hashlib import sha256

import cv2

from .client_actions import control_outline
from .diagnostic_execution import Calibration, center, inside
from .ui_freshness import MAX_RECHECK_AGE, MIN_TIMER_MARGIN
from .timing import recorded_age_limit
from .ui_intent_validator import (MAX_AGE_SECONDS, compare_intents,
                                  summarize_buy_by_type, summarize_buy_evidence)


def buy_plans(report, frame, profile, frame_id, *, window_current, stopped=False,
              source_age=None, image_only=False):
    return card_plans(report, frame, profile, frame_id, window_current=window_current,
                      stopped=stopped, source_age=source_age, kinds=('buy',), image_only=image_only)


def card_plans(report, frame, profile, frame_id, *, window_current, stopped=False,
               source_age=None, kinds=('buy', 'play', 'sell'), image_only=False,
               max_age=MAX_AGE_SECONDS):
    metadata = {} if image_only else report.get('capture_metadata') or {}
    window_id = metadata.get('window', {}).get('id')
    intents = [row for row in report['ui_intent_validation']['intents'] if row['intent'] in kinds]
    if any(intent['status'] == 'confirmed' for intent in intents):
        token = sha256(frame.tobytes()).hexdigest()
        calibration = Calibration(frame.shape, profile, metadata)
    plans = []
    for intent in intents:
        contract = intent['contract']
        slot = intent.get('slot')
        result = dict(intent=intent['intent'], frame_id=frame_id, window_id=window_id, slot=slot,
                      action=intent['action'], contract=contract,
                      status=intent['status'], reasons=list(intent['reasons']), target=None,
                      mode='DRY_RUN', execution_allowed=False, input_sent=False)
        if image_only:
            result['scope'] = 'offline_image_pixels'
        plans.append(result)
        if stopped:
            result['status'] = 'blocked'
            if 'stop_requested' not in result['reasons']:
                result['reasons'].append('stop_requested')
        if not image_only and window_current is False:
            result['status'] = 'blocked'
            if 'window_identity_changed' not in result['reasons']:
                result['reasons'].append('window_identity_changed')
        if result['status'] != 'confirmed':
            continue
        if not image_only and window_current is not True:
            result['reasons'].append('current_window_not_checked')
        if not image_only and (source_age is None or not 0 <= source_age <= max_age):
            result['reasons'].append('plan_frame_outside_freshness_limit')
        if (intent['frame_id'] != frame_id or window_id != intent['window_id']
                or contract['frame_id'] != frame_id or contract['window_id'] != window_id
                or contract['frame_token'] != token or contract['action'] != intent['action']
                or report['current_observation'].get('client_evidence_frame') != token):
            result['reasons'].append('plan_frame_or_window_binding_invalid')
        route = contract['target']['coordinates']
        try:
            if (not calibration.valid or (not image_only and calibration.origin is None)
                    or (contract.get('scope') == 'offline_image_pixels') != image_only or contract['status'] != 'confirmed'
                    or route != intent['coordinates'] or intent['route_visibility'] != 'confirmed'):
                raise ValueError('unconfirmed route')
            for key in ('source', 'destination'):
                point = route[key]['client_pixels']
                if calibration.point([round(v) for v in point])['screen_logical'] is None and not image_only:
                    raise ValueError('unbound route')
            if intent['intent'] == 'buy':
                hand_rect = calibration.rect(profile['regions']['hand'])
                if (route['destination_zone'] != 'hand' or route['destination_rect'] != hand_rect
                        or not inside(route['destination']['client_pixels'], hand_rect)):
                    raise ValueError('Buy destination outside hand zone')
        except (KeyError, TypeError, ValueError):
            result['reasons'].append('plan_card_route_unconfirmed')
        if result['reasons']:
            result['status'] = 'unknown'
        else:
            details = {key: intent.get(key) for key in ('cost','gold','identity','family','object_type')}
            result.update(status='planned', target=dict(kind='drag_preview', **route, **details, frame_sha256=token))
    return plans


def buy_overlay(frame, plan):
    target = plan['target']
    image = frame.copy()
    x, y, w, h = map(round, target['slot_rect'])
    start, end = (tuple(map(round, target[key]['client_pixels'])) for key in ('source', 'destination'))
    color = (40, 245, 255)
    cv2.rectangle(image, (x, y), (x+w-1, y+h-1), color, 2)
    cv2.arrowedLine(image, start, end, color, 2, cv2.LINE_AA, tipLength=.06)
    prefix = 'UNVERIFIED ROUTE' if plan.get('status') != 'planned' else 'DRY_RUN'
    cv2.putText(image, f"{prefix} {plan['intent']} [{plan['slot']}] cost {target['cost']} / gold {target['gold']}",
                (x, max(24, y-8)), cv2.FONT_HERSHEY_SIMPLEX, .6, color, 2, cv2.LINE_AA)
    return image


def freeze_plan(report, frame, profile, frame_id, *, window_current, stopped=False,
                source_age=None, recheck_age=None, recheck_frame=None, image_only=False,
                max_age=MAX_AGE_SECONDS):
    validation = report['ui_intent_validation']
    intent = next(row for row in validation['intents'] if row['intent'] == 'freeze')
    metadata = {} if image_only else report.get('capture_metadata') or {}
    result = dict(intent='freeze', frame_id=frame_id, window_id=intent['window_id'],
                  status=intent['status'], reasons=list(intent['reasons']), target=None,
                  source_age_seconds=source_age, recheck_age_seconds=recheck_age,
                  mode='DRY_RUN', execution_allowed=False, input_sent=False)
    if 'contract' in intent:
        result['contract'] = intent['contract']
    if image_only:
        result['scope'] = 'offline_image_pixels'
    if stopped or (not image_only and window_current is False):
        result.update(status='blocked')
        if stopped:
            result['reasons'].append('stop_requested')
        if window_current is False:
            result['reasons'].append('window_identity_changed')
        return result
    if intent['status'] != 'confirmed':
        return result

    def reject(reason):
        result.update(status='unknown')
        result['reasons'].append(reason)
        return result

    if (intent.get('contract', {}).get('scope') == 'offline_image_pixels') != image_only:
        return reject('plan_scope_mismatch')
    if not image_only and window_current is not True:
        return reject('current_window_not_checked')
    window = metadata.get('window', {})
    token = sha256(frame.tobytes()).hexdigest()
    if (intent['frame_id'] != frame_id or (not image_only and (type(window.get('id')) is not int
            or window['id'] <= 0 or window['id'] != intent['window_id']
            or 'hearthstone' not in window.get('title', '').casefold()
            or metadata.get('source') != 'foreground_client_mss_physical_pixels'))
            or report['current_observation'].get('client_evidence_frame') != token):
        return reject('plan_frame_or_window_binding_invalid')

    freshness = intent.get('freshness')
    if freshness == 'revalidated':
        check = validation['recheck']
        remaining = check.get('timer_seconds', {}).get('current')
        if (recheck_frame is None or recheck_age is None or not 0 <= recheck_age <= MAX_RECHECK_AGE
                or type(remaining) is not int or remaining-recheck_age <= MIN_TIMER_MARGIN
                or check['status'] != 'unchanged' or check['source_sha256'] != token
                or check['current_sha256'] != sha256(recheck_frame.tobytes()).hexdigest()):
            return reject('plan_recheck_not_fresh_or_unbound')
        target_frame = recheck_frame
    else:
        if not image_only and (source_age is None or not 0 <= source_age <= max_age):
            return reject('plan_frame_outside_freshness_limit')
        target_frame = frame

    calibration = Calibration(frame.shape, profile, metadata)
    height, width = frame.shape[:2]
    shot = metadata.get('screenshot', {})
    try:
        if (not calibration.valid or (not image_only and (calibration.origin is None
                or (shot.get('width'), shot.get('height')) != (width, height)))):
            raise ValueError('capture geometry')
        rect = calibration.rect(profile['controls']['freeze'])
        point = center(rect)
        pixel = [round(v) for v in point]
        if (not inside(pixel, rect) or not (0 <= pixel[0] < width and 0 <= pixel[1] < height)
                or calibration.point(point) != intent['coordinates']):
            raise ValueError('freeze coordinates')
    except (KeyError, TypeError, ValueError):
        return reject('plan_freeze_geometry_or_coordinates_invalid')
    x, y, w, h = rect
    outlined, measurements = control_outline(target_frame[round(y):round(y+h), round(x):round(x+w)])
    result['visual_check'] = dict(outline=outlined, **measurements)
    if not outlined:
        return reject('plan_freeze_outline_not_visible')
    result.update(status='planned', target=dict(kind='click_preview', control='freeze',
                  client_pixels=pixel, screen_logical=calibration.point(pixel)['screen_logical'],
                  client_rect=rect, frame_sha256=sha256(target_frame.tobytes()).hexdigest(),
                  frame_kind='recheck' if freshness == 'revalidated' else 'source'))
    return result


def freeze_overlay(frame, plan):
    target = plan['target']
    image = frame.copy()
    x, y, w, h = map(round, target['client_rect'])
    point = tuple(target['client_pixels'])
    color = (40, 245, 255)
    cv2.rectangle(image, (x, y), (x+w-1, y+h-1), color, 2)
    cv2.drawMarker(image, point, color, cv2.MARKER_CROSS, 18, 2)
    cv2.putText(image, f'DRY_RUN Freeze {point}', (x, max(24, y-8)),
                cv2.FONT_HERSHEY_SIMPLEX, .65, color, 2, cv2.LINE_AA)
    return image


def audit_session(session, output, *, buy_reader=None):
    """Reproduce diagnostics at the recorded capture time, without live focus claims."""
    from collections import Counter
    import json

    from .capture import read_image
    from .shop_buy_observer import apply_confirmed_buy_readings, observe_buy, save_crops

    profile = json.loads((session/'session.json').read_text(encoding='utf-8'))['profile']
    output.mkdir(parents=True, exist_ok=False)
    frames = []
    with (session/'events.jsonl').open(encoding='utf-8') as stream:
        for event in map(json.loads, stream):
            if event['event'] != 'diagnostic_frame':
                continue
            frame_id, report = event['frame_id'], event['report']
            frame = read_image(session/(frame_id+'.png'))
            digest = sha256(str(frame.shape).encode()+frame.tobytes()).hexdigest()
            if digest != event['pixel_sha256']:
                raise ValueError(f'Capture digest mismatch: {frame_id}')
            validation = report.get('ui_intent_validation')
            if validation is None:
                validation = compare_intents(
                    report, frame, profile, frame_id, report.get('capture_metadata'),
                    age_seconds=report.get('frame_age_seconds'), window_current=None, archived=True)
                report['ui_intent_validation'] = validation
            intent = next(row for row in validation['intents'] if row['intent'] == 'freeze')
            recheck_frame = (read_image(session/(frame_id+'_recheck.png'))
                             if intent.get('freshness') == 'revalidated' else None)
            window_at_capture = True
            if 'window_identity_changed' in intent['reasons']:
                window_at_capture = False
            elif 'current_window_not_checked' in intent['reasons']:
                window_at_capture = None
            observation = None
            if buy_reader is not None:
                observation = observe_buy(
                    frame, report['current_observation'], profile, frame_id, report['capture_metadata'],
                    buy_reader, recognized_previews=[item['bbox'] for item in report.get('card_previews', [])])
                apply_confirmed_buy_readings(report['current_observation'], observation)
                save_crops(frame, observation, output)
            historical_limit = recorded_age_limit(report)
            compared = compare_intents(
                report, frame, profile, frame_id, report['capture_metadata'],
                age_seconds=validation['age_seconds'], window_current=window_at_capture,
                stopped='stop_requested' in intent['reasons'], recheck=validation.get('recheck'),
                recheck_age=validation.get('recheck_age_seconds'), max_age=historical_limit)
            buy_report = {**report, 'ui_intent_validation': compared}
            plan = freeze_plan(buy_report, frame, profile, frame_id, window_current=window_at_capture,
                               source_age=validation['age_seconds'], recheck_age=validation.get('recheck_age_seconds'),
                               recheck_frame=recheck_frame, max_age=historical_limit)
            if plan['target']:
                plan['overlay'] = frame_id+'_ui_freeze_plan.png'
                background = frame if recheck_frame is None else recheck_frame
                cv2.imencode('.png', freeze_overlay(background, plan))[1].tofile(str(output/plan['overlay']))
            cards = card_plans(buy_report, frame, profile, frame_id,
                               window_current=window_at_capture, source_age=validation['age_seconds'],
                               max_age=historical_limit)
            buys = [card for card in cards if card['intent'] == 'buy']
            for card in cards:
                if card['target']:
                    card['overlay'] = f"{frame_id}_ui_{card['intent']}_{card['action']}_plan.png"
                    cv2.imencode('.png', buy_overlay(frame, card))[1].tofile(str(output/card['overlay']))
            frames.append(dict(frame_id=frame_id, age_seconds=validation['age_seconds'],
                               capture_metadata=report['capture_metadata'], freeze_evidence=intent,
                               freeze_price=report['current_observation'].get('fields', {}).get('freeze_price'),
                               legacy_plan=report['execution_diagnostic'], ui_intent_plan=plan,
                               buy_evidence=[row for row in compared['intents'] if row['intent'] == 'buy'],
                               shop_buy_observation=observation,
                               ui_buy_intent_plans=buys,
                               ui_play_sell_intent_plans=[card for card in cards if card['intent'] != 'buy'],
                               buy_differences=[row for row in compared['differences'] if row['intent'] == 'buy'],
                               freeze_plan_approval_differs=any(
                                   row['intent'] == 'freeze' and 'legacy_plan_approval_differs' in row['reasons']
                                   for row in validation['differences'])))
    result = dict(scope='historical_recorded_window_check', frames=frames,
                  ui_plan_counts=dict(Counter(row['ui_intent_plan']['status'] for row in frames)),
                  legacy_approved=sum(row['legacy_plan']['executor_gate_passed'] for row in frames),
                  freeze_plan_approval_differences=sum(row['freeze_plan_approval_differs'] for row in frames))
    buys = [buy for row in frames for buy in row['ui_buy_intent_plans']]
    result['ui_buy_plan_counts'] = dict(Counter(buy['status'] for buy in buys))
    result['ui_play_sell_plan_counts'] = {
        name: dict(Counter(plan['status'] for row in frames for plan in row['ui_play_sell_intent_plans']
                           if plan['intent'] == name)) for name in ('play', 'sell')}
    buy_intents = [intent for row in frames for intent in row['buy_evidence']]
    result['buy_diagnostics'] = summarize_buy_evidence(buy_intents)
    result['buy_by_type'] = summarize_buy_by_type(buy_intents)
    result['buy_cases_with_current_price'] = [intent for intent in buy_intents if intent.get('cost') is not None]
    result['ui_buy_cost_counts'] = dict(
        base_known=sum(intent.get('base_cost') is not None for intent in buy_intents),
        payable_known=sum(intent.get('cost') is not None for intent in buy_intents),
        planned_with_cost=sum(buy['target'] is not None for buy in buys))
    result['ui_buy_reasons'] = dict(Counter(reason for buy in buys for reason in set(buy['reasons'])))
    result['buy_difference_count'] = sum(len(row['buy_differences']) for row in frames)
    if buy_reader is not None:
        groups = {'all': frames, 'without_recognized_previews': [
            row for row in frames if not row['shop_buy_observation']['recognized_previews']],
            'without_preview_candidates': [
            row for row in frames if not row['shop_buy_observation']['preview_candidates']
            and not row['shop_buy_observation']['recognized_previews']]}
        result['shop_buy_counts'] = {}
        for key, group in groups.items():
            observed = [slot for row in group for slot in row['shop_buy_observation']['rows']]
            result['shop_buy_counts'][key] = dict(
                frames=len(group), slots=len(observed), occluded=sum(slot['occluded'] for slot in observed),
                possible_occlusions=sum(slot['possible_occlusion'] for slot in observed),
                price=dict(Counter(slot['price']['status'] for slot in observed)),
                availability=dict(Counter(slot['availability']['status'] for slot in observed)),
                price_reasons=dict(Counter(slot['price']['reason'] for slot in observed)),
                availability_reasons=dict(Counter(slot['availability']['reason'] for slot in observed)))
    (output/'summary.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    from argparse import ArgumentParser
    from pathlib import Path

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--session', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--observe-buy', action='store_true')
    args = parser.parse_args()
    reader = None
    if args.observe_buy:
        from .recognition import NumberReader
        reader = NumberReader()
    result = audit_session(args.session, args.output, buy_reader=reader)
    print({key: value for key, value in result.items() if key != 'frames'})
