"""Opt-in live dispatch of the observer's already-confirmed mouse plans.

Never turns a diagnostic/unknown action into a confirmed action, and never
retries a gesture after an uncertain result. Coordinates are client-relative.
"""
from copy import deepcopy
import math
import time

from mouse_controller import MouseController, execute_plan

from .timing import MAX_AGE_SECONDS as MAX_CAPTURE_AGE
VERIFY_TIMEOUT = 15.0


def _reading(reading):
    return reading.get('value') if reading.get('status') == 'confirmed' else None


def _point(values):
    if (not isinstance(values, (list, tuple)) or len(values) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in values)):
        raise ValueError('Invalid client point')
    return dict(zip(('x', 'y'), values))


def _intent_command(plan, frame_id, token, window_id):
    """Translate only a source-frame, current-window confirmed UI plan."""
    proof, target = plan.get('contract') or {}, plan.get('target') or {}
    action = proof.get('action')
    if (plan.get('status') != 'planned' or plan.get('scope') == 'offline_image_pixels'
            or proof.get('scope') == 'offline_image_pixels'
            or proof.get('status') != 'confirmed' or type(action) is not int
            or not 0 <= action < 245 or proof.get('frame_id') != frame_id
            or plan.get('frame_id') != frame_id or plan.get('window_id') != window_id
            or proof.get('window_id') != window_id or proof.get('frame_token') != token
            or target.get('frame_sha256') != token or proof.get('blockers')
            or plan.get('reasons')):
        return None
    if target.get('kind') == 'click_preview' and action == 2:
        if target.get('frame_kind') != 'source':
            return None
        command = dict(kind='click', point=_point(target['client_pixels']))
    elif (target.get('kind') == 'drag_preview'
          and (8 <= action < 23 or 46 <= action < 126)):
        if plan.get('action') != action:
            return None
        command = dict(kind='drag', **{'from': _point(target['source']['client_pixels']),
                                      'to': _point(target['destination']['client_pixels'])})
    else:
        return None
    return dict(action=action, command=command, contract=proof, source='confirmed_ui')


def _same_hero_contract(current, ranked):
    # The tracker annotates readings with timestamps and source IDs, whereas
    # the current observation is raw. Match the binding and semantic evidence.
    if not current or not ranked or ranked.get('blockers'):
        return False
    if any(current.get(k) != ranked.get(k) for k in
           ('action','name','status','semantic','frame_token','source')):
        return False
    a, b = current['target'], ranked.get('target') or {}
    if any(a.get(k) != b.get(k) for k in ('area','physical_slot','bbox')):
        return False
    for field in ('identity','name'):
        left, right = a.get(field) or {}, b.get(field) or {}
        if any(left.get(k) != right.get(k) for k in ('status','value','source')):
            return False
    return True


def hero_option_plan(report, frame_id, token, metadata, profile, frame_shape):
    """Plan a portrait selection only. Accept needs separate positive evidence."""
    from .client_actions import current_contract
    from .diagnostic_execution import Calibration, safe_preview
    state = report.get('current_observation', {})
    moves = report.get('move_report', {})
    choice = moves.get('selection', {}).get('selected') or {}
    action = choice.get('action')
    hero = state.get('hero_selection', {})
    plan = dict(status='blocked', action=action, frame_id=frame_id, frame_token=token,
                window_id=((metadata or {}).get('window') or {}).get('id'), input_sent=False)
    if (moves.get('analysis_warning') or moves.get('analysis_error')
            or _reading(state.get('phase', {})) != 'hero_selection'
            or state.get('client_evidence_frame') != token or not token
            or type(action) is not int or not 30 <= action < 46
            or choice.get('outcome') != 'eligible_active'
            or choice.get('scope') != 'confirmed_client_ui_contract'
            or choice.get('legality') != 'confirmed'):
        return dict(plan, reason='no_current_ranked_hero_option')
    if (_reading(hero.get('accept_enabled', {})) is not False
            or _reading(hero.get('selected_option', {})) is not None
            or state.get('transient_card_candidates') or report.get('card_previews')):
        return dict(plan, reason='selection_or_accept_state_unclear')
    proof = current_contract(state, action)
    if (not proof or proof['name'] != 'select_hero' or proof['status'] != 'confirmed'
            or not _same_hero_contract(proof, choice.get('client_contract'))):
        return dict(plan, reason='hero_contract_mismatch')
    calibration = Calibration(frame_shape, profile, metadata)
    target = safe_preview(state, profile, calibration, [], action)
    if target.get('status') != 'mapped':
        return dict(plan, reason=target.get('reason','unmapped_option'))
    if report.get('live_frame') is True and (calibration.origin is None
            or calibration.logical_scale != [1,1] or not plan['window_id']):
        return dict(plan, reason='unknown_window_transform')
    return dict(plan, status='planned', contract=proof, target=target,
                live_frame=report.get('live_frame') is True,
                expected_effect='selected_portrait_in_shopping_hud')


