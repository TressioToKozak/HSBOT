from pathlib import Path

import cv2
import pytest

from hs_observer.capture import read_image
from hs_observer.recognition import NumberReader
from hs_observer.stream_buy_review import audit, shop_row


FIXTURES = Path(__file__).parent/'fixtures'/'buy_stream'


def test_six_real_stream_frames(tmp_path):
    try:
        reader = NumberReader()
    except FileNotFoundError as error:
        pytest.skip(f'Tesseract unavailable: {error}')
    result = audit(FIXTURES, tmp_path/'report', reader)
    assert result['totals'] == dict(slots_correct=31, prices_correct=6, gold_correct=6,
                                   false_detections=0, missing_slots=0, unknown_prices=25,
                                   unknown_types=4, availability_confirmed=0,
                                   affordability_sufficient=6, buy_plans=0)
    assert result['buy_by_reference_type'] == {
        'MINION': dict(slots=25, current_prices=0, affordable=0, plans=0),
        'SPELL': dict(slots=6, current_prices=6, affordable=6, plans=0),
        'UNKNOWN': dict(slots=0, current_prices=0, affordable=0, plans=0)}


def test_full_screen_frames_include_modified_minion_and_occlusions(tmp_path):
    try:
        reader = NumberReader()
    except FileNotFoundError as error:
        pytest.skip(f'Tesseract unavailable: {error}')
    result = audit(FIXTURES.with_name('buy_full'), tmp_path/'report', reader)
    assert len(result['frames']) == 10
    assert result['totals'] == dict(slots_correct=49, prices_correct=7, gold_correct=10,
                                   false_detections=0, missing_slots=2, unknown_prices=42,
                                   unknown_types=8, availability_confirmed=0,
                                   affordability_sufficient=6, buy_plans=0)
    assert result['validation']['types_wrong'] == result['validation']['timer_wrong'] == 0
    assert result['validation']['occluded_detected'] == 4
    assert result['validation']['occluded_missing'] == 2
    modified = result['frames']['5.png']['observation']['shop'][2]
    assert modified['current_price'] == 0 and modified['type'] == 'UNKNOWN'
    assert modified['reference_buy']['object_type'] == 'MINION'
    poor = result['frames']['7.png']['observation']['shop'][-1]
    assert poor['affordability'] == 'insufficient'
    assert 'insufficient_gold' in poor['reference_buy']['blockers']


def test_badge_geometry_survives_resize_and_aspect_change():
    frame = read_image(FIXTURES/'5.png')
    smaller = cv2.resize(frame, None, fx=.8, fy=.8)
    padded = cv2.copyMakeBorder(smaller, 9, 10, 20, 25, cv2.BORDER_CONSTANT)
    assert len(shop_row(padded)) == 6
