"""Geometry of the game window: action -> mouse gesture, and independently gesture -> action."""
from dataclasses import dataclass, field

SIZE = (1476, 830)  # Design units, 16:9; `Fit` maps them to the real window.
LEFT, RIGHT = 186, 1160  # Play area between the two side panels.
SHOP_Y, BOARD_Y, HERO_Y, HAND_Y = 84, 262, 440, 580
CARD_H, HAND_H = 136, 130
SHOP_ZONE, BOARD_ZONE, HAND_ZONE = (70, 236), (246, 412), (560, 730)
BUTTONS = {3: (196, 14, 376, 58), 1: (390, 14, 570, 58), 2: (584, 14, 764, 58),
           7: (778, 14, 958, 58), 0: (972, 14, 1152, 58),
           4: (420, HERO_Y + 10, 570, HERO_Y + 90), 5: (580, HERO_Y + 10, 730, HERO_Y + 90),
           6: (740, HERO_Y + 10, 850, HERO_Y + 90), 196: (860, HERO_Y + 10, 956, HERO_Y + 90)}


class Fit:
    """Uniform scale and centring of the design area in a window of any size."""

    def __init__(self, width, height):
        self.scale = min(width / SIZE[0], height / SIZE[1])
        self.left, self.top = ((a - b * self.scale) / 2 for a, b in zip((width, height), SIZE))

    def to_window(self, point):
        return point[0] * self.scale + self.left, point[1] * self.scale + self.top

    def to_design(self, point):
        return (point[0] - self.left) / self.scale, (point[1] - self.top) / self.scale


def row(count, width, gap, top, height):
    """Centred row of equal rectangles."""
    left = (LEFT + RIGHT - count * width - (count - 1) * gap) / 2
    return [(left + i * (width + gap), top, left + i * (width + gap) + width, top + height) for i in range(count)]


def center(rect):
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def hit(rects, point):
    items = rects.items() if isinstance(rects, dict) else enumerate(rects)
    return next((i for i, r in items if r[0] <= point[0] <= r[2] and r[1] <= point[1] <= r[3]), None)


def inside(zone, point):
    return LEFT - 4 <= point[0] <= RIGHT + 4 and zone[0] <= point[1] <= zone[1]


@dataclass
class Scene:
    shop: int
    board: int
    hand_minions: list  # One flag per visible hand card.
    options: int = 0
    targets: list = field(default_factory=list)  # (zone, index) per option when a target is chosen.

    def __post_init__(self):
        self.shop_cards = row(self.shop, 88, 8, SHOP_Y, CARD_H)
        self.board_cards = row(self.board, 88, 22, BOARD_Y, CARD_H)
        self.hand_cards = row(len(self.hand_minions), 70, 6, HAND_Y, HAND_H)
        zones = dict(shop=self.shop_cards, board=self.board_cards, hand=self.hand_cards)
        per_row = min(self.options, 8)
        overlay = [r for start in range(0, self.options, 8)
                   for r in row(min(8, self.options - start), 88 if per_row > 5 else 130, 8,
                                BOARD_Y - 30 + 160 * (start // 8), 150)]
        self.option_cards = [zones[z][i] for z, i in self.targets] if self.targets else overlay

    def gap(self, position):
        """A drop point between board cards."""
        cards = self.board_cards
        if not cards:
            return (LEFT + RIGHT) / 2, BOARD_Y + CARD_H / 2
        x = cards[position][0] - 11 if position < len(cards) else cards[-1][2] + 11
        return x, BOARD_Y + CARD_H / 2


def gesture(scene, action):
    """(start, end); end is None for a click."""
    if action in BUTTONS:
        return center(BUTTONS[action]), None
    if action < 16:
        return center(scene.shop_cards[action - 8]), ((LEFT + RIGHT) / 2, HAND_Y + HAND_H / 2)
    if action < 23:
        return center(scene.board_cards[action - 16]), ((LEFT + RIGHT) / 2, SHOP_Y + CARD_H / 2)
    if action < 30:
        return center(scene.board_cards[action - 23]), None
    if action < 46:
        return center(scene.option_cards[action - 30]), None
    if action < 126:
        hand, position = divmod(action - 46, 8)
        return center(scene.hand_cards[hand]), scene.gap(position)
    if action < 196:
        hand, board = divmod(action - 126, 7)
        return center(scene.hand_cards[hand]), center(scene.board_cards[board])
    source, target = divmod(action - 196, 7)
    return center(scene.board_cards[source]), center(scene.board_cards[target])


def decode(scene, start, end):
    """The action a press at `start` and a release at `end` mean to the window, or None."""
    click = abs(start[0] - end[0]) + abs(start[1] - end[1]) <= 8
    if click:
        option = hit(scene.option_cards, start)
        if option is not None:
            return 30 + option
        button = hit(BUTTONS, start)
        if button is not None and (not scene.options or button == 7):
            return button
        board = hit(scene.board_cards, start)
        return 23 + board if board is not None and not scene.options else None
    if scene.options:
        return None
    shop, board, hand = (hit(r, start) for r in (scene.shop_cards, scene.board_cards, scene.hand_cards))
    onto = hit(scene.board_cards, end)
    if shop is not None:
        return 8 + shop if inside(HAND_ZONE, end) else None
    if board is not None:
        if inside(SHOP_ZONE, end):
            return 16 + board
        return 196 + 7 * board + onto if onto is not None and onto != board else None
    if hand is None or not inside(BOARD_ZONE, end):
        return None
    if not scene.hand_minions[hand]:
        return 46 + 8 * hand  # A spell is cast by dropping it anywhere on the board.
    if onto is not None:
        return 126 + 7 * hand + onto
    return 46 + 8 * hand + sum(end[0] > center(r)[0] for r in scene.board_cards)
