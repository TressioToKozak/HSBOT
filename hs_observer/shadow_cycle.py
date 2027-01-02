"""Read-only decision loop over the real observer's reports."""
from collections import Counter
from copy import deepcopy

from .client_actions import value, verify_effect
from .session_guard import semantic_digest
from .timing import MAX_AGE_SECONDS


def offline_control_plans(report, frame_id, shape, profile):
    """Reuse the current cost/availability contract and calibrated control geometry."""
    from .client_actions import current_contract
    from .diagnostic_execution import Calibration, safe_preview
    state = report['current_observation']
    calibration = Calibration(shape, profile)
    if not calibration.valid or report.get('live_frame') or report.get('card_previews'):
        return []
    plans = []
    for action in (1, 3):
        proof = current_contract(state, action)
        if not proof or proof['status'] != 'confirmed':
            continue
        preview = safe_preview(state, profile, calibration, [], action)
        if preview['status'] == 'mapped':
            plans.append(dict(status='planned', frame_id=frame_id, contract=proof,
                              scope='offline_image_pixels', target=preview['target'],
                              input_sent=False, execution_allowed=False))
    return plans


def offline_choice(report, frame_id, stopped=False):
    """Rank image-bound plans after UI validation, with no execution authority."""
    state = report['current_observation']
    moves = report['move_report']
    token = state.get('client_evidence_frame')
    result = dict(action=None, alternatives=[], input_sent=False, execution_allowed=False)
    if (stopped or not token or report.get('live_frame') or moves.get('analysis_warning')
            or moves.get('analysis_error') or value(state.get('phase', {})) != 'shopping'):
        return dict(result, reason='offline_shopping_evidence_unavailable')
    plans = {}
    for plan in [report.get('ui_intent_plan', {}), *report.get('ui_buy_intent_plans', []),
                 *report.get('ui_play_sell_intent_plans', []), *report.get('offline_control_plans', [])]:
        proof = plan.get('contract') or {}
        if (plan.get('scope') == 'offline_image_pixels' and plan.get('status') == 'planned'
                and plan.get('frame_id') == frame_id and plan.get('target')
                and proof.get('frame_token') == token and proof.get('status') == 'confirmed'):
            plans[proof['action']] = plan
    selection = moves.get('selection', {})
    wait = selection.get('selected') or {}
    for row in selection.get('ranking', []):
        action = row['action']
        if (action in plans and row.get('legality') != 'illegal'
                and (row.get('specific_play_validation') or {}).get('status') != 'illegal'):
            result['alternatives'].append(dict(action=action, rank=row['rank'], target=plans[action]['target']))
        elif action == 0 and wait.get('action') == 0 and wait.get('status') == 'diagnostic_legal_ui_proposal':
            result['alternatives'].append(dict(action=0, rank=row['rank'], target=None))
    if not result['alternatives']:
        return dict(result, reason='no_confirmed_plan')
    first = result['alternatives'][0]
    reason = 'highest_ranked_image_plan'
    if first['action'] == 0:
        reason = 'wait_outranks_available_plan' if len(result['alternatives']) > 1 else 'only_wait_confirmed'
    return dict(result, action=first['action'], reason=reason)


