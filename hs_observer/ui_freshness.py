"""Conservative, Freeze-specific comparison of two foreground captures."""
import math
import re
from hashlib import sha256

import cv2
import numpy as np
import pytesseract

from .client_actions import control_outline
from .diagnostic_execution import Calibration


TIMER = (1495, 477, 120, 48)
MAX_RECHECK_AGE = 2.0
MIN_TIMER_MARGIN = 2.0
CAPTURE_SOURCE = 'foreground_client_mss_physical_pixels'


def timer_seconds(image):
    query = cv2.resize(image, None, fx=3, fy=3)
    try:
        text = pytesseract.image_to_string(query, lang='pol', config='--psm 7', timeout=0.8)
    except (RuntimeError, OSError):
        return None
    match = re.fullmatch(r'\s*(\d{1,3})\s*sek\.?\s*', text.casefold())
    return int(match[1]) if match else None


def compare_freeze_frames(source, current, profile, original, fresh, elapsed,
                          *, read_timer=timer_seconds):
    """Compare context and control evidence. A match does not establish legality."""
    result = dict(intent='freeze', status='unknown', confirmed_regions=[], regions={},
                  reasons=[], elapsed_seconds=elapsed, source_sha256=None, current_sha256=None)
    reasons = result['reasons']
    if (not original or not fresh or original.get('source') != CAPTURE_SOURCE
            or original.get('window') != fresh.get('window')
            or original.get('screenshot') != fresh.get('screenshot')
            or fresh.get('source') != CAPTURE_SOURCE):
        reasons.append('recheck_window_or_geometry_changed')
        return result
    if source.shape != current.shape or not math.isfinite(elapsed) or elapsed < 0:
        reasons.append('recheck_invalid_capture_pair')
        return result
    calibration = Calibration(source.shape, profile, original)
    height, width = source.shape[:2]
    shot = original['screenshot']
    if (not calibration.valid or calibration.origin is None
            or (shot.get('width'), shot.get('height')) != (width, height)):
        reasons.append('recheck_invalid_calibration')
        return result

    def slices(rect):
        x, y, w, h = calibration.rect(rect)
        return np.s_[round(y):round(y+h), round(x):round(x+w)]

    try:
        regions = {name: slices(profile['regions'][name]) for name in
                   ('shop', 'hand', 'board', 'gold', 'freeze_price', 'tavern')}
        regions.update({f'control_{name}': slices(profile['controls'][name])
                        for name in ('freeze', 'refresh', 'upgrade')})
        regions['phase'] = slices((780, 100, 335, 28))
        timer = slices(TIMER)
    except (KeyError, TypeError, ValueError):
        reasons.append('recheck_required_geometry_missing')
        return result

    difference = cv2.absdiff(source, current).max(axis=2)
    # Allow slight colour variation in artwork. Keep badges, gold and controls exact.
    for name, region in regions.items():
        tolerance = 3 if name in ('shop', 'hand', 'board') else 0
        unchanged = bool(difference[region].size and difference[region].max() <= tolerance)
        result['regions'][name] = 'unchanged' if unchanged else 'changed_or_uncertain'
        if unchanged:
            result['confirmed_regions'].append(name)
        else:
            reasons.append(f'recheck_{name}_changed_or_uncertain')
    # Include off-slot areas so a newly appearing overlay or dragged object is a veto.
    # Small, low-contrast effects outside the strictly checked regions can pass.
    context = difference.copy()
    context[timer] = 0
    if context.max() > 12:
        reasons.append('recheck_context_changed_or_occluded')
    else:
        result['confirmed_regions'].append('context_outside_timer')
    outlined, _ = control_outline(current[regions['control_freeze']])
    if not outlined:
        reasons.append('recheck_freeze_outline_missing')

    # OCR is only needed when the cheap comparison has not already vetoed reuse.
    if reasons:
        return result
    before, after = read_timer(source[timer]), read_timer(current[timer])
    result['timer_seconds'] = dict(source=before, current=after)
    if type(before) is not int or type(after) is not int:
        reasons.append('recheck_timer_or_shopping_unconfirmed')
    elif not 0 <= before - after or abs((before - after) - elapsed) > 2:
        reasons.append('recheck_timer_progression_inconsistent')
    elif after <= MIN_TIMER_MARGIN:
        reasons.append('recheck_shopping_end_too_close')
    else:
        result['confirmed_regions'].append('shopping_countdown')
        result.update(status='unchanged', source_sha256=sha256(source.tobytes()).hexdigest(),
                      current_sha256=sha256(current.tobytes()).hexdigest())
    return result
