import argparse
import copy
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch,Mock
import cv2
import numpy as np
from hs_observer.capture import read_image
from hs_observer.knowledge import reconstruct,fact,known
from hs_observer.dynamic_slots import DynamicSlots,shop_positions,board_positions,hand_positions
from hs_observer.diagnostic_execution import Calibration,slot_geometry
from evaluate_dynamic_slots import evaluate

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'hs_observer/live_profile.json').read_text())


def blank():
    raw=dict(fields={},phase=dict(value='shopping',status='observed'),**{a:dict(candidates=[]) for a in ('shop','board','hand')})
    return reconstruct(raw)


class DynamicSlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first=read_image(ROOT/'runs/live_samples_20261101_2039/0009.png')
        cls.next=read_image(ROOT/'runs/live_samples_20261101_2039/0010.png')
        cls.empty=read_image(ROOT/'vision_data/hearthstone_screen.png')

    def test_new_real_frames_confirm_geometry_without_identity(self):
        detector=DynamicSlots();first,report=detector.update(self.first,blank(),PROFILE)
        self.assertTrue(all(a['confirmed_slots']==0 for a in report['areas'].values()))
        result,report=detector.update(self.next,blank(),PROFILE)
        for area,n in [('shop',4),('board',6),('hand',1)]:
            self.assertEqual(report['areas'][area]['confirmed_slots'],n)
            self.assertEqual(result['zones'][area]['count']['value'],n)
            self.assertTrue(all(c['identity']['value'] is None for c in result['zones'][area]['cards']))
            self.assertTrue(all(c['slot']['status']=='confirmed' for c in result['zones'][area]['cards']))
        self.assertEqual(report['areas']['hand']['confirmed_empty'],9)

    def test_precomputed_geometry_rechecks_occlusion_and_changed_pixels(self):
        detector = DynamicSlots()
        first = detector.detect(self.first)
        detector.update(self.first, blank(), PROFILE, detections=first)
        state, _ = detector.update(self.first, blank(), PROFILE, detections=first)
        self.assertTrue(known(state['zones']['shop']['complete']))
        covered, _ = detector.update(self.first, blank(), PROFILE,
                                     occlusions=[PROFILE['regions']['shop']], detections=first)
        self.assertFalse(known(covered['zones']['shop']['complete']))
        self.assertTrue(first['shop']['complete'])
        detector.detect(self.first)
        before = detector.geometry_cache.stats()
        image = cv2.resize(self.first, (1920, 1080), interpolation=cv2.INTER_AREA)
        image[325, 900, 0] ^= 1
        detector.detect(image)
        after = detector.geometry_cache.stats()
        self.assertEqual(after['misses'] - before['misses'], 1)
        self.assertEqual(after['hits'] - before['hits'], 2)

    def test_no_hash_or_exact_review_used_and_input_not_mutated(self):
        detector=DynamicSlots();state=blank();before=copy.deepcopy(state)
        modified=self.first.copy();modified[0,0,0]^=1
        with patch('hs_observer.slot_calibration.digest',side_effect=AssertionError('No hash lookup')):
            detector.update(self.first,state,PROFILE)
            result,report=detector.update(modified,state,PROFILE)
        self.assertEqual(state,before)
        self.assertEqual(report['areas']['hand']['confirmed_slots'],1)

    def test_positive_background_can_confirm_empty_board_and_hand(self):
        detector=DynamicSlots();detector.update(self.empty,blank(),PROFILE)
        state,report=detector.update(self.empty.copy(),blank(),PROFILE)
        for area in ('board','hand'):
            self.assertEqual(state['zones'][area]['count']['value'],0)
            self.assertTrue(all(s['occupied']['value'] is False for s in state['zones'][area]['slot_states']))

    def test_black_occlusion_is_unknown_not_empty(self):
        detector=DynamicSlots();occluded=np.zeros_like(self.first)
        detector.update(occluded,blank(),PROFILE);state,report=detector.update(occluded,blank(),PROFILE)
        for area in ('shop','board','hand'):
            self.assertIsNone(state['zones'][area]['count']['value'])
            self.assertFalse(any(s['occupied']['value'] is False for s in state['zones'][area]['slot_states']))

    def test_change_of_count_resets_proof_immediately(self):
        detector=DynamicSlots();detector.update(self.first,blank(),PROFILE);detector.update(self.next,blank(),PROFILE)
        later=read_image(ROOT/'vision_data/live_frozen_shop_20261101.png')
        state,report=detector.update(later,blank(),PROFILE)
        self.assertEqual(report['areas']['board']['consecutive'],1)
        self.assertFalse(known(state['zones']['board']['count']))

    def test_combat_cannot_keep_shopping_slot_confirmation(self):
        detector=DynamicSlots();detector.update(self.first,blank(),PROFILE);state,_=detector.update(self.next,blank(),PROFILE)
        state['phase']=fact('combat','confirmed')
        state,report=detector.update(self.next,state,PROFILE)
        self.assertFalse(report['applied'])
        self.assertFalse(known(state['zones']['hand']['count']))
        self.assertTrue(all(not known(c['slot']) for c in state['zones']['hand']['cards']))
        state,report=detector.update(self.next,blank(),PROFILE)
        self.assertEqual(report['areas']['hand']['consecutive'],1)

    def test_wrong_aspect_does_not_create_empty_or_occupied_proof(self):
        state,report=DynamicSlots().update(np.zeros((900,1000,3),np.uint8),blank(),PROFILE)
        self.assertFalse(report['applied']);self.assertFalse(known(state['zones']['hand']['count']))

    def test_several_shop_and_board_counts_not_fixed_layout(self):
        for name,shop,board in [('hearthstone_screen.png',4,0),('live_shopping_20261101.png',5,4),('live_frozen_shop_20261101.png',7,7)]:
            image=read_image(ROOT/'vision_data'/name)
            self.assertEqual(len(shop_positions(image)['boxes']),shop)
            self.assertEqual(len(board_positions(image)['boxes']),board)

    def test_small_hand_motion_tracked_large_motion_not_confirmed(self):
        card=read_image(ROOT/'vision_data/live_shopping_t4_20261101.png')[930:1080,850:990]
        def placed(offset):
            image=self.empty.copy();image[930:1080,850+offset:990+offset]=card
            return image
        detector=DynamicSlots();detector.update(placed(0),blank(),PROFILE)
        state,report=detector.update(placed(5),blank(),PROFILE)
        self.assertEqual(report['areas']['hand']['confirmed_slots'],1)
        state,report=detector.update(placed(35),blank(),PROFILE)
        self.assertFalse(known(state['zones']['hand']['count']))

    def test_merged_hand_fan_not_claimed_as_single_card(self):
        card=read_image(ROOT/'vision_data/live_shopping_t4_20261101.png')[930:1080,850:990]
        image=self.empty.copy();image[930:1080,800:940]=card;image[930:1080,900:1040]=card
        detector=DynamicSlots();detector.update(image,blank(),PROFILE);state,report=detector.update(image.copy(),blank(),PROFILE)
        self.assertFalse(known(state['zones']['hand']['count']))

    def test_scaled_frame_coordinates_stay_inside_regions(self):
        image=cv2.resize(self.first,(960,540))
        detector=DynamicSlots();detector.update(image,blank(),PROFILE);state,report=detector.update(image.copy(),blank(),PROFILE)
        rows=slot_geometry(state,PROFILE,Calibration(image.shape,PROFILE))
        self.assertTrue(rows)
        for row in rows:
            self.assertIn('bbox_client',row)
            x,y,w,h=row['bbox_client'];self.assertTrue(0<=x<x+w<=960.1 and 0<=y<y+h<=540.1)

    def test_heldout_accuracy_and_zero_false_confirmations(self):
        result=evaluate(ROOT/'vision_sequences/dynamic_slots_v1/heldout.json')
        totals=result['totals']
        self.assertEqual(totals['frames'],15);self.assertEqual(totals['expected_occupied'],171)
        self.assertGreaterEqual(totals['localized_correct'],160)
        self.assertEqual(totals['confirmed_occupied_wrong'],0);self.assertEqual(totals['confirmed_empty_wrong'],0)

    def test_default_program_uses_dynamic_detector_not_slot_reviews(self):
        from first_hs_match import diagnostic_run
        raw=dict(fields={},phase=dict(value='shopping',status='observed'),**{a:dict(candidates=[]) for a in ('shop','board','hand')})
        observer=Mock();observer.profile=copy.deepcopy(PROFILE);observer.profile['scene_references']=[]
        observer.analyze.side_effect=lambda _, **kwargs:copy.deepcopy(raw)
        agent=Mock();agent.path='fixture';agent.recommend.return_value=dict(status='blocked',action=None,reason='fixture')
        with tempfile.TemporaryDirectory() as directory:
            checkpoint=Path(directory)/'mock_loader_input.bin';checkpoint.write_bytes(b'mocked loader fixture')
            args=argparse.Namespace(output_root=Path(directory),checkpoint=checkpoint,profile=None,window_metadata=None,
                image=None,images=[ROOT/'runs/live_samples_20261101_2039/0009.png',ROOT/'runs/live_samples_20261101_2039/0010.png'],frames=2,interval=0,delay=0)
            with patch('first_hs_match.Observer',return_value=observer),patch('first_hs_match.PartialRecommender',return_value=agent),\
                 patch('pytesseract.image_to_string',return_value=''),patch('hs_observer.slot_calibration.SlotReviews.__init__',side_effect=AssertionError('No exact reviews')),\
                 patch('hs_observer.action_execution.ActionTransaction.issue',side_effect=AssertionError('No client input')):
                path=diagnostic_run(args)
            report=json.loads((path/'frame_00002_report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['dynamic_slots']['areas']['hand']['confirmed_slots'],1)
            self.assertFalse(report['slot_review']['applied']);self.assertFalse(report['execution_diagnostic']['input_sent'])


if __name__=='__main__':unittest.main()
