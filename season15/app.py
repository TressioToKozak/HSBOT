"""Watch the agent play whole TavernGym matches with the physical mouse in its own window.

The input transport accepts only a window created by this process; no other program is controlled.
"""
import argparse
import ctypes
import ctypes.wintypes
import json
import os
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import numpy as np
import taverngym
import torch

from mouse_controller import MouseController

from . import contract as C
from .gestures import BUTTONS, Fit, HAND_Y, HERO_Y, LEFT, RIGHT, SIZE, Scene, decode, gesture
from .model import load, masked
from .session import NoRepeat, Stopped, VerifiedMatch, kind, legal_mask

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT.parent / 'HSBOT - Test/bg_data'  # Optional and read-only; cards are drawn without it.
BACK, PANEL, TEXT, DIM, GREEN, GOLD, RED = '#1d2430', '#151a23', '#eef2f7', '#8b98ab', '#5affa0', '#ffcf5a', '#ff6b6b'
COLORS = dict(buy='#3f6fb5', sell='#a8553f')
KEYWORDS = dict(TAUNT='Prow', DIVINE_SHIELD='Tarcza', WINDFURY='Furia', REBORN='Odr', VENOMOUS='Jad', POISONOUS='Jad',
                RESILIENT='Odp', MAGNETIC='Mag', STEALTH='Ukr')


class SandboxMouse(MouseController):
    """The existing transport with visible cursor travel. Never given live metadata."""

    def __init__(self, hwnd, speed, stop_requested, size=SIZE):
        super().__init__(hwnd, dry_run=False, stop_requested=stop_requested)
        self.speed, self.size = speed, size

    def _glide(self, start, end):
        distance = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** .5
        steps = max(4, round(min(.45, .1 + distance / 2500) / self.speed / .012))
        for step in range(1, steps + 1):
            t = step / steps
            t = t * t * (3 - 2 * t)
            self._move(start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t)
            self.stopped.wait(.012)

    def _cursor(self):
        point, origin = ctypes.wintypes.POINT(), ctypes.wintypes.POINT(0, 0)
        self.user.GetCursorPos(ctypes.byref(point))
        self.user.ClientToScreen(self.hwnd, ctypes.byref(origin))
        return (min(max(point.x - origin.x, 1), self.size[0] - 2), min(max(point.y - origin.y, 1), self.size[1] - 2))

    def _gesture(self, x, y, destination):
        with self.lock:
            self._check_running()
            self._glide(self._cursor(), (x, y))
            self._check_running()
            self._position(x, y)
            try:
                self._send(0x0002)
                self.left_down = True
                self.stopped.wait(.05)
                if destination is not None:
                    self._glide((x, y), destination)
                    self.stopped.wait(.04)
                self._check_running()
            finally:
                self.release_all()


class Art:
    def __init__(self):
        self.paths, self.cache = {}, {}
        try:
            from PIL import Image, ImageTk
            self.Image, self.ImageTk = Image, ImageTk
            folder = sorted((ART / 'snapshots').iterdir())[-1]
            keys = {c['key']: c['external_id'] for c in json.loads((folder / 'catalog.json').read_text('utf-8'))['cards']
                    if c['variant'] == 'normal' and c['kind'] in ('minion', 'spell', 'tavern_spell')}
            for asset in json.loads((folder / 'assets.json').read_text('utf-8')):
                if asset['role'] == 'render' and asset['status'] == 'ok' and asset['key'] in keys:
                    self.paths[keys[asset['key']]] = ART / asset['path']
        except (ImportError, OSError, IndexError, ValueError, KeyError) as error:
            print('Grafiki kart niedostepne, rysuje same opisy:', error)

    def get(self, card_id, size):
        key = card_id.removesuffix('_G'), size
        if key not in self.cache:
            image = None
            if key[0] in self.paths:
                try:
                    with self.Image.open(self.paths[key[0]]) as source:
                        w, h = source.size
                        crop = source.convert('RGB').crop((int(w * .24), int(h * .15), int(w * .84), int(h * .47)))
                    image = self.ImageTk.PhotoImage(crop.resize(size))
                except OSError:
                    pass
            if len(self.cache) > 400:
                self.cache.clear()
            self.cache[key] = image
        return self.cache[key]


