"""Frame-bound visual hypotheses for buying a shop minion."""
from hashlib import sha256
from functools import lru_cache
from pathlib import Path

import cv2

from .card_preview import preview_boxes
from .capture import read_image
from .diagnostic_execution import Calibration, slot_geometry
from .knowledge import fact, known


def intersects(a, b):
    x, y, w, h = a
    u, v, p, q = b
    return max(x, u) < min(x+w, u+p) and max(y, v) < min(y+h, v+q)


def reference_label(image, references):
    distances = {}
    for label, sample in references:
        if image.shape == sample.shape:
            error = float(cv2.absdiff(image, sample).mean())
            distances[label] = min(distances.get(label, float('inf')), error)
    ranked = sorted(distances.items(), key=lambda item: item[1])
    if ranked and ranked[0][1] <= 3 and (len(ranked) == 1 or ranked[1][1]-ranked[0][1] >= 2):
        return ranked[0][0]
    return None


@lru_cache(maxsize=32)
def reference_crop(path, rect):
    x, y, w, h = rect
    return read_image(Path(__file__).resolve().parents[1]/path)[y:y+h,x:x+w]


def price_reading(image, reader, eligible, references=()):
    """Read an explicit upper-left coin, never the attack or health labels."""
    if not image.size:
        return fact(reason='buy_price_roi_unavailable')
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv, (15, 105, 125), (45, 255, 255))
    parts = cv2.connectedComponentsWithStats(gold)[2][1:]
    coins = [s for s in parts if 18 <= s[2] <= 42 and 18 <= s[3] <= 42
             and .8 <= s[2]/s[3] <= 1.25 and .25 <= s[4]/(s[2]*s[3]) <= .87
             and s[0] > 0 and s[1] > 0 and s[0]+s[2] < image.shape[1]
             and s[1]+s[3] < image.shape[0]]
    if not coins:
        return fact(reason='buy_explicit_price_coin_not_found')
    if len(coins) != 1 or reader is None:
        return fact(status='uncertain', reason='buy_price_coin_ambiguous_or_ocr_unavailable')
    x, y, w, h, _ = map(int, coins[0])
    try:
        reading = reader.read_white(image[y:y+h, x:x+w], maximum=100)
    except (RuntimeError, OSError):
        return fact(status='uncertain', reason='buy_price_ocr_unavailable')
    number = reading.get('value')
    if type(number) is not int or not 0 <= number <= 100:
        return fact(status='uncertain', reason='buy_price_digits_unreadable',
                    evidence=reading.get('evidence', []))
    if eligible and reference_label(image, references) == number:
        return fact(number, 'confirmed', source='calibrated_shop_price_template',
                    evidence=[dict(coin_bbox=[x,y,w,h]), *reading.get('evidence', [])])
    return fact(number, 'uncertain', source='shop_upper_left_coin_ocr',
                reason='buy_minion_price_badge_semantics_unverified' if eligible else 'buy_price_slot_unconfirmed',
                evidence=[dict(coin_bbox=[x,y,w,h]), *reading.get('evidence', [])])


