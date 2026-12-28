import json

import cv2
import numpy as np
import pytest

from hs_observer.capture import read_image
from hs_observer.shop_buy_observer import availability_reading, observe_buy, price_reading, save_crops
from test_ui_intent_plan import SESSION


class Reader:
    def __init__(self, value):
        self.value = value

    def read_white(self, image, maximum):
        return {'value': self.value}


@pytest.mark.parametrize('cost', [3, 2])
def test_explicit_standard_and_modified_prices_require_calibration(cost):
    image = np.zeros((65, 54, 3), np.uint8)
    cv2.circle(image, (27, 27), 13, (0, 180, 230), -1)
    cv2.putText(image, str(cost), (21, 33), cv2.FONT_HERSHEY_SIMPLEX, .55, (255,255,255), 1)
    uncalibrated = price_reading(image, Reader(cost), True)
    assert uncalibrated['status'] == 'uncertain' and uncalibrated['value'] == cost
    calibrated = price_reading(image, Reader(cost), True, [(cost, image)])
    assert calibrated['status'] == 'confirmed' and calibrated['value'] == cost
    assert price_reading(image, Reader(None), True, [(cost, image)])['status'] == 'uncertain'
    assert price_reading(image, Reader(cost+1), True, [(cost, image)])['status'] == 'uncertain'
    assert price_reading(np.zeros_like(image), Reader(cost), True)['status'] == 'unknown'


def test_calibrated_unavailable_slot_and_unproven_outline():
    disabled = np.zeros((45, 40, 3), np.uint8)
    enabled = disabled.copy()
    enabled[:, :8] = enabled[:, -8:] = (255,255,0)
    refs = [(False, disabled), (True, enabled)]
    reading = availability_reading(disabled, True, refs)
    assert reading['status'] == 'confirmed' and reading['value'] is False
    assert availability_reading(enabled, True, refs)['value'] is True
    assert availability_reading(enabled, True)['status'] == 'uncertain'
    assert availability_reading(enabled, False, refs)['status'] == 'unknown'


def test_real_frame_preview_occludes_slot_and_saves_bound_crops(tmp_path):
    frame_id = 'frame_00005'
    frame = read_image(SESSION/(frame_id+'.png'))
    report = json.loads((SESSION/(frame_id+'_report.json')).read_text(encoding='utf-8'))
    profile = json.loads((SESSION/'session.json').read_text(encoding='utf-8'))['profile']
    state = report['current_observation']
    observed = observe_buy(frame, state, profile, frame_id, report['capture_metadata'],
                           Reader(3), recognized_previews=[p['bbox'] for p in report['card_previews']])
    occluded = [row for row in observed['rows'] if row['occluded']]
    assert occluded
    assert all(row['price']['status'] == row['availability']['status'] == 'unknown' for row in occluded)
    assert all(row['frame_sha256'] == state['client_evidence_frame'] for row in observed['rows'])
    save_crops(frame, observed, tmp_path)
    for row in observed['rows']:
        assert row['frame_id'] == frame_id and row['window_id'] == 459850
        assert (tmp_path/row['price_png']).is_file() and (tmp_path/row['availability_png']).is_file()