def hero_accept_preview(report, frame_id, token, metadata, profile, shape, stopped=False):
    """Second step on the current image. Dispatch separately requires a pending portrait receipt."""
    from .client_actions import current_contract
    from .diagnostic_execution import Calibration, center
    state = report['current_observation']
    hero = state.get('hero_selection', {})
    moves = report.get('move_report', {})
    choice = moves.get('selection', {}).get('selected') or {}
    result = dict(frame_id=frame_id, status='blocked', input_sent=False, execution_allowed=False)
    if (stopped or not token or state.get('client_evidence_frame') != token
            or moves.get('analysis_warning') or moves.get('analysis_error')
            or _reading(state.get('phase', {})) != 'hero_selection'
            or state.get('transient_card_candidates') or report.get('card_previews')):
        return dict(result, reason='current_selection_frame_unavailable')
    slot = _reading(hero.get('selected_option', {}))
    if type(slot) is not int or _reading(hero.get('accept_enabled', {})) is not True:
        return dict(result, reason='selected_portrait_or_active_accept_unconfirmed')
    action = choice.get('action')
    proof = current_contract(state, action) if type(action) is int and 30 <= action < 46 else None
    if (not proof or proof['status'] != 'confirmed' or proof['name'] != 'select_hero'
            or choice.get('legality') != 'confirmed' or proof['target']['physical_slot'] != slot
            or not _same_hero_contract(proof, choice.get('client_contract'))):
        return dict(result, reason='selected_portrait_differs_from_ranked_option')
    box = _reading(hero.get('accept_bbox', {}))
    calibration = Calibration(shape, profile, metadata)
    if not calibration.valid or box != [891,810,155,90]:
        return dict(result, reason='accept_geometry_unconfirmed')
    target = calibration.point(center(calibration.rect(box)))
    return dict(result, status='planned', intent='accept_hero', action=action, physical_slot=slot,
                target=target, frame_token=token, window_id=((metadata or {}).get('window') or {}).get('id'),
                expected_effect='selected_portrait_in_shopping_hud')