def availability_reading(image, visible, references=()):
    if not visible or not image.size:
        return fact(reason='buy_slot_not_visible_or_unbound')
    if {label for label, _ in references} == {True, False}:
        label = reference_label(image, references)
        if label is not None:
            return fact(label, 'confirmed', source='calibrated_shop_slot_availability')
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    cyan = cv2.inRange(hsv, (82, 95, 170), (108, 255, 255)) > 0
    left = float(cyan[:, :max(1, image.shape[1]//5)].mean())
    right = float(cyan[:, -max(1, image.shape[1]//5):].mean())
    if min(left, right) < .02:
        return fact(reason='buy_no_distinct_outline', evidence=[dict(left=left,right=right)])
    return fact(status='uncertain', source='shop_cyan_outline',
                reason='buy_outline_does_not_distinguish_purchase_from_highlight',
                evidence=[dict(left=left,right=right)])


def observe_buy(frame, state, profile, frame_id, metadata, reader=None, *, candidates=None,
                recognized_previews=()):
    token = sha256(frame.tobytes()).hexdigest()
    window_id = (metadata or {}).get('window', {}).get('id')
    calibration = Calibration(frame.shape, profile, metadata)
    normalized = frame if frame.shape[:2] == (1080,1920) else cv2.resize(frame, (1920,1080))
    candidates = preview_boxes(normalized) if candidates is None else candidates
    sx, sy = frame.shape[1]/1920, frame.shape[0]/1080
    def scaled(boxes):
        return [[x*sx, y*sy, w*sx, h*sy] for x,y,w,h in boxes]

    occlusions = scaled(recognized_previews)
    possible_occlusions = scaled(candidates)
    slots = slot_geometry(state, profile, calibration)
    refs = profile.get('buy_evidence_references', {})
    price_refs = [(ref['cost'], reference_crop(ref['image'], tuple(ref['rect']))) for ref in refs.get('price', [])]
    availability_refs = [(ref['available'], reference_crop(ref['image'], tuple(ref['rect'])))
                         for ref in refs.get('availability', [])]
    cards = state.get('zones', {}).get('shop', {}).get('cards', [])
    height, width = frame.shape[:2]
    bound = (type(window_id) is int and window_id > 0
             and (metadata or {}).get('source') == 'foreground_client_mss_physical_pixels'
             and state.get('client_evidence_frame') == token and calibration.valid
             and calibration.origin is not None
             and ((metadata or {}).get('screenshot', {}).get('width'),
                  (metadata or {}).get('screenshot', {}).get('height')) == (width,height))
    rows = []
    for geometry in slots:
        if geometry['area'] != 'shop' or 'bbox_client' not in geometry:
            continue
        slot = geometry['slot'].get('value')
        if type(slot) is not int or not 0 <= slot < 8:
            continue
        x, y, w, h = geometry['bbox_client']
        slot_box = [round(x), round(y), round(w), round(h)]
        # At 1920x1080 spell coins sit near the upper left, below the tier marker.
        sx, sy = calibration.scale
        x0, y0 = max(0,round(x-12*sx)), max(0,round(y+16*sy))
        price_box = [x0,y0,min(width-x0,round(54*sx)),min(height-y0,round(65*sy))]
        covered = any(intersects(rect, area) for rect in occlusions for area in (slot_box, price_box))
        possibly_covered = any(intersects(rect, area) for rect in possible_occlusions
                               for area in (slot_box, price_box))
        visible = bound and geometry['status'] == 'confirmed' and not covered
        matches = [card for card in cards if card.get('slot', {}).get('value') == slot]
        kind = matches[0].get('kind', {}) if len(matches) == 1 else {}
        minion = known(kind) and kind['value'] == 'minion' and not kind.get('retained_from_memory')

        def crop(rect):
            x, y, w, h = rect
            return frame[y:y+h, x:x+w]

        price = (price_reading(crop(price_box), reader, minion, price_refs if not possibly_covered else ())
                 if visible
                 else fact(reason='buy_price_region_occluded' if covered else 'buy_price_slot_not_visible_or_unbound'))
        availability = availability_reading(crop(slot_box), visible,
                                            availability_refs if minion and not possibly_covered else ())
        if covered:
            availability['reason'] = 'buy_availability_region_occluded'
        rows.append(dict(frame_id=frame_id, frame_sha256=token, window_id=window_id, slot=slot,
                         presence=geometry['present'], occluded=covered,
                         possible_occlusion=possibly_covered,
                         slot_bbox=slot_box, price_bbox=price_box, price=price, availability=availability))
    return dict(rows=rows, preview_candidates=len(candidates), recognized_previews=len(recognized_previews))


def apply_confirmed_buy_readings(state, observation):
    cards = state.get('zones', {}).get('shop', {}).get('cards', [])
    for row in observation['rows']:
        matches = [card for card in cards if card.get('slot', {}).get('value') == row['slot']]
        if len(matches) != 1:
            continue
        card = matches[0]
        if known(row['price']):
            card['cost'] = row['price']
        if known(row['availability']):
            card.setdefault('interaction', {})['buy_enabled'] = {
                **row['availability'], 'frame_sha256': row['frame_sha256'], 'window_id': row['window_id']}


def save_crops(frame, observation, path):
    for index, row in enumerate(observation['rows']):
        for name, bbox in [('price', row['price_bbox']), ('availability', row['slot_bbox'])]:
            x, y, w, h = bbox
            if min(w,h) > 0:
                filename = f"{row['frame_id']}_buy_{row['slot']}_{index}_{name}.png"
                cv2.imencode('.png', frame[y:y+h,x:x+w])[1].tofile(str(path/filename))
                row[name+'_png'] = filename