class ShadowCycle:
    def __init__(self):
        self.pending = None
        self.last_plan = None
        self.counts = Counter()
        self.blockers = Counter()
        self.proposals = Counter()
        self.plans = Counter()
        self.verifications = Counter()

    def update(self, report, frame_id, digest, *, window_current, stopped=False):
        state = report['current_observation']
        window = (report.get('capture_metadata') or {}).get('window')
        age = report.get('ui_intent_validation', {}).get('age_seconds')
        fresh = type(age) in (int, float) and 0 <= age <= MAX_AGE_SECONDS
        phase = value(state.get('phase', {}))
        moves = report.get('move_report', {})
        ranking = moves.get('selection', {}).get('ranking', [])
        raw = moves.get('raw_proposal')
        self.counts['frames'] += 1
        self.counts['known_phase'] += phase is not None
        self.counts['ranked_frames'] += len(ranking) == 245
        if raw:
            self.proposals[raw['name']] += 1

        verification = None
        if self.pending:
            prior = self.pending
            if stopped or window_current is not True or window != prior['window']:
                verification = dict(status='unknown', reason='verification_window_or_stop', frame_id=prior['frame_id'])
            elif prior['digest'] != digest and fresh and digest not in prior['checked']:
                effect = verify_effect(prior['state'], state, prior['action'], ui_contract=prior['contract'])
                prior['checked'].add(digest)
                if effect['status'] == 'confirmed' or len(prior['checked']) >= 3:
                    verification = dict(**effect, frame_id=prior['frame_id'], action=prior['action'])
            if verification:
                verification['attribution'] = 'unknown_no_input_sent'
                self.verifications[verification['status']] += 1
                self.pending = None

        candidates = {}
        for plan in [report.get('ui_intent_plan', {}), *report.get('ui_buy_intent_plans', []),
                     *report.get('ui_play_sell_intent_plans', [])]:
            proof = plan.get('contract', {})
            if (plan.get('status') == 'planned' and plan.get('frame_id') == frame_id and plan.get('target')
                    and proof.get('status') == 'confirmed' and proof.get('scope') != 'offline_image_pixels'):
                action = proof['action']
                candidates[action] = {**plan, 'source': 'independent_ui', 'action': action}
        diagnostic = report.get('execution_diagnostic', {})

        reasons = []
        if stopped:
            reasons.append('stop_requested')
        if not report.get('live_frame'):
            reasons.append('archived_capture_no_current_window_or_freshness')
        elif window_current is not True or not window or not window.get('id'):
            reasons.append('current_window_unconfirmed')
        if phase not in ('shopping', 'hero_selection', 'selection'):
            reasons.append('phase_does_not_authorize_action')
        if not fresh:
            reasons.append('observation_age_unconfirmed_or_expired')
        if verification and verification['status'] != 'confirmed':
            reasons.append('resync_after_unverified_effect')
        if moves.get('analysis_warning') or moves.get('analysis_error'):
            reasons.append('tracker_conflict')
        if self.pending:
            reasons.append('waiting_for_distinct_observation')
        selected = next((row for row in ranking if row['action'] in candidates), None)
        if not selected:
            reasons.append('no_ranked_plan_passed_geometry_and_ui_validation')
        plan = None
        if not reasons:
            action = selected['action']
            key = (window['id'], semantic_digest(state), action)
            if key == self.last_plan:
                reasons.append('unchanged_state_no_repeat')
            else:
                plan = dict(candidates[action], model_rank=selected['rank'], input_sent=False, execution_allowed=False)
                self.last_plan = key
                self.pending = dict(state=deepcopy(state), action=action, window=window,
                                    frame_id=frame_id, digest=digest, checked=set(), contract=deepcopy(plan['contract']))
                self.plans[selected['name']] += 1
        raw_assessment = moves.get('raw_legality') or {}
        raw_blockers = list(moves.get('raw_proposal_blockers', []))
        gate_blockers = diagnostic.get('reasons', []) if not plan else []
        if not plan:
            for intent in report.get('ui_intent_validation', {}).get('intents', []):
                self.blockers.update(set(intent['reasons']))
        if raw and not plan:
            if raw_assessment.get('reason'):
                raw_blockers.append(raw_assessment['reason'])
            raw_blockers.extend(raw_assessment.get('missing', []))
            raw_blockers.extend((raw_assessment.get('specific_play_validation') or {}).get('reasons', []))
        self.blockers.update(set(reasons+raw_blockers+gate_blockers))
        return dict(mode='DRY_RUN', phase=phase, proposal=raw,
                    proposal_legality=raw_assessment.get('status'),
                    advisory=moves.get('selection', {}).get('selected'),
                    action_status_counts=dict(Counter(row['legality'] for row in ranking)),
                    plan=plan, reasons=reasons, proposal_blockers=raw_blockers, legacy_gate_blockers=gate_blockers,
                    previous_plan_verification=verification, input_sent=False, execution_allowed=False)

    def summary(self):
        return dict(**self.counts, proposals=dict(self.proposals), plans=dict(self.plans),
                    plans_prepared=sum(self.plans.values()), blockers=dict(self.blockers.most_common()),
                    verification=dict(self.verifications), pending_at_end=self.pending is not None,
                    input_sent=False)