def select_plan(report, frame_id, token, window_id, legacy_contract, *, freeze_used=False):
    """Choose the top-ranked confirmed, mapped plan, never the raw proposal."""
    moves = report.get('move_report', {})
    ranking = moves.get('selection', {}).get('ranking', [])
    if moves.get('analysis_warning') or moves.get('analysis_error') or not ranking:
        return None
    state = report.get('current_observation', {})
    phase = _reading(state.get('phase', {}))
    if phase == 'hero_selection':
        plan = report.get('hero_option_plan') or {}
        action = plan.get('action')
        choice = moves.get('selection', {}).get('selected') or {}
        if (type(action) is not int or not 30 <= action < 46 or choice.get('action') != action
                or plan.get('live_frame') is not True or plan.get('status') != 'planned'
                or plan.get('window_id') != window_id or plan.get('frame_id') != frame_id
                or plan.get('frame_token') != token or state.get('client_evidence_frame') != token
                or not any(r.get('action') == action and r.get('outcome') == 'eligible_active'
                           and r.get('legality') == 'confirmed' for r in ranking)):
            return None
        proof = legacy_contract(state,action)
        if (not proof or proof.get('status') != 'confirmed' or proof.get('name') != 'select_hero'
                or proof != plan.get('contract') or not _same_hero_contract(proof, choice.get('client_contract'))
                or _reading(state.get('hero_selection',{}).get('accept_enabled',{})) is not False):
            return None
        shot = report['capture_metadata']['screenshot']
        x,y,w,h = proof['target']['bbox']
        expected = dict(kind='click', point=dict(x=(x+w/2)*(shot['width']/1920),
                                                y=(y+h/2)*(shot['height']/1080)))
        point = plan.get('target',{}).get('plan') or {}
        if point.get('kind') != 'click' or not all(
                type(point.get('point',{}).get(k)) in (int,float)
                and math.isclose(point['point'][k],v,rel_tol=0,abs_tol=1e-6)
                for k,v in expected['point'].items()):
            return None
        return dict(action=action, command=expected, contract=proof,
                    source='confirmed_hero_option', rank=choice.get('rank'))
    if phase != 'shopping':
        return None
    candidates = {}
    for plan in [report.get('ui_intent_plan', {}), *report.get('ui_buy_intent_plans', []),
                 *report.get('ui_play_sell_intent_plans', [])]:
        try:
            candidate = _intent_command(plan, frame_id, token, window_id)
        except (KeyError, TypeError, ValueError):
            continue
        if candidate:
            candidates[candidate['action']] = candidate

    # Legacy gate supports mapped controls and choices with their own current
    # contracts. It is not a fallback for unconfirmed card-interaction plans.
    diagnostic = report.get('execution_diagnostic', {})
    decision = report.get('recommendation', {})
    action = decision.get('action')
    target = diagnostic.get('anticipated_target', {})
    command = target.get('plan') or {}
    if (diagnostic.get('executor_gate_passed') is True
            and decision.get('status') == 'ready'
            and decision.get('legality_source') == 'confirmed_visible_constraints'
            and target.get('status') == 'mapped' and target.get('action') == action
            and type(action) is int):
        if action == 0 and command.get('kind') == 'wait':
            candidates[0] = dict(action=0, command=command, contract=None, source='confirmed_wait')
        elif action in (1, 2, 3):
            proof = legacy_contract(report['current_observation'], action)
            if (proof and proof.get('status') == 'confirmed'
                    and command.get('kind') == 'click'):
                candidates.setdefault(action, dict(action=action, command=command,
                                                    contract=None, source='legacy_gate'))

    # A model-selected wait requires no mouse geometry. Never replace it
    # with a lower-ranked toggle just because the toggle has a target.
    choice = moves.get('selection', {}).get('selected') or {}
    if type(_reading(state.get('fields', {}).get('frozen', {}))) is not bool:
        candidates.pop(2, None)
    eligible = [row for row in ranking if type(row.get('action')) is int
                and row['action'] in candidates and row.get('legality') != 'illegal'
                and (row.get('specific_play_validation') or {}).get('status') != 'illegal']
    if choice.get('action') == 0 and choice.get('status') == 'diagnostic_legal_ui_proposal':
        active = next((row for row in eligible if row['action'] not in (0,2)), None)
        if active:
            return dict(candidates[active['action']], rank=active.get('rank'))
        return dict(action=0, command=dict(kind='wait'), contract=None,
                    source='model_wait', rank=choice.get('rank'))
    selected = next((row for row in eligible if row['action'] == choice.get('action')), None)
    if selected is None or (selected['action'] == 2 and freeze_used):
        # Skip unmapped preferences. A toggle is never an implicit fallback.
        selected = next((row for row in eligible if row['action'] != 2), selected)
        if selected is None and not choice:
            selected = next(iter(eligible), None)
    if selected is None:
        return None
    return dict(candidates[selected['action']], rank=selected.get('rank'))


