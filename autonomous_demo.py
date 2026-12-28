"""Autonomous BC+GRU scenario with a process-owned Tk input target and offline replay."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import uuid

import torch

from first_hs_match import CHECKPOINT, pixel_hash
from hs_observer.action_execution import autonomous_loop
from hs_observer.client_actions import current_contract, value
from hs_observer.model_executor import MockBattlegroundsUI, confirmed, fixture_card
from mouse_controller import MouseController, execute_plan
from partial_agent.inference import PartialRecommender
from partial_agent.observation import HISTORY, encode
from replay_ranked_actions import native_match


TITLE = 'AutoTavern owned sandbox'
SIZE = (720, 480)
STAGES = ('buy', 'play', 'sell', 'refresh', 'freeze', 'upgrade', 'wait')
BUTTONS = {1: (115, 85), 2: (275, 85), 3: (435, 85), 0: (595, 85)}
SHOP, HAND, BOARD, SELL = (360, 180), (360, 410), (360, 300), (620, 180)
MAX_AGE = 5


def hero_point(slot):
    return 105+170*slot, 230


class Scenario(MockBattlegroundsUI):
    """Controlled fixture with an explicit coverage schedule and real UI events."""

    def __init__(self):
        super().__init__(turns=1, warmup_frames=0)
        self.step = 0

    def shopping(self):
        super().shopping()
        shop = self.state['zones']['shop']
        shop['cards'].append(fixture_card('BGS_034', 1, 3, 'shop'))
        shop['count'] = confirmed(2)
        self.state['fields'].update(gold=confirmed(10), tavern=confirmed(2), frozen=confirmed(False),
                                    refresh_price=confirmed(1), freeze_price=confirmed(0), upgrade_price=confirmed(4))
        for name in ('refresh', 'freeze', 'upgrade'):
            self.state['controls'][name] = dict(enabled=confirmed(True))

    def allowed(self):
        phase = value(self.state['phase'])
        if phase == 'hero_selection':
            return (30, 31, 32, 33)
        if phase == 'shopping':
            return ((8,), (46,), (16,), (1,), (2,), (3,), (0,))[self.step]
        return ()

    def issue(self, plan):
        action = plan['mock_action']
        if action not in self.allowed():
            raise ValueError('Unexpected sandbox action')
        fields = self.state['fields']
        if action in (0, 8, 46) or 30 <= action < 34:
            super().issue(plan)
            if action == 46:
                self.state['zones']['board']['cards'][0]['interaction']['sell_enabled'] = confirmed(True)
        elif action == 16:
            board = self.state['zones']['board']
            board['cards'].clear()
            board['count'] = confirmed(0)
            fields['gold'] = confirmed(value(fields['gold'])+1)
        elif action == 1:
            self.state['zones']['shop'] = dict(complete=confirmed(True), count=confirmed(1),
                                               cards=[fixture_card('BG25_001', 0, 3, 'shop')])
            fields['gold'] = confirmed(value(fields['gold'])-1)
        elif action == 2:
            fields['frozen'] = confirmed(not value(fields['frozen']))
        elif action == 3:
            fields['gold'] = confirmed(value(fields['gold'])-4)
            fields['tavern'] = confirmed(value(fields['tavern'])+1)
        if action not in (0, 30, 31, 32, 33):
            self.step += 1


def mouse_plan(action):
    def point(xy):
        return dict(zip(('x', 'y'), xy))

    if action in BUTTONS:
        return dict(kind='click', point=point(BUTTONS[action]))
    if 30 <= action < 34:
        return dict(kind='click', point=point(hero_point(action-30)))
    start, end = {8: (SHOP, HAND), 46: (HAND, BOARD), 16: (BOARD, SELL)}[action]
    return dict(kind='drag', **{'from': point(start), 'to': point(end)})


class DecisionController:
    def __init__(self, agent):
        self.agent = agent
        self.history = []

    def decide(self, observation):
        state = observation['state']
        self.history = (self.history+[encode(state)])[-HISTORY:]
        try:
            logits = self.agent.logits(self.history).detach().cpu()
            if logits.shape != (245,) or not torch.isfinite(logits).all():
                raise ValueError('Invalid BC logits')
        except (ValueError, RuntimeError) as error:
            return dict(status='blocked', reason=str(error))
        allowed = observation['scenario_actions']
        ranked = sorted(allowed, key=lambda action: (-float(logits[action]), action))
        checks = [current_contract(state, action) for action in ranked]
        proof = next((row for row in checks if row and row['status'] == 'confirmed'), None)
        if proof is None:
            return dict(status='blocked', reason='No verified sandbox UI contract', checks=checks)
        action = proof['action']
        geometry = {str(action): dict(status='confirmed', frame_id=observation['frame_id'],
                                     pixel_sha256=observation['pixel_sha256'], plan=mouse_plan(action))}
        observation['geometry'] = geometry
        return dict(status='ready', action=action, legality_source='confirmed_visible_constraints',
                    geometry=geometry, checks=checks, coordinate_space='sandbox_client_pixels_720x480',
                    ranked=[dict(action=a, logit=float(logits[a])) for a in ranked])


def preflight_checks(observation, decision, capture, focus, now, hwnd):
    proof = decision['geometry'][str(decision['action'])]
    age = now-observation['clock']
    return {
        'frame_id': dict(expected=observation['frame_id'], actual=proof['frame_id'],
                         ok=observation['frame_id'] == proof['frame_id']),
        'plan_sha256': dict(expected=observation['pixel_sha256'], actual=proof['pixel_sha256'],
                            ok=observation['pixel_sha256'] == proof['pixel_sha256']),
        'capture_sha256': dict(expected=observation['pixel_sha256'], actual=capture.get('sha256'),
                               ok=observation['pixel_sha256'] == capture.get('sha256')),
        'window': dict(expected=observation['capture_metadata']['window'], actual=capture.get('window'),
                       ok=observation['capture_metadata']['window'] == capture.get('window')),
        'geometry': dict(expected=observation['capture_metadata']['screenshot'], actual=capture.get('screenshot'),
                         ok=observation['capture_metadata']['screenshot'] == capture.get('screenshot')),
        'foreground_hwnd': dict(expected=hwnd, actual=focus, ok=focus == hwnd),
        'age_seconds': dict(expected=[0,MAX_AGE], actual=age, ok=0 <= age <= MAX_AGE),
    }


class DemoWindow:
    def __init__(self, stop_file, log):
        import ctypes as C
        from ctypes import wintypes as W
        import tkinter as tk

        user = C.WinDLL('user32', use_last_error=True)
        user.SetProcessDPIAware()
        user.GetAncestor.argtypes = [W.HWND, W.UINT]
        user.GetAncestor.restype = W.HWND
        self.root = tk.Tk()
        self.root.title(TITLE)
        self.root.resizable(False, False)
        self.canvas = tk.Canvas(self.root, width=SIZE[0], height=SIZE[1], highlightthickness=0, bg='#252b39')
        self.canvas.pack()
        self.root.update()
        self.mouse = MouseController(user.GetAncestor(self.root.winfo_id(), 2), dry_run=False)
        self.stop_file, self.log = stop_file, log
        self.scenario = self.make_scenario()
        self.stopped = False
        self.pressed = None
        self.armed = None
        self.last = None
        self.last_drawn = None
        self.dwm_flush = C.WinDLL('dwmapi').DwmFlush
        self.cursor = W.POINT()
        user.GetCursorPos.argtypes = [C.POINTER(W.POINT)]
        user.ScreenToClient.argtypes = [W.HWND, C.POINTER(W.POINT)]
        self.cursor_client = lambda: (
            (self.cursor.x, self.cursor.y)
            if user.GetCursorPos(C.byref(self.cursor))
            and user.ScreenToClient(self.mouse.hwnd, C.byref(self.cursor)) else None)
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.root.bind('<Escape>', self.stop)
        self.root.protocol('WM_DELETE_WINDOW', self.stop)
        self.root.lift()
        self.root.focus_force()
        user.SetForegroundWindow.argtypes = [W.HWND]
        user.SetForegroundWindow.restype = W.BOOL
        activated = user.SetForegroundWindow(self.mouse.hwnd)
        self.log('window_activation',dict(expected=self.mouse.hwnd,
                 foreground=user.GetForegroundWindow(), activated=bool(activated)))

    def make_scenario(self):
        return Scenario()

    def stop(self, _=None):
        self.stopped = True
        self.mouse.emergency_stop()

    def press(self, event):
        self.pressed = (event.x, event.y)
        self.log('window_button_down', dict(action=self.armed, point=self.pressed))

    def release(self, event):
        pressed, self.pressed = self.pressed, None
        self.log('window_button_up', dict(action=self.armed, point=(event.x,event.y)))
        if self.armed is None or pressed is None or self.stopped or self.stop_file.exists():
            return
        action = self.armed
        plan = mouse_plan(action)
        start = plan['point'] if plan['kind'] == 'click' else plan['from']
        end = plan['point'] if plan['kind'] == 'click' else plan['to']
        if (max(abs(a-b) for a,b in zip(pressed, (start['x'], start['y']))) <= 12
                and max(abs(event.x-end['x']), abs(event.y-end['y'])) <= 12):
            self.armed = None
            self.scenario.issue(dict(plan, mock_action=action))
            self.log('window_event_verified', dict(action=action, start=pressed, end=(event.x,event.y)))

    def draw(self, state):
        # Capture tokens are per observation. They do not require repainting
        # identical canvas content while waiting for a new verified state.
        visual = {key: value for key, value in state.items() if key != 'client_evidence_frame'}
        if visual == self.last_drawn:
            return
        self.last_drawn = visual
        canvas = self.canvas
        canvas.delete('all')
        phase = value(state['phase'])
        canvas.create_text(360, 22, text=f'{TITLE} | {phase} | Escape to stop', fill='white')
        targets = {}
        if phase == 'hero_selection':
            targets = {hero_point(i): f'Hero {i+1}' for i in range(4)}
        elif phase == 'shopping':
            targets = dict(zip(BUTTONS.values(), ('Refresh', 'Freeze', 'Upgrade', 'End turn')))
            fields = state['fields']
            targets.update({SHOP: f"Shop {state['zones']['shop']['count']['value']}", HAND: 'Hand',
                            BOARD: 'Board', SELL: 'Sell here'})
            canvas.create_text(360, 125, fill='white', text=f"Gold {value(fields['gold'])} | Tier {value(fields['tavern'])} | Frozen {value(fields['frozen'])} | Step {STAGES[self.scenario.step]}")
        for (x,y), label in targets.items():
            canvas.create_rectangle(x-64,y-22,x+64,y+22,fill='#405878',outline='white')
            canvas.create_text(x,y,text=label,fill='white')

    def capture(self):
        from hs_observer.capture import capture_window
        image, metadata = capture_window(title=TITLE, with_metadata=True)
        return dict(sha256=pixel_hash(image), window=metadata['window'], screenshot=metadata['screenshot'])

    def observe(self):
        for attempt in range(50 if self.last is None else 12):
            self.root.update()
            if self.stopped or self.stop_file.exists():
                self.stop()
                raise StopIteration
            if self.mouse.user.GetForegroundWindow() != self.mouse.hwnd:
                self.log('observation_retry', dict(attempt=attempt+1, reason='sandbox_focus_unavailable',
                         expected=self.mouse.hwnd, actual=self.mouse.user.GetForegroundWindow()))
                time.sleep(.1)
                continue
            observation = self.prepare_frame()
            self.root.update()
            try:
                self.dwm_flush()
                first = self.capture()
                time.sleep(.035)
                self.dwm_flush()
                capture = self.capture()
                if (capture['window']['id'] != self.mouse.hwnd
                        or (capture['screenshot']['width'], capture['screenshot']['height']) != SIZE):
                    self.log('observation_retry', dict(reason='sandbox_window_geometry_mismatch',
                                                       expected=dict(hwnd=self.mouse.hwnd, size=SIZE), actual=capture))
                    continue
                if capture != first:
                    self.log('observation_retry', dict(reason='sandbox_render_unsettled',
                                                       expected=first, actual=capture))
                    continue
                observation.update(pixel_sha256=capture['sha256'], capture_metadata=capture,
                                   clock=time.monotonic(),
                                   source=observation.get('source', 'owned_sandbox_pixels_and_fixture'))
            except (RuntimeError, OSError) as error:
                self.log('observation_retry', dict(attempt=attempt+1, reason=str(error)))
                time.sleep(.1)
                continue
            self.last = observation
            return observation
        raise StopIteration

    def prepare_frame(self):
        observation = self.scenario.observe()
        self.draw(observation['state'])
        observation['scenario_actions'] = self.scenario.allowed()
        return observation

    def preflight(self, observation, decision):
        if self.stopped or self.stop_file.exists():
            self.stop()
            return False
        self.root.update()
        try:
            capture = self.capture()
        except (RuntimeError, OSError) as error:
            capture = dict(error=str(error))
        focus = self.mouse.user.GetForegroundWindow()
        checks = preflight_checks(observation, decision, capture, focus, time.monotonic(), self.mouse.hwnd)
        passed = all(check['ok'] for check in checks.values())
        self.log('input_preflight', dict(frame_id=observation['frame_id'], action=decision['action'],
                                         passed=passed, checks=checks, capture_error=capture.get('error')))
        return passed

    def transport(self, plan):
        if self.stopped or self.stop_file.exists():
            self.stop()
            raise RuntimeError('STOP before input')
        action = 0 if plan['kind'] == 'wait' else int(next(iter(self.last['geometry'])))
        command = mouse_plan(0) if action == 0 else plan
        self.armed = action
        execute_plan(self.mouse, command, bounds=SIZE)
        self.log('mouse_command', dict(action=action, command=command, target='owned_sandbox',
                                       actual_cursor_client=self.cursor_client()))


def gym_points(action):
    """Local canvas hit areas, in the order of crates/taverngym/src/actions.rs."""
    if type(action) is not int or not 0 <= action < 245:
        raise ValueError('Unknown simulator action')
    if action < 8:
        return ((45+90*action, 79),)
    if action < 16:
        return ((44+79*(action-8), 153), (360, 367))
    if action < 23:
        return ((90+90*(action-16), 233), (671, 153))
    if action < 30:
        return ((90+90*(action-23), 233),)
    if action < 46:
        row, col = divmod(action-30, 8)
        return ((45+90*col, 170+80*row),)
    if action < 126:
        hand, pos = divmod(action-46, 8)
        return ((36+72*hand, 367), (45+90*pos, 298))
    if action < 196:
        hand, board = divmod(action-126, 7)
        return ((36+72*hand, 367), (90+90*board, 233))
    start, end = divmod(action-196, 7)
    return ((90+90*start, 233), (45+90*end, 298))


def gym_plan(action):
    points = [dict(x=x, y=y) for x,y in gym_points(action)]
    if len(points) == 1:
        return dict(kind='click', point=points[0])
    return {'kind':'drag', 'from':points[0], 'to':points[1]}


def decode_gesture(legal, start, end):
    def hit(a, b):
        return max(abs(a[0]-b[0]), abs(a[1]-b[1])) <= 10
    matches = []
    for action in legal:
        points = gym_points(action)
        if hit(start, points[0]) and hit(end, points[-1]):
            matches.append(action)
    if len(matches) != 1:
        raise ValueError('Gesture has no unique legal target')
    return matches[0]


class GymWindow(DemoWindow):
    """Only real button events on this process-owned canvas may submit a move."""
    def make_scenario(self):
        return None

    def capture(self):
        import cv2
        from hs_observer.capture import capture_window
        image, metadata = capture_window(title=TITLE, with_metadata=True)
        previous = getattr(self, '_previous', None)
        if previous is not None and image.shape == previous.shape:
            diff = cv2.absdiff(image,previous)
            self.delta = cv2.boundingRect((diff.max(axis=2)>0).astype('uint8'))
        self._previous = image
        return dict(sha256=pixel_hash(image), window=metadata['window'], screenshot=metadata['screenshot'])

    def wait_for_focus(self):
        self.canvas.create_text(360,240,text='Activate this window to start TavernGym  |  Esc to stop',
                                fill='white',font=('Segoe UI',14))
        deadline = time.monotonic()+30
        while time.monotonic() < deadline:
            self.root.update()
            if self.stopped or self.stop_file.exists():
                raise RuntimeError('STOP before start')
            if self.mouse.user.GetForegroundWindow() == self.mouse.hwnd:
                return
            time.sleep(.05)
        raise RuntimeError('Local window did not receive focus within 30 seconds')

    def prepare_frame(self):
        return dict(frame_id=self.frame_id, source='owned_taverngym_window')

    def release(self, event):
        start, self.pressed = self.pressed, None
        if self.armed is None or start is None:
            return
        self.armed = None
        self.receipt = (start, (event.x, event.y))
        self.log('window_gesture', dict(frame_id=self.frame_id, points=self.receipt))

    def render(self, frame_id, obs, action):
        from hs_observer.schema import CARD_INDEX, FEATURE_INDEX
        from partial_agent.observation import tables
        import taverngym
        self.frame_id = frame_id
        f, ids = obs['features'], obs['cards']
        c = self.canvas
        c.delete('all')
        def label(x,y,text,color='#e0e9fa'):
            c.create_text(x,y,text=text,fill=color,font=('Segoe UI', 9))
        def tile(point, text, width=39):
            x,y = point
            active = point in gym_points(action)
            c.create_rectangle(x-width,y-20,x+width,y+20,fill='#285d57' if active else '#384760',
                               outline='#5affc3' if active else '#72829d')
            label(x,y,text)
        def card(area,i):
            idx = ids[CARD_INDEX[f'{area}[{i}]']]
            return tables()[1].get(int(idx),{}).get('name','')[:9]
        label(360,22,f"TavernGym  /  {frame_id}    Turn {round(f[0]*20)}    Gold {round(f[7]*10)}    "
                     f"Tier {round(f[10]*6)}    Frozen {bool(f[15])}    Esc to stop")
        for i,name in enumerate(('End turn','Refresh','Freeze','Upgrade','Power 1','Power 2','Gift','Cancel')):
            tile(gym_points(i)[0],name)
        if any(obs['action_mask'][30:46]):
            label(360,120,'Hero selection' if f[1] else 'Choice')
            for i,enabled in enumerate(obs['action_mask'][30:46]):
                if enabled:
                    tile(gym_points(i+30)[0],f"{i+1}\n{card('choice',i)}")
        else:
            label(360,117,'Shop    /    current simulator prices')
            for i in range(8):
                if f[FEATURE_INDEX[f'shop[{i}].present']]:
                    cost = round(f[FEATURE_INDEX[f'shop[{i}].cost']]*5)
                    tile(gym_points(i+8)[0],f"{card('shop',i)}\n{cost}",36)
            tile(gym_points(16)[1],'Sell')
            label(360,196,'Board')
            for i in range(7):
                if f[FEATURE_INDEX[f'board[{i}].present']]:
                    tile(gym_points(i+16)[0],card('board',i))
            for i in range(8):
                tile(gym_points(46+i)[1],f'Pos {i}')
            label(360,331,'Hand')
            c.create_rectangle(2,343,718,391,outline='#5affc3' if 8 <= action < 16 else '#72829d')
            for i in range(10):
                if f[FEATURE_INDEX[f'hand[{i}].present']]:
                    tile(gym_points(46+i*8)[0],card('hand',i)[:7],32)
        label(360,424,'BC + GRU    /    '+taverngym.action_name(action),'#5affc3')
        label(360,455,'Local simulator only    /    Previous actions verified')

    def submit(self, index, obs, action, plan, check):
        self.render(f'move {index+1}', obs, action)
        for attempt in range(3):
            try:
                observation = self.observe()
            except StopIteration:
                if self.stopped or self.stop_file.exists():
                    raise RuntimeError('STOP before gesture') from None
                if self.mouse.user.GetForegroundWindow() != self.mouse.hwnd:
                    raise RuntimeError('Local window did not receive focus') from None
            else:
                proof = dict(frame_id=observation['frame_id'], pixel_sha256=observation['pixel_sha256'])
                decision = dict(action=action, geometry={str(action):proof})
                if self.preflight(observation, decision):
                    break
            self.log('gym_reobserve',dict(attempt=attempt+1, changed_box=getattr(self,'delta',None),
                                          cursor=self.cursor_client()))
        else:
            raise RuntimeError('Local capture unavailable or unstable')
        check()
        if self.stopped or self.stop_file.exists() or time.monotonic()-observation['clock'] > MAX_AGE:
            raise RuntimeError('STOP or stale observation')
        self.pressed = self.receipt = None
        self.armed = action
        try:
            execute_plan(self.mouse, plan, bounds=SIZE)
            deadline = time.monotonic()+1
            while self.receipt is None and time.monotonic() < deadline:
                self.root.update()
                if self.stopped or self.stop_file.exists() or self.mouse.user.GetForegroundWindow()!=self.mouse.hwnd:
                    raise RuntimeError('STOP or lost focus during gesture')
                time.sleep(.005)
            if self.receipt is None:
                raise RuntimeError('No window receipt. No resend.')
            return self.receipt
        finally:
            self.armed = None


def state_digest(env):
    return hashlib.sha256(env.state_json().encode()).hexdigest()


class GymSession:
    """A second deterministic SoloEnv predicts the complete result before dispatch."""
    def __init__(self, seed, stop_file, log, window=None):
        import taverngym
        self.reference = taverngym.BattlegroundsEnv(seed=seed)
        self.expected, _ = self.reference.reset(seed=seed)
        self.stop_file, self.log, self.window = stop_file, log, window
        self.verified = 0
        self.pending = None
        self.log('gym_start',dict(seed=seed, mode='owned_sendinput' if window else 'DRY_RUN',
                                  official_client_input_sent=False))

    def request(self, env, obs, index, order, selected):
        import taverngym
        before = state_digest(env)
        legal = [i for i,v in enumerate(obs['action_mask']) if v]
        if (self.pending is not None or index != self.verified or selected not in legal
                or before != state_digest(self.reference)
                or not all((self.expected[k] == obs[k]).all() for k in self.expected)):
            raise RuntimeError('Unverified previous action or inconsistent simulator observation')
        plan = gym_plan(selected)
        self.pending = selected
        self.expected, _, self.done, truncated, self.info = self.reference.step(selected)
        self.after = state_digest(self.reference)
        if truncated or self.info['illegal'] is not None or self.after == before:
            raise RuntimeError('No valid predicted transition')
        self.log('gym_decision', dict(index=index, action=selected, name=taverngym.action_name(selected),
                 rank=order.index(selected)+1, raw=order[0], legal=legal, before=before,
                 expected=self.after, plan=plan, source='local_simulator_native_oracle_not_screen'))
        def check():
            if self.stop_file.exists() or before != state_digest(env):
                raise RuntimeError('STOP or changed simulator state')
        check()
        if self.window:
            start,end = self.window.submit(index,obs,selected,plan,check)
        else:
            command = execute_plan(MouseController(dry_run=True),plan,bounds=SIZE)
            start,end = [(p['x'],p['y']) for p in (command.get('point') or command['from'],
                                                     command.get('point') or command['to'])]
        check()
        received = decode_gesture(legal,start,end)
        self.log('gym_gesture',dict(index=index, action=received, start=start,end=end,
                                    input_sent=self.window is not None))
        return received

    def verify(self, env, obs, done, info):
        actual = state_digest(env)
        ok = (self.pending is not None and actual == self.after and done == self.done and info == self.info
              and all((self.expected[k] == obs[k]).all() for k in self.expected))
        self.log('gym_verification',dict(index=self.verified,action=self.pending,actual=actual,
                 turn=info['turn'],done=done,status='confirmed' if ok else 'mismatch'))
        if not ok:
            raise RuntimeError('Simulator transition mismatch. No resend.')
        self.pending = None
        self.verified += 1


def run_headless(agent, stop_file, log, *, drop_input=False):
    scenario, mouse = Scenario(), MouseController(dry_run=True)
    last = None

    def observe():
        nonlocal last
        if stop_file.exists():
            mouse.emergency_stop()
            raise StopIteration
        last = scenario.observe()
        last['scenario_actions'] = scenario.allowed()
        return last

    def transport(plan):
        if stop_file.exists():
            mouse.emergency_stop()
            raise RuntimeError('STOP before input')
        action = 0 if plan['kind'] == 'wait' else int(next(iter(last['geometry'])))
        command = execute_plan(mouse, mouse_plan(0) if action == 0 else plan, bounds=SIZE)
        log('mouse_command', dict(action=action, command=command, target='headless_fixture', input_sent=False))
        if not drop_input:
            scenario.issue(dict(command, mock_action=action))

    return autonomous_loop(observe, DecisionController(agent).decide, transport,
                           log, frame_limit=100, blocked_grace_frames=3)


def replay(events):
    observations = iter(event['payload'] for event in events if event['event'] == 'observation')
    decisions = iter(event['payload'] for event in events if event['event'] == 'decision')
    recorded = [(event['event'], event['payload']) for event in events
                if event['event'] in ('input_submitted', 'verification')]
    rebuilt = []
    checks = [e['payload'] for e in events if e['event'] == 'input_preflight']
    preflights = iter(checks)

    def decide(observation):
        decision = next(decisions)
        observation['geometry'] = decision.get('geometry', {})
        return decision

    def preflight(observation, decision):
        check = next(preflights)
        if (check['frame_id'], check['action']) != (observation['frame_id'], decision['action']):
            raise ValueError('Preflight refers to a different observation or action')
        return check['passed']

    outcome = autonomous_loop(lambda: next(observations), decide, lambda _: None,
                              lambda name, data: rebuilt.append((name,data))
                              if name in ('input_submitted','verification') else None,
                              frame_limit=100, blocked_grace_frames=3,
                              preflight=preflight if checks else None)
    if rebuilt != recorded:
        raise ValueError('Replay diverged from recorded decisions or verifications')
    commands = [e['payload'] for e in events if e['event'] == 'mouse_command']
    submissions = [payload for name, payload in recorded if name == 'input_submitted']
    if len(commands) != len(submissions) or any(
            command['action'] != submission['action'] or command['command'] !=
            (mouse_plan(0) if submission['action'] == 0 else submission['plan'])
            for command, submission in zip(commands, submissions)):
        raise ValueError('Replay mouse commands do not match the submitted plans')
    return outcome, len(rebuilt)


def replay_gym(events):
    """Reapply recorded gestures to a fresh simulator without a mouse or model."""
    import taverngym
    records = iter(e for e in events if e['event'] in {
        'gym_start','gym_decision','gym_gesture','gym_verification','gym_summary','outcome'})
    def take(name):
        record = next(records,None)
        if not record or record['event'] != name:
            raise ValueError(f'Incomplete simulator replay, expected {name}')
        return record['payload']
    start = take('gym_start')
    seed = start['seed']
    env = taverngym.BattlegroundsEnv(seed=seed)
    obs,_ = env.reset(seed=seed)
    total = sum(e['event']=='gym_decision' for e in events)
    if not 1 <= total <= 2000:
        raise ValueError('Invalid decision count')
    for index in range(total):
        decision, gesture, verification = (take('gym_decision'),take('gym_gesture'),take('gym_verification'))
        legal = [i for i,v in enumerate(obs['action_mask']) if v]
        action = decode_gesture(legal,gesture['start'],gesture['end'])
        if (any(r['index'] != index or r['action'] != action for r in (decision,gesture,verification))
                or decision['legal'] != legal or decision['plan'] != gym_plan(action)
                or decision['before'] != state_digest(env)):
            raise ValueError(f'Decision or gesture mismatch at {index}')
        obs,_,done,truncated,info = env.step(action)
        if (truncated or info['illegal'] is not None or verification['status'] != 'confirmed'
                or done != verification['done'] or info['turn'] != verification['turn']
                or not decision['expected'] == verification['actual'] == state_digest(env)):
            raise ValueError(f'Transition mismatch at {index}')
    summary = take('gym_summary')
    outcome = take('outcome')
    if (summary['verified'] != total or summary['decisions'] != total or summary['completed'] != done
            or info['placement'] != summary['placement'] or next(records,None) is not None
            or outcome['status'] != ('game_over' if done else 'action_limit')):
        raise ValueError('Inconsistent simulator summary')
    print(f"Replay OK, {total} verified actions, {outcome['status']}, no input")
    return 0


def run_gym(agent, args, log):
    window = None
    try:
        if args.sendinput:
            window = GymWindow(args.stop_file, log)
            window.wait_for_focus()
        session = GymSession(args.seed,args.stop_file,log,window)
        result = native_match(agent,args.seed,args.max_actions,sandbox=session)
        summary = result['summary']
        summary.update(verified=session.verified, mode='owned_sendinput' if window else 'DRY_RUN')
        print(json.dumps(summary))
        log('gym_summary',summary)
        return 'game_over' if summary['completed'] else 'action_limit'
    except Exception as error:
        reason = str(error) or 'STOP or capture unavailable'
        log('gym_stopped',dict(reason=reason))
        print(f'Stopped: {reason}')
        return 'stopped'
    finally:
        if window:
            window.stop()
            window.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay', type=Path)
    parser.add_argument('--headless', action='store_true', help='Run the same scenario with DRY_RUN input')
    parser.add_argument('--gym',action='store_true',help='Full local TavernGym match, DRY_RUN by default')
    parser.add_argument('--sendinput',action='store_true',help='Use only the owned --gym window')
    parser.add_argument('--seed',type=int,default=1701)
    parser.add_argument('--max-actions',type=int,default=2000)
    parser.add_argument('--log', type=Path)
    parser.add_argument('--stop-file', type=Path, default=Path('runs/STOP_AUTONOMOUS_DEMO'))
    parser.add_argument('--checkpoint', type=Path, default=CHECKPOINT)
    args = parser.parse_args()
    if args.sendinput and (not args.gym or args.headless or args.replay):
        parser.error('--sendinput requires --gym without --headless or --replay')
    if (args.gym and args.replay) or not 1 <= args.max_actions <= 2000:
        parser.error('Choose gym or replay. Action limit must be 1..2000.')
    if args.log is None:
        args.log = Path('runs') / ('autonomous_demo_'+uuid.uuid4().hex[:12]+'.jsonl')
    if args.replay:
        events = [json.loads(line) for line in args.replay.read_text(encoding='utf-8').splitlines()]
        if any(event['event'] == 'gym_start' for event in events):
            return replay_gym(events)
        outcome, count = replay(events)
        print(f'Replay: {outcome}, {count} transaction events')
        return 0 if outcome == 'game_over' else 1
    if args.stop_file.exists():
        parser.error(f'STOP active: {args.stop_file}')
    agent = PartialRecommender(args.checkpoint)
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open('x', encoding='utf-8') as stream:
        def log(event, payload):
            stream.write(json.dumps(dict(event=event, payload=payload), ensure_ascii=False)+'\n')
            stream.flush()
        if args.gym:
            outcome = run_gym(agent,args,log)
        elif args.headless:
            outcome = run_headless(agent, args.stop_file, log)
        else:
            demo = DemoWindow(args.stop_file, log)
            try:
                outcome = autonomous_loop(demo.observe, DecisionController(agent).decide, demo.transport,
                                          log, frame_limit=100, blocked_grace_frames=3, dispatch_clock=time.monotonic,
                                          preflight=demo.preflight)
            finally:
                demo.stop()
                demo.root.destroy()
        log('outcome', dict(status=outcome, official_client_input_sent=False))
    print(f'{outcome}: {args.log}')
    return 0 if outcome in ('game_over','action_limit') else 1


if __name__ == '__main__':
    raise SystemExit(main())
