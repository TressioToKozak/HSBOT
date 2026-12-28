import argparse
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,Mock
import numpy as np
from first_hs_match import diagnostic_run,ROOT,CHECKPOINT
from hs_observer.knowledge import fact
from hs_observer.diagnostic_execution import Calibration,slot_geometry,preview,prepare_diagnostic,scene_from_references
from hs_observer.diagnostic_execution import overlay_plan


PROFILE=json.loads((ROOT/'hs_observer/profile.json').read_text())


def state():
    return dict(fields={},phase=fact('shopping','confirmed'),rules={
        'needs_action':fact(True,'confirmed'),'pending':fact(False,'confirmed')},controls={},
        zones={area:dict(cards=[]) for area in ('shop','board','hand')})


def card(slot=0):
    return dict(visual_order=fact(0,'confirmed'),slot=fact(slot,'confirmed'),present=fact(True,'confirmed'),
                name=fact('fixture','confirmed'),bbox=[10,10,100,150])


class DiagnosticTests(unittest.TestCase):
    def test_real_five_minion_board_rejects_play_six_before_selection(self):
        import torch
        from hs_observer.capture import read_image
        from hs_observer.legal import visible_actions
        from partial_agent.proposals import rank_actions

        session = ROOT/'runs/real_pixels_live/20261106_104700_9843bd6d'
        saved = json.loads((session/'frame_00003_report.json').read_text(encoding='utf-8'))
        current = saved['current_observation']
        self.assertEqual(current['zones']['board']['count']['value'], 5)
        # Keep the real board evidence while withholding the hand identity.
        current['zones']['hand']['cards'] = []
        self.assertEqual(visible_actions(current)['values'][52], 0)
        frame = read_image(session/'frame_00003.png')
        target = preview(current, PROFILE, Calibration(frame.shape, PROFILE), [], 52)
        self.assertEqual(target['status'], 'blocked')
        self.assertIn('Indeks wstawienia', target['reason'])
        scores = torch.zeros(245)
        scores[52] = 100
        ranking = rank_actions(scores, current, {})
        self.assertEqual(ranking['ranking'][0]['legality'], 'illegal')
        self.assertNotEqual((ranking['selected'] or {}).get('action'), 52)

    def test_overlay_keeps_advisory_scope_and_checks_both_drag_endpoints(self):
        plan = dict(status='mapped', action=8, plan=dict(kind='drag',
            **{'from': dict(x=10, y=20), 'to': dict(x=80, y=90)}))
        diagnostic = dict(executor_gate_passed=False, anticipated_target={},
                          selected_advisory_target=plan, unverified_proposal_target={})
        self.assertEqual(overlay_plan(diagnostic, 100, 100),
                         dict(scope='advisory', action=8, kind='drag', points=[[10, 20], [80, 90]]))
        plan['plan']['to']['x'] = 99.9
        self.assertIsNone(overlay_plan(diagnostic, 100, 100))

    def test_resolution_position_and_dpi_scale(self):
        cal=Calibration((540,960,3),PROFILE,dict(screenshot=dict(width=640,height=360,originX=100,originY=50)))
        self.assertTrue(cal.valid)
        self.assertEqual(cal.scale,[.5,.5])
        self.assertEqual(cal.point([150,75])['screen_logical'],[200,100])

    def test_unknown_position_is_not_zero(self):
        cal=Calibration((1080,1920,3),PROFILE)
        self.assertIsNone(cal.point([100,100])['screen_logical'])

    def test_bad_aspect_and_wrong_metadata(self):
        self.assertFalse(Calibration((925,1050,3),PROFILE).valid)
        cal=Calibration((1080,1920,3),PROFILE,dict(screenshot=dict(width=100,height=100,originX=0,originY=0)))
        self.assertFalse(cal.valid)

    def test_hand_bbox_uses_canonical_width_not_crop_width(self):
        s=state();c=card();c['bbox']=[10,10,100,120];s['zones']['hand']['cards']=[c]
        cal=Calibration((540,960,3),PROFILE)
        row=slot_geometry(s,PROFILE,cal)[0]
        self.assertAlmostEqual(row['bbox_client'][0],260+10*340/1059)
        self.assertEqual(row['status'],'confirmed')

    def test_out_of_zone_bbox_and_duplicate_slots_block(self):
        s=state();s['zones']['shop']['cards']=[card(),card()]
        rows=slot_geometry(s,PROFILE,Calibration((1080,1920,3),PROFILE))
        self.assertTrue(all(row['status']=='blocked' for row in rows))
        s['zones']['shop']['cards']=[card()];s['zones']['shop']['cards'][0]['bbox']=[1050,0,100,150]
        self.assertEqual(slot_geometry(s,PROFILE,Calibration((1080,1920,3),PROFILE))[0]['status'],'blocked')

    def test_unknown_slot_cannot_be_replaced_by_visual_order(self):
        s=state();c=card();c['slot']=fact();s['zones']['shop']['cards']=[c]
        cal=Calibration((1080,1920,3),PROFILE)
        rows=slot_geometry(s,PROFILE,cal)
        self.assertEqual(preview(s,PROFILE,cal,rows,8)['status'],'blocked')

    def test_buy_source_and_target_regions(self):
        s=state();s['zones']['shop']['cards']=[card()]
        cal=Calibration((1080,1920,3),PROFILE)
        result=preview(s,PROFILE,cal,slot_geometry(s,PROFILE,cal),8)
        self.assertEqual(result['status'],'mapped')
        self.assertEqual(result['target']['area'],'hand')
        self.assertEqual(result['plan']['kind'],'drag')

    def test_unknown_legality_stops_even_ready_label(self):
        s=state();s['zones']['shop']['cards']=[card()]
        report=dict(reconstruction=s,recommendation=dict(status='ready',action=8,legality_source='confirmed_visible_constraints'))
        d=prepare_diagnostic(report,np.zeros((1080,1920,3),np.uint8),PROFILE,'f','h',0)
        self.assertEqual(d['status'],'blocked')
        self.assertFalse(d['input_sent'])

    def test_ready_wait_calls_real_gate_without_issue(self):
        report=dict(reconstruction=state(),recommendation=dict(status='ready',action=0,legality_source='confirmed_visible_constraints'))
        with patch('hs_observer.action_execution.ActionTransaction.issue',side_effect=AssertionError('No input allowed')):
            d=prepare_diagnostic(report,np.zeros((1080,1920,3),np.uint8),PROFILE,'f','h',0)
        self.assertEqual(d['status'],'would_execute');self.assertFalse(d['input_sent'])

    def test_current_menu_reference_not_gameplay_reference(self):
        from hs_observer.capture import read_image
        self.assertEqual(scene_from_references(read_image(ROOT/'vision_data/diagnostic_menu_20261101.png'),PROFILE),'lobby')
        self.assertEqual(scene_from_references(read_image(ROOT/'vision_data/diagnostic_menu_later_20261101.png'),PROFILE),'lobby')
        self.assertIsNone(scene_from_references(read_image(ROOT/'vision_data/hearthstone_screen.png'),PROFILE))

    def test_real_hero_selection_not_shop_or_menu(self):
        from hs_observer.capture import read_image
        self.assertEqual(scene_from_references(read_image(ROOT/'vision_data/diagnostic_hero_selection_20261101.png'),PROFILE),'hero_selection')

    def test_two_frame_integration_uses_model_tracker_and_gate_no_input(self):
        raw=dict(fields={},phase=dict(value=None,status='unknown'),controls={})
        for area in ('shop','board','hand'):raw[area]=dict(candidates=[])
        observer=Mock();observer.profile=copy.deepcopy(PROFILE);observer.profile['scene_references']=[]
        observer.analyze.side_effect=lambda _, **kwargs:copy.deepcopy(raw)
        with tempfile.TemporaryDirectory() as temp:
            args=argparse.Namespace(output_root=Path(temp),checkpoint=CHECKPOINT,profile=None,window_metadata=None,
                images=[ROOT/'vision_data/hearthstone_screen.png']*2,image=None,frames=2,interval=0,delay=0)
            with patch('first_hs_match.Observer',return_value=observer),patch('pytesseract.image_to_string',return_value=''),\
                 patch('first_hs_match.capture_window',side_effect=AssertionError('No live capture')),\
                 patch('hs_observer.action_execution.ActionTransaction.issue',side_effect=AssertionError('No input')):
                folder=diagnostic_run(args)
            report=json.loads((folder/'frame_00002_report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['tracker']['frames'],2)
            self.assertEqual(report['partial_policy']['history_length'],2)
            self.assertTrue(report['partial_policy']['analysis_performed'])
            self.assertFalse(report['execution_diagnostic']['input_sent'])
            summary=json.loads((folder/'summary.json').read_text(encoding='utf-8'))
            self.assertEqual(summary['frames'],2)
            self.assertEqual(summary['blocked_frames'],2)
            self.assertEqual(summary['sources'],{'saved_image':2})
            self.assertEqual(summary['timing_ms']['ai_inference']['samples'],2)
            self.assertEqual(summary['unknown_rules']['pending'],2)


if __name__=='__main__':unittest.main()
