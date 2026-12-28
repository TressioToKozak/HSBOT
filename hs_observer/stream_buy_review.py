"""Offline review of cropped Battlegrounds screenshots, without window coordinates."""
import cv2
import numpy as np

from .dynamic_slots import components
from .shop_buy_observer import intersects
from .ui_freshness import timer_seconds


def shop_row(frame):
    height, width = frame.shape[:2]
    hsv = cv2.cvtColor(frame[:round(height*.42)], cv2.COLOR_BGR2HSV)
    purple = cv2.inRange(hsv, (125, 75, 65), (175, 255, 255))
    purple = cv2.morphologyEx(purple, cv2.MORPH_CLOSE, np.ones((3,3), np.uint8))
    right_limit = .80 if width/height > 1.55 else .90
    badges = [(x+w/2, y, w) for x,y,w,h,area in components(purple)
              if .17*width < x < right_limit*width and .13*height < y
              and .013*width < w < .045*width and .8 < h/w < 1.85
              and area > .42*w*h]
    rows = []
    for _, top, badge_width in badges:
        row = sorted(p for p in badges if abs(p[1]-top) <= .28*badge_width)
        gaps = np.diff([p[0] for p in row])
        if 3 <= len(row) <= 8 and min(gaps) > 2.5*badge_width:
            pitch = min(gaps)
            steps = np.round(gaps/pitch)
            spread = float(np.max(abs(gaps-pitch*steps))/pitch)
            if pitch < 5.5*badge_width and sum(steps) < 8 and spread < .12 and row not in rows:
                rows.append(row)
    return rows[0] if len(rows) == 1 else []


