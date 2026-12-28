import json
from pathlib import Path
import subprocess
import sys

from hs_observer.capture import read_image
from hs_observer.diagnostic_execution import Calibration
from hs_observer.dynamic_slots import DynamicSlots
from hs_observer.knowledge import fact
from hs_observer.ui_intent_validator import route_visibility


def test_visible_spell_and_gold_survive_full_offline_observer(tmp_path):
    root = Path(__file__).resolve().parents[1]
    image = root/'tests/fixtures/buy_full/5.png'
    subprocess.run([sys.executable, 'first_hs_match.py', '--mode', 'diagnostic',
                    '--offline-ui-plans', '--image', str(image), '--output-root', str(tmp_path)],
                   cwd=root, check=True, capture_output=True)
    path, = tmp_path.glob('*/frame_00001_report.json')
    report = json.loads(path.read_text(encoding='utf-8'))
    state = report['current_observation']
    slot = state['zones']['shop']['cards'][4]
    assert slot['slot']['status'] == slot['kind']['status'] == slot['cost']['status'] == 'confirmed'
    assert slot['slot']['value'] == 4 and slot['kind']['value'] == 'spell' and slot['cost']['value'] == 2
    assert state['zones']['shop']['cards'][2]['kind']['value'] not in ('spell', 'tavern_spell')
    assert state['fields']['gold']['value'] == [6, 8] and state['fields']['gold']['status'] == 'confirmed'
    buy = next(row for row in report['ui_intent_validation']['intents'] if row['action'] == 12)
    assert buy['affordability'] == 'sufficient'
    assert buy['status'] == 'unknown' and buy['route_visibility'] == 'unknown'
    assert {'buy_hand_space_unconfirmed', 'buy_route_visibility_unconfirmed'} <= set(buy['reasons'])
    assert buy['coordinates']['source']['screen_logical'] is None
    assert buy['route_evidence']['destination_over_hand_candidate']
    assert buy['route_evidence']['destination_in_hand_zone']
    assert buy['hand_capacity_evidence']['status'] == 'unknown'
    assert buy['hand_capacity_evidence']['visible_count']['value'] == 1
    assert all(plan['target'] is None for plan in report['ui_buy_intent_plans'])
    assert not report['mouse_trace']['input_sent']


def test_partial_hand_occlusion_does_not_confirm_capacity():
    root = Path(__file__).resolve().parents[1]
    frame = read_image(root/'tests/fixtures/buy_full/5.png')
    profile = json.loads((root/'hs_observer/live_profile.json').read_text(encoding='utf-8'))
    detector = DynamicSlots()
    known_phase = dict(phase=fact('shopping','confirmed'), zones={'hand': {}, 'shop': {}, 'board': {}})
    for _ in range(2):
        state, _ = detector.update(frame, known_phase, profile, occlusions=[[850,930,80,120]])
    hand = state['zones']['hand']
    assert hand['count']['status'] == 'unknown'
    assert hand['geometry_candidate']['signals']['preview_occlusions']


def test_preview_on_route_blocks_but_unrelated_preview_does_not():
    calibration = Calibration((1080,1920,3), {'reference_size': [1920,1080]})
    route = dict(source={'client_pixels': [1162,397]}, destination={'client_pixels': [856,999]},
                 slot_rect=[1097,302,130,189])
    report = dict(current_observation={'client_ui': {'unobstructed': fact(True,'confirmed')}})
    report['card_previews'] = [{'bbox': [1200,610,100,150]}]
    assert route_visibility(report, calibration, route) == 'confirmed'
    report['card_previews'] = [{'bbox': [990,660,90,120]}]
    details = {}
    assert route_visibility(report, calibration, route, details=details) == 'blocked'
    assert details['inspected_previews'][0]['corridor']


def test_route_clearance_requires_current_pixels_and_positive_checks():
    calibration = Calibration((1080,1920,3), {'reference_size': [1920,1080]})
    route = dict(source={'client_pixels': [1162,397]}, destination={'client_pixels': [856,999]},
                 slot_rect=[1097,302,130,189])
    report = dict(current_observation={'client_evidence_frame': 'current', 'client_ui': {}})
    proof = dict(frame_sha256='old', source_pixels=[1162,397], destination_pixels=[856,999],
                 source_visible=True, destination_visible=True, blocking_ui_excluded=True)
    assert route_visibility(report, calibration, route, clearance=fact(proof, 'confirmed')) == 'unknown'
    proof['frame_sha256'] = 'current'
    assert route_visibility(report, calibration, route, clearance=fact(proof, 'confirmed')) == 'confirmed'
    proof['blocking_ui_excluded'] = None
    assert route_visibility(report, calibration, route, clearance=fact(proof, 'confirmed')) == 'unknown'