def open_root():
    """Tk on Windows occasionally fails to read its own scripts at start; a second try works."""
    for attempt in range(5):
        try:
            return tk.Tk()
        except tk.TclError:
            if attempt == 4:
                raise
            time.sleep(.2)


def describe(action, view, scene):
    me, name = view['me'], kind(action)

    def card(zone, index):
        return zone[index]['name'] if index < len(zone) else '?'
    hand = visible_hand(view)
    if name == 'buy':
        return 'Kup: ' + card(me['shop'], action - 8)
    if name == 'sell':
        return 'Sprzedaj: ' + card(me['board'], action - 16)
    if name == 'activate':
        return 'Aktywuj: ' + card(me['board'], action - 23)
    if name == 'play':
        h, position = divmod(action - 46, 8)
        minion = h < len(hand) and hand[h]['type'] == 'minion'
        return f"{'Zagraj' if minion else 'Rzuć'}: {card(hand, h)}" + (f' (miejsce {position + 1})' if minion else '')
    if name == 'magnetize':
        h, b = divmod(action - 126, 7)
        return f"Dołącz: {card(hand, h)} → {card(me['board'], b)}"
    if name == 'move':
        a, b = divmod(action - 196, 7)
        return f"Przestaw: {card(me['board'], a)} → {b + 1}"
    if name == 'choose':
        return 'Wybierz: ' + option_label(view, scene, action - 30)[0]
    if name == 'hero_power':
        powers = me['hero_powers']
        return 'Moc: ' + (powers[action - 4].get('name') or '?' if action - 4 < len(powers) else '?')
    return dict(end='Zakończ turę', refresh='Odśwież tawernę', freeze='Zamroź', upgrade='Ulepsz tawernę',
                dark_gift='Mroczny dar', cancel='Anuluj', hand_page='Następna strona ręki')[name]


def visible_hand(view):
    start = view['hand_page'] * 10
    return view['me']['hand'][start:start + 10]


def option_label(view, scene, index):
    """Title and description of one option of the open choice."""
    pending = view['me']['pending'] or {}
    if scene.targets:
        zone, i = scene.targets[index]
        return (visible_hand(view) if zone == 'hand' else view['me'][zone])[i]['name'], ''
    if index == pending.get('leave'):
        return 'Wyjdź', ''
    options = pending.get('options') or []
    option = options[index] if index < len(options) else {}
    if isinstance(option, str):
        return option, ''
    if not isinstance(option, dict):
        return f'Opcja {index + 1}', ''
    if 'name' in option:
        text = option.get('text') or (option.get('hero_power') or {}).get('text') or ''
        return option['name'], text
    nested = option.get('reward') or option.get('card') or {}
    return (nested.get('name') or option.get('text') or f'Opcja {index + 1}') if isinstance(nested, dict) \
        else f'Opcja {index + 1}', nested.get('text', '') if isinstance(nested, dict) else ''


def observe(game):
    """View for drawing, plus the scene geometry that both the cursor and the decoder use."""
    view = json.loads(game.view(0))
    view['hand_page'] = json.loads(game.state_json())['players'][0]['hand_page']
    me, mask = view['me'], legal_mask(game)
    options = np.flatnonzero(mask[30:46])
    count, targets = int(options.max()) + 1 if len(options) else 0, []
    pending = me['pending']
    if count and pending and pending.get('kind') == 'target':
        places = {}
        for zone, cards in (('board', me['board']), ('shop', me['shop']), ('hand', visible_hand(view))):
            for i, item in enumerate(cards):
                for key in ('eid', 'sid', 'hid'):
                    if item.get(key) is not None:
                        places.setdefault(item[key], (zone, i))
        targets = [places.get(t) for t in pending['targets'][:count]]
        if None in targets or len(set(targets)) != len(targets):
            targets = []  # A target that is not on the table: show every option in the overlay instead.
    scene = Scene(len(me['shop']), len(me['board']), [h['type'] == 'minion' for h in visible_hand(view)],
                  count, targets)
    return view, scene, mask