class LiveExecutionSession:
    """Single-window dispatcher. A pending action must be verified before another."""
    def __init__(self, *, stop_requested=lambda: False, clock=time.monotonic,
                 window_check=None, controller_factory=MouseController,
                 verifier=None, legacy_contract=None):
        if window_check is None:
            from .capture import window_still_matches
            window_check = window_still_matches
        if verifier is None or legacy_contract is None:
            from .client_actions import current_contract, verify_effect
            verifier = verifier or verify_effect
            legacy_contract = legacy_contract or current_contract
        self.stop_requested, self.clock = stop_requested, clock
        self.window_check, self.controller_factory = window_check, controller_factory
        self.verifier, self.legacy_contract = verifier, legacy_contract
        self.window = None
        self.pid = None
        self.pending = None
        self.last_digest = None
        self.freeze_used = False
        self.controller = None
        self.stopped = False
        self.attempted = self.submitted = self.verified = 0

    def stop(self):
        self.stopped = True
        if self.controller is not None:
            self.controller.emergency_stop()

    def _result(self, status, reason, **details):
        return dict(status=status, reason=reason, input_sent=False,
                    input_attempted=False, stop=self.stopped, **details)

    def step(self, report, frame_id, digest, frame_token, captured_at, *, before_input=None):
        """Process one actual observed frame, not an archived report.

        before_input is an optional journal callback called before any
        real gesture; failure to record the attempt blocks dispatch.
        """
        now = self.clock()
        if self.stopped or self.stop_requested():
            self.stop()
            return self._result('stopped', 'stop_requested')
        metadata = report.get('capture_metadata') or {}
        window = metadata.get('window') or {}
        shot = metadata.get('screenshot') or {}
        if (report.get('live_frame') is not True
                or metadata.get('source') != 'foreground_client_mss_physical_pixels'
                or type(window.get('id')) is not int or window['id'] <= 0
                or not isinstance(window.get('title'), str)
                or 'hearthstone' not in window['title'].casefold()
                or any(type(shot.get(k)) is not int or shot[k] <= 0
                       for k in ('width', 'height'))):
            self.stop()
            return self._result('stopped', 'not_a_live_client_capture')
        if self.window is None:
            self.window = deepcopy(window)
        if window != self.window or self.window_check(metadata) is not True:
            self.stop()
            return self._result('stopped', 'window_changed_or_not_foreground')
        if not math.isfinite(now) or not math.isfinite(captured_at) or captured_at > now:
            self.stop()
            return self._result('stopped', 'invalid_capture_clock')
        fresh = now - captured_at <= MAX_CAPTURE_AGE
        state = report['current_observation']
        phase = _reading(state.get('phase', {}))
        selected = None
        if self.pending is not None:
            p = self.pending
            if now - p['submitted_at'] > VERIFY_TIMEOUT:
                self.stop()
                return self._result('unverified_stop', 'effect_timeout', action=p['action'])
            if (captured_at < p['submitted_at'] or not frame_token
                    or state.get('client_evidence_frame') != frame_token
                    or report.get('move_report', {}).get('analysis_warning')):
                return self._result('pending', 'unbound_or_earlier_observation', action=p['action'])
            if digest == p['digest'] or not fresh:
                return self._result('pending', 'awaiting_fresh_distinct_frame', action=p['action'])
            accept = report.get('hero_accept_plan') or {}
            if (p.get('source') == 'confirmed_hero_option' and phase == 'hero_selection'
                    and accept.get('status') == 'planned'):
                # Only continue the same previously dispatched option. Recheck
                # all current facts and the canonical click position at dispatch.
                proof = self.legacy_contract(state, p['action'])
                hero = state.get('hero_selection', {})
                slot = _reading(hero.get('selected_option', {}))
                def portrait_token(observation):
                    options = observation.get('hero_selection', {}).get('options', [])
                    return next((o.get('portrait_token') for o in options if o['physical_slot'] == slot), None)
                original_portrait = portrait_token(p['state'])

                ranked = report.get('move_report', {}).get('selection', {}).get('selected') or {}
                point = [968.5 * shot['width'] / 1920, 855 * shot['height'] / 1080]
                origin = [shot.get('originX'), shot.get('originY')]
                if (proof and proof.get('status') == 'confirmed' and proof.get('name') == 'select_hero'
                        and ranked.get('action') == p['action'] and ranked.get('legality') == 'confirmed'
                        and _same_hero_contract(proof, ranked.get('client_contract'))
                        and original_portrait and original_portrait == portrait_token(state)
                        and accept.get('window_id') == window['id']
                        and proof['frame_token'] == frame_token and type(slot) is int
                        and proof['target']['physical_slot'] == p['contract']['target']['physical_slot'] == slot
                        and _reading(hero.get('accept_enabled', {})) is True
                        and hero['accept_enabled'].get('source') == 'reviewed_active_accept'
                        and hero['selected_option'].get('source') == 'reviewed_selected_row'
                        and _reading(hero.get('accept_bbox', {})) == [891,810,155,90]
                        and accept.get('intent') == 'accept_hero' and accept.get('frame_id') == frame_id
                        and accept.get('frame_token') == frame_token and accept.get('physical_slot') == slot
                        and accept.get('action') == p['action'] and not report.get('card_previews')
                        and not state.get('transient_card_candidates') and not report['move_report'].get('analysis_error')
                        and all(type(v) in (int,float) for v in origin)
                        and accept.get('target',{}).get('screen_logical') == [round(o+v,2) for o,v in zip(origin,point)]
                        and accept['target'].get('client_pixels') == [round(v,2) for v in point]):
                    selected = dict(action=p['action'], command=dict(kind='click', point=_point(point)),
                                    rank=p.get('rank'), contract=proof, source='confirmed_hero_accept')
            if selected is None:
                effect = self.verifier(p['state'], state, p['action'], ui_contract=p['contract'])
                if effect.get('status') == 'confirmed':
                    if p['action'] == 2:
                        self.freeze_used = True
                    self.verified += 1
                    self.pending = None
                    self.last_digest = digest
                    return self._result('verified', 'observed_effect_confirmed', action=p['action'],
                                        evidence=effect)
                return self._result('pending', 'effect_not_confirmed', action=p['action'],
                                    evidence=effect)
        if phase == 'game_over':
            self.stop()
            return self._result('complete', 'observed_game_over')
        if not fresh:
            return self._result('blocked', 'capture_too_old')
        if selected is None and digest == self.last_digest:
            return self._result('blocked', 'duplicate_frame')
        if phase == 'combat' and state.get('client_evidence_frame') == frame_token and frame_token:
            self.freeze_used = False
        if phase not in ('shopping', 'hero_selection', 'selection'):
            return self._result('blocked', 'not_an_action_phase')
        if not frame_token or state.get('client_evidence_frame') != frame_token:
            return self._result('blocked', 'unbound_current_observation')
        if selected is None:
            selected = select_plan(report, frame_id, frame_token, window['id'], self.legacy_contract, freeze_used=self.freeze_used)
        if selected is None:
            return self._result('blocked', 'no_confirmed_ranked_plan')
        action, command = selected['action'], selected['command']
        if action == 2 and self.freeze_used:
            return self._result('waiting', 'freeze_already_verified_this_phase', action=2)
        if command.get('kind') == 'wait':
            return self._result('waiting', 'model_chose_wait', action=action)
        if self.stop_requested() or self.window_check(metadata) is not True:
            self.stop()
            return self._result('stopped', 'preflight_window_or_stop')
        if not 0 <= self.clock() - captured_at <= MAX_CAPTURE_AGE:
            return self._result('blocked', 'capture_too_old')
        # Bind a fresh controller on every dispatch (window position can change
        # between frames), but never permit a different process in this session.
        try:
            self.controller = self.controller_factory(window['id'], dry_run=False,
                live_metadata=metadata, stop_requested=self.stop_requested)
            pid = self.controller.target_pid
            if self.pid is not None and pid != self.pid:
                raise RuntimeError('Target process changed')
            self.pid = pid
        except Exception as error:
            self.stop()
            return self._result('stopped', 'transport_initialization_failed', error=str(error))
        if before_input is not None:
            before_input(dict(action=action, command=command, frame_id=frame_id,
                              pixel_sha256=digest, model_rank=selected['rank']))
        # Recheck after journaling: it can take time.
        if self.stop_requested() or self.window_check(metadata) is not True:
            self.stop()
            return self._result('stopped', 'preflight_window_or_stop')
        if not 0 <= self.clock() - captured_at <= MAX_CAPTURE_AGE:
            # No gesture has been sent. A new observation can safely replan.
            return self._result('blocked', 'preflight_expired_before_dispatch')
        self.attempted += 1
        self.last_digest = digest
        try:
            actual = execute_plan(self.controller, command, bounds=(shot['width'], shot['height']))
        except Exception as error:
            self.stop()
            return dict(status='execution_error', reason='gesture_outcome_unknown', action=action,
                        error=str(error), input_attempted=True, input_sent=None, stop=True)
        if selected['source'] == 'confirmed_hero_accept':
            self.verified += 1
        self.submitted += 1
        self.pending = dict(action=action, state=deepcopy(state), contract=deepcopy(selected['contract']),
                            source=selected['source'], rank=selected['rank'], submitted_at=self.clock(), digest=digest)
        return dict(status='submitted', reason='awaiting_verified_effect', action=action,
                    command=actual, model_rank=selected['rank'], source=selected['source'],
                    input_attempted=True, input_sent=True, stop=False)

    def summary(self):
        return dict(attempted=self.attempted, submitted=self.submitted, verified=self.verified,
                    pending_action=self.pending['action'] if self.pending else None,
                    input_enabled=True, stopped=self.stopped)