def review(frame, reader):
    anchors = shop_row(frame)
    result = dict(shop=[], gold=None, gold_region=None, scope='offline_cropped_screenshot',
                  buy_plans=[], phase='unknown')
    if not anchors:
        return result
    gaps = np.diff([p[0] for p in anchors])
    pitch = float(np.median(gaps[gaps < min(gaps)*1.2]))
    scale = pitch/140
    top = float(np.median([p[1] for p in anchors]))
    middle = (anchors[0][0]+anchors[-1][0])/2
    height, width = frame.shape[:2]

    def region(x, y, w, h):
        x0, y0 = max(0, round(x)), max(0, round(y))
        x1, y1 = min(width, round(x+w)), min(height, round(y+h))
        return [x0,y0,x1-x0,y1-y0]

    def crop(box):
        x,y,w,h = box
        return frame[y:y+h,x:x+w] if min(w,h)>0 else frame[:0,:0]

    gold_box = region(middle+270*scale, top+681*scale, 61*scale, 23*scale)
    gold = reader.read_white(crop(gold_box), maximum=100, fraction=True) if crop(gold_box).size else {}
    timer_box = region(middle+526*scale, top+165*scale, 132*scale, 47*scale)
    timer_crop = crop(timer_box)
    seconds = timer_seconds(timer_crop) if timer_crop.size else None
    if seconds is None and frame.shape[1]/frame.shape[0] > 1.55:
        digits = crop(region(middle+536*scale, top+171*scale, 49*scale, 30*scale))
        if digits.size:
            seconds = reader.read_white(digits, maximum=180).get('value')
    hand_box = region(middle-405*scale, top+620*scale, 810*scale, 175*scale)
    # A larger tier badge with several separate gold stars is a conservative
    # preview hypothesis. Ordinary art-colored components alone do not veto a slot.
    hsv = cv2.cvtColor(frame[:round(height*.45)], cv2.COLOR_BGR2HSV)
    purple = cv2.inRange(hsv, (125,75,65), (175,255,255))
    previews = []
    for x,y,w,h,area in components(purple):
        if not (47*scale <= w <= 65*scale and 55*scale <= h <= 76*scale
                and abs(x+w/2-middle) < 390*scale and abs(y-top) < 135*scale):
            continue
        stars = cv2.inRange(hsv[y:y+h,x:x+w], (18,120,145), (38,255,255))
        if sum(7*scale <= a[2] <= 23*scale and 7*scale <= a[3] <= 23*scale
               and a[4] >= 26*scale**2 for a in components(stars)) >= 2:
            previews.append(region(x-15*scale,y-15*scale,300*scale,415*scale))
    result.update(gold=gold.get('value'), gold_region=gold_box, seconds=seconds,
                  hand_region=hand_box, possible_previews=previews, phase='shopping_candidate')
    for x,y,_ in anchors:
        slot = round((x-anchors[0][0])/pitch)
        box = region(x-65*scale, y, 130*scale, 178*scale)
        price_box = region(x-75*scale, y+24*scale, 47*scale, 47*scale)
        patch = crop(price_box)
        price = None
        covered = any(intersects(box, preview) for preview in previews)
        if patch.size and not covered:
            gold_mask = cv2.inRange(cv2.cvtColor(patch,cv2.COLOR_BGR2HSV), (15,105,130), (42,255,255))
            circles = [c for c in components(gold_mask)
                       if 16*scale <= c[2] <= 40*scale and 18*scale <= c[3] <= 40*scale
                       and c[4] > .29*c[2]*c[3]]
            if len(circles) == 1:
                price = reader.read_white(patch, maximum=20).get('value')
                if price is None:
                    u,v,w,h,_ = circles[0]
                    price = reader.read_control(patch[v:v+h,u:u+w], maximum=20).get('value')
                if price is None:
                    price = reader.read_control(patch, maximum=20).get('value')
                if price is None:
                    center_coin = crop(region(x-62*scale,y+30*scale,20*scale,25*scale))
                    if center_coin.size:
                        price = reader.read_white(center_coin, maximum=20).get('value')
        card_type = 'UNKNOWN'
        if not covered:
            health = crop(region(x+20*scale,y+123*scale,37*scale,42*scale))
            if health.size:
                hsv_health = cv2.cvtColor(health, cv2.COLOR_BGR2HSV)
                red = (cv2.inRange(hsv_health,(0,80,65),(12,255,255))
                       | cv2.inRange(hsv_health,(167,80,65),(179,255,255)))
                health_badge = float((red > 0).mean()) >= .15
                if price is not None and price > 0 and not health_badge:
                    card_type = 'SPELL'
                elif price is None and health_badge:
                    card_type = 'MINION'
        observed_gold = result['gold']
        result['shop'].append(dict(slot=slot, bbox=box, price_region=price_box,
                                   type=card_type, possible_occlusion=covered,
                                   type_status='uncertain' if card_type != 'UNKNOWN' else 'unknown',
                                   current_price=price, availability='unknown', plan_status='blocked',
                                   affordability=('sufficient' if observed_gold[0] >= price else 'insufficient')
                                   if observed_gold and price is not None else 'unknown'))
    return result


def annotate(frame, result):
    image = frame.copy()
    for item in result['shop']:
        x,y,w,h = item['bbox']
        cv2.rectangle(image,(x,y),(x+w,y+h),(0,255,255),2)
        price = '?' if item['current_price'] is None else item['current_price']
        cv2.putText(image,f"{item['slot']}: {item['type']} price {price}",(x,y+h+16),
                    cv2.FONT_HERSHEY_SIMPLEX,.43,(0,255,255),1,cv2.LINE_AA)
    if result['gold_region']:
        x,y,w,h = result['gold_region']
        cv2.rectangle(image,(x,y),(x+w,y+h),(0,255,255),2)
        cv2.putText(image,f"Gold {result['gold']}",(x,y-6),cv2.FONT_HERSHEY_SIMPLEX,.55,(0,255,255),2)
    for box in result.get('possible_previews', []):
        x,y,w,h = box
        cv2.rectangle(image,(x,y),(x+w,y+h),(20,20,255),2)
    if result.get('hand_region'):
        x,y,w,h = result['hand_region']
        cv2.rectangle(image,(x,y),(x+w,y+h),(255,180,20),1)
    cv2.putText(image,'DRY_RUN | no verified Buy route',(12,image.shape[0]-12),
                cv2.FONT_HERSHEY_SIMPLEX,.65,(0,255,255),2)
    return image


