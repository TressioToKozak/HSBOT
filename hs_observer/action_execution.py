"""Single-action transaction. Transport performs ordinary UI input only.

No uncertain geometry, retries of input, or pixel-change-as-success shortcut.
"""
from .knowledge import known
from .timing import MAX_AGE_SECONDS
import math


def value(reading):
    return reading.get('value') if known(reading) else None


def scalar(state, name):
    result = value(state.get('fields', {}).get(name, {}))
    if name == 'gold' and isinstance(result, list):
        result = result[0] if result else None
    return result


def count(state, area):
    return value(state.get('zones', {}).get(area, {}).get('count', {}))


def effect(action, before, after):
    """Return confirmed / pending, never infer success from arbitrary animation."""
    gold0, gold1 = scalar(before, 'gold'), scalar(after, 'gold')
    spent = type(gold0) is int and type(gold1) is int and gold1 < gold0
    def changed(area, delta):
        a, b = count(before, area), count(after, area)
        return type(a) is int and type(b) is int and b == a + delta
    if action == 0:
        return value(after.get('phase', {})) in ('combat', 'game_over')
    if action == 3:
        a,b = scalar(before,'tavern'),scalar(after,'tavern')
        return type(a) is int and type(b) is int and b == a+1
    if 8 <= action < 16:
        return spent and changed('hand', 1) and changed('shop', -1)
    if 16 <= action < 23:
        return type(gold0) is int and type(gold1) is int and gold1 > gold0 and changed('board', -1)
    if 46 <= action < 126:
        return changed('hand', -1) and changed('board', 1)
    # Targeting, free refreshes, freezes and choice effects need dedicated evidence.
    return False


class ActionTransaction:
    def __init__(self, decision, frame_id, pixel_hash, before, geometry, clock):
        if decision.get('status') != 'ready' or type(decision.get('action')) is not int:
            raise ValueError('No confirmed model recommendation')
        self.action = decision['action']
        if not 0 <= self.action < 245:
            raise ValueError('Invalid action index')
        if decision.get('legality_source') != 'confirmed_visible_constraints':
            raise ValueError('Autonomous mode requires screen-confirmed legality, not a human/oracle mask')
        from .play_validation import check_play
        validation=check_play(before,self.action)
        if validation and validation['status']=='illegal':
            raise ValueError('Play blocked independently: '+'; '.join(validation['reasons']))
        self.before, self.frame_id, self.pixel_hash = before, frame_id, pixel_hash
        if not math.isfinite(clock):raise ValueError('Invalid clock')
        self.created, self.sent, self.done = clock, False, False
        self.last_clock=clock
        self.plan = dict(kind='wait')
        if self.action != 0:
            proof = geometry.get(str(self.action), {})
            if (proof.get('status') != 'confirmed' or proof.get('frame_id') != frame_id
                    or proof.get('pixel_sha256') != pixel_hash):
                raise ValueError('No current confirmed mouse geometry for action')
            self.plan = dict(proof['plan'])
            if self.plan.get('kind') not in ('click', 'drag'):
                raise ValueError('Unsupported mouse operation')

    def issue(self, transport, frame_id, pixel_hash, clock):
        if not math.isfinite(clock) or clock<self.last_clock or self.sent or self.done or frame_id != self.frame_id or pixel_hash != self.pixel_hash or clock-self.created > MAX_AGE_SECONDS:
            raise ValueError('Stale or already submitted action')
        self.last_clock=clock
        # An input exception has an unknown outcome: prohibit blind input retry.
        self.sent = True
        transport(self.plan)

    def verify(self, after, clock, pixel_hash=None):
        if not self.sent:
            raise ValueError('Action not submitted')
        if not math.isfinite(clock) or clock<self.last_clock or self.done:raise ValueError('Invalid verification clock or completed transaction')
        self.last_clock=clock
        if pixel_hash is not None and pixel_hash==self.pixel_hash:
            return 'unverified_stop' if clock-self.created>15 else 'pending_observation'
        if self.before.get('client_evidence_frame'):
            from .client_actions import verify_effect
            confirmed=verify_effect(self.before,after,self.action)['status']=='confirmed'
        else:
            confirmed=effect(self.action,self.before,after)
        if confirmed:
            self.done = True
            return 'confirmed'
        return 'unverified_stop' if clock-self.created > 15 else 'pending_observation'


def autonomous_loop(observe, decide, transport, log, frame_limit=1000, blocked_grace_frames=0,
                    *, dispatch_clock=None, preflight=None):
    """No human prompts. Adapters supply fresh images, BC decisions and geometry.

    Each observation: state, frame_id, pixel_sha256, clock, optional geometry.
    Execution still requires the existing model's confirmed legal recommendation.
    This loop is not an assertion that current screen recognition supplies it.
    """
    if type(blocked_grace_frames) is not int or blocked_grace_frames<0:raise ValueError('Invalid blocked grace')
    pending = None;blocked_count=0;last_digest=None;last_clock=None
    for _ in range(frame_limit):
        try:observation = observe()
        except StopIteration:
            log('stopped',{'reason':'source_exhausted','completed_match':False})
            return 'source_exhausted'
        clock=observation['clock']
        if not math.isfinite(clock) or (last_clock is not None and clock<last_clock):
            log('stopped',{'reason':'invalid_clock'});return 'invalid_clock'
        last_clock=clock
        state = observation['state']
        log('observation', observation)
        if pending is not None:
            status = pending.verify(state, observation['clock'],observation['pixel_sha256'])
            log('verification', {'action':pending.action, 'status':status})
            if status == 'unverified_stop': return status
            if status != 'confirmed': continue
            pending = None
        if value(state.get('phase', {})) == 'game_over':
            log('match_end', {'source':'confirmed_observed_phase'})
            return 'game_over'
        if observation['pixel_sha256']==last_digest:
            log('duplicate_frame',{'input_sent':False});continue
        last_digest=observation['pixel_sha256']
        if value(state.get('phase', {})) == 'combat': continue
        decision = decide(observation)
        log('decision', decision)
        if decision.get('status') != 'ready':
            log('blocked', {'reason':decision.get('reason','No legal recommendation')})
            blocked_count+=1
            if blocked_count>blocked_grace_frames:return 'blocked'
            continue
        blocked_count=0
        try:
            if preflight is not None and not preflight(observation, decision):
                last_digest = None
                log('reobserve_before_input', {'action':decision['action'], 'input_sent':False})
                continue
            pending = ActionTransaction(decision, observation['frame_id'], observation['pixel_sha256'],
                                        state, observation.get('geometry',{}), observation['clock'])
            pending.issue(transport, observation['frame_id'], observation['pixel_sha256'],
                          dispatch_clock() if dispatch_clock else observation['clock'])
            log('input_submitted', {'action':pending.action, 'plan':pending.plan})
        except Exception as error:
            log('execution_error', {'message':str(error), 'outcome':'unknown_or_not_submitted'})
            return 'execution_error'
    log('stopped', {'reason':'frame_limit'})
    return 'frame_limit'