class Player:
    """Greedy policy with the loop guard; also returns its best alternatives for the preview."""

    def __init__(self, path):
        self.model, self.report = load(path)
        self.guard = NoRepeat()

    def choose(self, game, mask):
        raw = game.observe(0)
        allowed = self.guard.allowed(game.turn, raw, mask)
        with torch.inference_mode():
            logits = self.model(torch.tensor(np.frombuffer(raw[0], '<f4'))[None],
                                torch.tensor(np.frombuffer(raw[1], '<i4'))[None].long())[0]
            p = masked(logits, torch.from_numpy(allowed)[None]).softmax(1)[0]
        best = p.argsort(descending=True)[:6].tolist()
        self.guard.chosen(best[0])
        return best[0], [(a, float(p[a])) for a in best if allowed[a]]


class App:
    def __init__(self, args):
        self.args, self.player = args, Player(args.model)
        ctypes.windll.user32.SetProcessDPIAware()
        self.user = ctypes.WinDLL('user32')
        self.root = open_root()
        self.root.title('AutoTavern 37.2.2 | lokalny bot')
        self.root.configure(bg=PANEL)
        screen = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        size = SIZE if args.windowed else screen
        self.fit = Fit(*size)
        self.root.geometry(f'{size[0]}x{size[1]}+{max(0, (screen[0] - size[0]) // 2)}+0')
        self.canvas = tk.Canvas(self.root, width=size[0], height=size[1], bg=BACK, highlightthickness=0)
        self.canvas.pack()
        self.art = Art()
        self.stopped = self.closed = self.paused = self.finished = False
        self.match = self.view = self.scene = self.press = self.receipt = self.ghost = None
        self.armed = False
        self.history, self.results, self.choices, self.chosen = deque(maxlen=12), [], [], None
        self.status = 'Start'
        self.counts = dict(moves=0, retries=0)
        self.folder = ROOT / 'runs/season15_games' / f'{datetime.now():%Y%m%d_%H%M%S}_{os.getpid()}'
        self.folder.mkdir(parents=True)
        self.canvas.bind('<ButtonPress-1>', self.on_press)
        self.canvas.bind('<B1-Motion>', self.on_motion)
        self.canvas.bind('<ButtonRelease-1>', self.on_release)
        self.root.bind('<Escape>', lambda _: self.close() if self.finished else self.stop('ESC'))
        self.root.bind('<space>', lambda _: setattr(self, 'paused', not self.paused))
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        if args.no_mouse:
            self.root.withdraw()  # A test run must not cover or take focus from what the person is doing.
        elif not args.windowed:
            self.root.attributes('-fullscreen', True)
        else:
            self.root.resizable(False, False)
        self.root.update()
        self.user.GetAncestor.restype = ctypes.c_void_p
        hwnd = self.user.GetAncestor(ctypes.c_void_p(self.root.winfo_id()), 2)
        self.user.GetAsyncKeyState(0x1B)  # Forget presses made before the start.
        self.mouse = None if args.no_mouse else SandboxMouse(hwnd, args.speed, self.stop_requested, size)

    # ---- stopping

    def stop_requested(self):
        """Also called from the mouse thread between single cursor steps."""
        escape = not self.args.no_mouse and self.user.GetAsyncKeyState(0x1B) & 0x8001
        if not self.stopped and (escape or self.args.stop_file.exists()):
            self.stop('ESC lub plik STOP')
        return self.stopped

    def stop(self, reason):
        if not self.stopped:
            self.stopped, self.stop_reason, self.stop_time = True, reason, time.monotonic()
            if self.match:
                self.match.stop()

    def close(self):
        self.stop('zamknięcie okna')
        self.closed = True

    def check(self):
        if self.stop_requested():
            raise Stopped(self.stop_reason)

    def pump(self, seconds=0.):
        """Keep the window alive while waiting."""
        end = time.monotonic() + seconds
        while True:
            self.root.update()
            self.check()
            if time.monotonic() >= end:
                return
            time.sleep(.005)

    # ---- mouse events of this window are the only source of moves

    def on_press(self, event):
        if self.armed:
            self.press = self.fit.to_design((event.x, event.y))

    def on_motion(self, event):
        if self.press and self.armed:
            self.canvas.delete('ghost')
            w, h = 34 * self.fit.scale, 46 * self.fit.scale
            self.canvas.create_rectangle(event.x - w, event.y - h, event.x + w, event.y + h, outline=GREEN,
                                         width=3, tags='ghost')

    def on_release(self, event):
        if self.press and self.armed:
            self.receipt = self.press, self.fit.to_design((event.x, event.y))
        self.press = None

    def focused(self):
        return self.mouse is None or self.mouse.user.GetForegroundWindow() == self.mouse.hwnd

    def wait_ready(self):
        while self.paused or not self.focused():
            self.status = 'PAUZA: spacja wznawia' if self.paused else 'PAUZA: kliknij to okno, aby wznowić'
            self.draw()
            self.pump(.2)

    def perform(self, action):
        """Gesture -> window events -> decoded action. Nothing is applied until they agree."""
        start, end = (p and self.fit.to_window(p) for p in gesture(self.scene, action))
        attempt = 0
        while True:
            attempt += 1
            self.wait_ready()
            self.status = 'Gra' if attempt == 1 else f'Ruch zakłócony, próba {attempt}'
            self.draw()
            self.press = self.receipt = None
            if self.mouse is None:
                self.armed = True
                # A hidden window receives no mouse events, so its handlers are called directly.
                points = [SimpleNamespace(x=round(p[0]), y=round(p[1])) for p in (start, end or start)]
                self.on_press(points[0])
                self.on_motion(points[1])
                self.on_release(points[1])
                self.armed = False
                self.pump(.25 / self.args.speed)
            else:
                self.armed, failure = True, []

                def work():
                    try:
                        self.mouse.drag_and_drop(*start, *end) if end else self.mouse.left_click(*start)
                    except (RuntimeError, ValueError, OSError) as error:
                        failure.append(error)
                thread = Thread(target=work, daemon=True)
                thread.start()
                try:
                    while thread.is_alive():
                        self.root.update()
                        time.sleep(.004)
                    limit = time.monotonic() + .6
                    while self.receipt is None and not failure and time.monotonic() < limit:
                        self.pump(.005)
                finally:
                    self.armed = False
                    self.canvas.delete('ghost')
                self.check()
            if self.receipt and decode(self.scene, *self.receipt) == action:
                return
            self.counts['retries'] += 1
            self.log('gesture_rejected', dict(action=action, receipt=self.receipt))
            self.pump(.3)
            if attempt % 5 == 0:
                self.paused = True  # Someone is using the mouse: wait for them instead of fighting over it.

    # ---- drawing

    def log(self, event, payload):
        with (self.folder / 'log.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(event=event, payload=payload), ensure_ascii=False) + '\n')

    def text(self, x, y, value, size=10, fill=TEXT, anchor='center', width=0, bold=False):
        self.canvas.create_text(x, y, text=value, font=('Segoe UI', -round(size * 4 / 3 * self.fit.scale), 'bold' if bold else 'normal'), fill=fill,
                                anchor=anchor, width=round(width * self.fit.scale))

    def card(self, rect, card, *, price=None, border='#55657d'):
        x0, y0, x1, y1 = rect
        width = int(x1 - x0)
        golden = card.get('golden')
        self.canvas.create_rectangle(*rect, fill='#4a3f1c' if golden else '#2c3647', outline=GOLD if golden else border,
                                     width=3 if border != '#55657d' else 2)
        image = self.art.get(card['id'], (round((width - 6) * self.fit.scale), round(62 * self.fit.scale)))
        if image:
            self.canvas.create_image((x0 + x1) / 2, y0 + 34, image=image)
        self.text((x0 + x1) / 2, y0 + 82, card['name'][:34], 8, width=width - 4, bold=True)
        if card.get('type', 'minion') == 'minion' and 'hp' in card:
            tags = ' '.join(dict.fromkeys(KEYWORDS[k] for k in card.get('keywords', []) if k in KEYWORDS))
            self.text((x0 + x1) / 2, y1 - 27, tags[:18], 7, DIM)
            self.text(x0 + 5, y1 - 10, card['atk'], 12, GOLD, 'w', bold=True)
            self.text(x1 - 5, y1 - 10, card['hp'], 12, RED, 'e', bold=True)
        else:
            self.text((x0 + x1) / 2, y1 - 11, 'zaklęcie', 8, DIM)
        if card.get('tier'):
            self.text(x0 + 5, y0 + 8, '★' + str(card['tier']), 9, GOLD, 'w', bold=True)
        if price is not None:
            self.text(x1 - 5, y0 + 8, f'{price}$', 10, GREEN, 'e', bold=True)

    def draw(self):
        c, view, scene = self.canvas, self.view, self.scene
        c.delete('all')
        c.create_rectangle(0, 0, 180, SIZE[1], fill=PANEL, width=0)
        c.create_rectangle(1166, 0, *SIZE, fill=PANEL, width=0)
        if view:
            self.draw_table(view, scene)
        self.draw_panel()
        if self.chosen is not None and not self.stopped:
            start, end = gesture(scene, self.chosen)
            if end:
                c.create_line(*start, *end, fill=GREEN, width=3, arrow='last', dash=(6, 4))
            c.create_oval(start[0] - 9, start[1] - 9, start[0] + 9, start[1] + 9, outline=GREEN, width=3)
        if self.stopped or self.status.startswith('PAUZA'):
            c.create_rectangle(348, 300, 998, 380, fill='#5a1e1e' if self.stopped else '#54481a', outline=TEXT, width=2)
            self.text(673, 332 if self.stopped else 340, self.status[:60], 17, bold=True)
            if self.stopped:
                self.text(673, 362, 'ESC zamyka okno', 11)
        c.scale('all', 0, 0, self.fit.scale, self.fit.scale)
        c.move('all', self.fit.left, self.fit.top)

    def draw_table(self, view, scene):
        c, me, mask = self.canvas, view['me'], self.mask
        labels = {3: f"Ulepsz ({me['upgrade_price']})", 1: f"Odśwież ({me['refresh_price']})", 2: 'Zamroź',
                  7: 'Anuluj', 0: 'Zakończ turę', 6: 'Mroczny dar', 196: 'Dalsza ręka'}
        for i in (4, 5):
            if i - 4 < len(me['hero_powers']):
                labels[i] = me['hero_powers'][i - 4].get('name') or 'Moc'
        for action, rect in BUTTONS.items():
            if action in (4, 5, 6, 196) and not mask[action] and action not in labels or action in (6, 196) \
                    and not mask[action]:
                continue
            c.create_rectangle(*rect, fill='#31588a' if mask[action] else '#2a313d', outline='#6d86a8')
            self.text((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, labels[action], 10,
                      TEXT if mask[action] else DIM, width=rect[2] - rect[0] - 8, bold=True)
        self.text(LEFT + 4, 72, 'TAWERNA' + (' (zamrożona)' if me['frozen'] else ''), 8, DIM, 'w')
        self.text(LEFT + 4, 252, 'PLANSZA', 8, DIM, 'w')
        self.text(LEFT + 4, HAND_Y - 12, f"RĘKA {len(me['hand'])}", 8, DIM, 'w')
        marked = set(scene.targets)
        for zone, cards, rects in (('shop', me['shop'], scene.shop_cards), ('board', me['board'], scene.board_cards),
                                   ('hand', visible_hand(view), scene.hand_cards)):
            for i, (item, rect) in enumerate(zip(cards, rects)):
                border = GREEN if (zone, i) in marked else '#7fd4ff' if item.get('frozen') else '#55657d'
                self.card(rect, item, price=item.get('price') if zone == 'shop' else None, border=border)
        hero = (me['hero'] or {}).get('name', 'Wybór bohatera')
        self.text(LEFT + 6, HERO_Y + 16, hero[:28], 12, anchor='w', bold=True)
        self.text(LEFT + 6, HERO_Y + 42, f"♥ {me['health']}   Pancerz {me['armor']}", 11, RED, 'w')
        self.text(LEFT + 6, HERO_Y + 66, f"Złoto {me['gold']}   Poziom {me['tier']}   Tura {view['turn']}", 11, GOLD, 'w')
        if scene.options and not scene.targets:
            c.create_rectangle(LEFT, 220, RIGHT, 560, fill='#10151d', outline=GREEN, width=2)
            pending = me['pending'] or {}
            options = pending.get('options') or []
            for i, rect in enumerate(scene.option_cards):
                title, text = option_label(view, scene, i)
                option = options[i] if i < len(options) and isinstance(options[i], dict) else {}
                if option.get('type') in ('minion', 'spell') and 'id' in option:
                    self.card(rect, option, price=option.get('chronum_cost'))
                else:
                    c.create_rectangle(*rect, fill='#2c3647', outline=TEXT)
                    self.text((rect[0] + rect[2]) / 2, rect[1] + 30, title[:40], 9, width=rect[2] - rect[0] - 6, bold=True)
                    self.text((rect[0] + rect[2]) / 2, rect[1] + 98, text[:110], 7, DIM, width=rect[2] - rect[0] - 6)
        self.text(12, 16, 'GRACZE', 9, DIM, 'w')
        for i, o in enumerate(view['opponents']):
            y, color = 42 + 62 * i, TEXT if o['alive'] else '#566072'
            name = (o.get('hero') or {}).get('name', '?')
            self.text(12, y, name[:24], 9, color, 'w', bold=True)
            self.text(12, y + 19, f"♥ {o['health']} + {o['armor']}   ★{o.get('tier', '?')}" if o['alive'] else 'odpadł', 9,
                      color, 'w')
        for i, fight in enumerate([f for f in view['combats'] if 0 in (f['a'], f['b'])][-1:]):
            mine = 0 if fight['a'] == 0 else 1
            result = 'remis' if fight['winner'] not in (0, 1) else 'wygrana' if fight['winner'] == mine else 'przegrana'
            self.text(12, 500, f"Ostatnia walka: {result}", 9, GREEN if result == 'wygrana' else TEXT, 'w')
            self.text(12, 519, f"Obrażenia: {fight['damage']}", 9, DIM, 'w')

    def draw_panel(self):
        x = 1178
        self.text(x, 18, 'DECYZJA AI', 11, GREEN, 'w', bold=True)
        for i, (label, p) in enumerate(self.choices):
            y = 48 + 40 * i
            self.canvas.create_rectangle(x, y + 10, x + 284 * p, y + 17, fill=GREEN if i == 0 else '#4f6a8f', width=0)
            self.text(x, y, label[:36], 10, TEXT if i == 0 else DIM, 'w', bold=i == 0)
            self.text(x + 284, y, f'{100 * p:.0f}%', 10, TEXT if i == 0 else DIM, 'e')
        self.text(x, 306, 'OSTATNIE RUCHY', 11, DIM, 'w', bold=True)
        for i, line in enumerate(self.history):
            self.text(x, 330 + 21 * i, line[:40], 9, anchor='w')
        self.text(x, 606, 'WYNIKI', 11, DIM, 'w', bold=True)
        places = [r['placement'] for r in self.results]
        self.text(x, 630, 'Miejsca: ' + (', '.join(map(str, places[-14:])) or 'pierwsza partia trwa'), 10, anchor='w')
        if places:
            self.text(x, 652, f'Średnia: {sum(places) / len(places):.2f} z {len(places)} partii', 10, anchor='w')
        self.text(x, 690, f"Ruchy: {self.counts['moves']}   Powtórzone gesty: {self.counts['retries']}", 9, DIM, 'w')
        self.text(x, 716, self.status[:42], 10, GOLD, 'w', bold=True)
        self.text(x, 760, 'ESC  zatrzymanie awaryjne', 11, RED, 'w', bold=True)
        self.text(x, 784, 'SPACJA  pauza / wznowienie', 10, DIM, 'w')
        self.text(x, 806, 'Lokalny symulator, nie Hearthstone', 9, DIM, 'w')

    # ---- play

    def play_match(self, seed):
        self.match = match = VerifiedMatch(seed, stop_file=self.args.stop_file, log=self.log)
        self.player.guard = NoRepeat()
        self.log('match_start', dict(seed=seed, model=str(self.args.model), physical_mouse=self.mouse is not None))
        turn = None
        while True:
            self.choices, self.chosen = [], None
            while not match.game.is_over() and not match.game.needs_action(0):
                self.check()
                match._bot_round()
                self.root.update()
            self.view, self.scene, self.mask = observe(match.game)
            if match.game.is_over():
                break
            if match.game.turn != turn:
                turn = match.game.turn
                self.history.append(f'── Tura {turn} ──')
            action, best = self.player.choose(match.game, self.mask)
            self.choices = [(describe(a, self.view, self.scene), p) for a, p in best]
            self.chosen = action
            self.draw()
            self.pump(self.args.think / self.args.speed)
            self.perform(action)
            self.check()
            match.act(action)
            self.counts['moves'] += 1
            self.history.append(self.choices[0][0])
        result = dict(seed=seed, placement=int(match.game.placements()[0]), turn=match.game.turn, verified=match.verified)
        self.results.append(result)
        self.log('match_end', result)
        self.status = f"Koniec partii: {result['placement']}. miejsce"
        self.draw()
        self.pump(self.args.between)

    def run(self):
        code = 0
        try:
            if self.mouse:
                self.root.focus_force()
            for left in range(self.args.countdown, 0, -1):
                self.status = f'PAUZA: bot rusza za {left} s, ESC zatrzymuje'
                self.draw()
                self.pump(1)
            seed = self.args.seed if self.args.seed is not None else int(time.time())
            while not self.args.games or len(self.results) < self.args.games:
                self.play_match(seed)
                seed += 1
            self.status = 'Gotowe'
        except Stopped as stop:
            self.status = f'ZATRZYMANO ({stop})'
            code = 3
        except Exception as error:
            self.status = f'BŁĄD: {error}'
            self.log('error', dict(type=type(error).__name__, message=str(error)))
            code = 1
            if not self.args.exit_when_done:
                import traceback
                traceback.print_exc()
        if self.mouse:
            self.mouse.emergency_stop()
        self.stopped = True
        self.log('session_end', dict(status=self.status, results=self.results, **self.counts))
        print(self.status, dict(results=self.results, **self.counts), flush=True)
        if not self.closed:
            self.draw()
            self.root.update()
            while not self.args.exit_when_done and not self.closed:
                self.root.update()
                if not self.user.GetAsyncKeyState(0x1B) & 0x8000:
                    self.finished = True  # The press that stopped the bot is over; the next one closes.
                time.sleep(.03)
        self.root.destroy()
        return code


def default_model():
    models = ROOT / 'runs/season15'
    return models / 'best_agent.pt'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, default=default_model())
    parser.add_argument('--games', type=int, default=0, help='0: play until stopped')
    parser.add_argument('--seed', type=int)
    parser.add_argument('--speed', type=float, default=1.)
    parser.add_argument('--think', type=float, default=.35, help='Seconds the decision is shown before the move')
    parser.add_argument('--between', type=float, default=4., help='Seconds between matches')
    parser.add_argument('--countdown', type=int, default=3)
    parser.add_argument('--windowed', action='store_true', help='Ordinary window instead of full screen')
    parser.add_argument('--no-mouse', action='store_true', help='Hidden test run: the window handlers without the physical cursor')
    parser.add_argument('--exit-when-done', action='store_true')
    parser.add_argument('--stop-file', type=Path, default=ROOT / 'runs/STOP_BOT')
    args = parser.parse_args()
    if args.speed <= 0:
        parser.error('--speed must be positive')
    if args.stop_file.exists():
        parser.error(f'Plik STOP jest aktywny, usun go: {args.stop_file}')
    if not args.model.is_file():
        parser.error(f'Brak modelu: {args.model}')
    C.check()
    torch.set_num_threads(2)
    return App(args).run()


if __name__ == '__main__':
    raise SystemExit(main())