def audit(input_dir, output_dir, reader):
    import json

    from .capture import read_image

    labels = json.loads((input_dir/'labels.json').read_text(encoding='utf-8'))['frames']
    output_dir.mkdir(parents=True, exist_ok=False)
    totals = dict(slots_correct=0, prices_correct=0, gold_correct=0, false_detections=0,
                  missing_slots=0, unknown_prices=0, unknown_types=0, availability_confirmed=0,
                  affordability_sufficient=0, buy_plans=0)
    frames = {}
    by_type = {kind: dict(slots=0, current_prices=0, affordable=0, plans=0)
               for kind in ('MINION', 'SPELL', 'UNKNOWN')}
    validation = dict(types_correct=0, types_wrong=0, timer_correct=0,
                      timer_unknown=0, timer_wrong=0, known_price_misses=0,
                      occluded_detected=0, occluded_missing=0)
    for name, label in labels.items():
        frame = read_image(input_dir/name)
        result = review(frame, reader)
        remaining = set(range(len(label['shop_x'])))
        for item in result['shop']:
            x,y,w,h = item['bbox']
            matched = min(remaining, key=lambda index: abs(label['shop_x'][index]-x-w/2),
                          default=None)
            if matched is None or abs(label['shop_x'][matched]-x-w/2) > w/4:
                totals['false_detections'] += 1
                continue
            remaining.remove(matched)
            totals['slots_correct'] += 1
            price = item['current_price']
            if 'types' in label:
                kind = label['types'][matched]
                expected_price = label['prices'][matched]
            else:
                kind = 'SPELL' if matched == len(label['shop_x'])-1 else 'MINION'
                expected_price = label['spell_cost'] if kind == 'SPELL' else None
            counts = by_type[kind]
            counts['slots'] += 1
            counts['current_prices'] += price is not None and price == expected_price
            counts['affordable'] += price is not None and price == expected_price and item['affordability'] == 'sufficient'
            if kind != 'UNKNOWN' and item['type'] != 'UNKNOWN':
                validation['types_correct' if kind == item['type'] else 'types_wrong'] += 1
            if matched in label['occluded_slots'] and item['possible_occlusion']:
                validation['occluded_detected'] += 1
            # Labels help explain omissions in the screenshot audit. They do not
            # enter the live observer, nor do they prove a client drag route.
            item['reference_buy'] = dict(
                object_type=kind, modifier_status='unknown',
                blockers=['client_window_and_freshness_unbound', 'client_drag_geometry_and_visibility_unconfirmed',
                          'live_hand_capacity_unconfirmed', 'live_shopping_phase_unconfirmed']
                         + (['minion_current_price_and_modifier_scope_unconfirmed']
                            if kind == 'MINION' and price is None else [])
                         + (['shop_slot_occluded'] if matched in label['occluded_slots'] else [])
                         + (['insufficient_gold'] if item['affordability'] == 'insufficient' else []))
            if price is None:
                totals['unknown_prices'] += 1
                validation['known_price_misses'] += expected_price is not None
            elif price == expected_price:
                totals['prices_correct'] += 1
            else:
                totals['false_detections'] += 1
            totals['unknown_types'] += item['type'] == 'UNKNOWN'
            totals['affordability_sufficient'] += item['affordability'] == 'sufficient'
        totals['missing_slots'] += len(remaining)
        validation['occluded_missing'] += len(remaining.intersection(label['occluded_slots']))
        if 'seconds' in label:
            seconds = result.get('seconds')
            validation['timer_unknown' if seconds is None else
                       'timer_correct' if seconds == label['seconds'] else 'timer_wrong'] += 1
        totals['gold_correct'] += result['gold'] == label['gold']
        totals['false_detections'] += result['gold'] is not None and result['gold'] != label['gold']
        cv2.imencode('.png', annotate(frame, result))[1].tofile(str(output_dir/name))
        frames[name] = dict(reference=label, observation=result)
    summary = dict(frames=frames, totals=totals, buy_by_reference_type=by_type, validation=validation,
                   blocked_observed_slots=sum(len(row['observation']['shop']) for row in frames.values()))
    (output_dir/'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    return summary


if __name__ == '__main__':
    from argparse import ArgumentParser
    from pathlib import Path
    from .recognition import NumberReader

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(audit(args.input, args.output, NumberReader())['totals'])
