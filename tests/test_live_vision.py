import copy
import json
from pathlib import Path
import unittest
import argparse
import itertools
import tempfile
from unittest.mock import Mock
from unittest.mock import patch
import numpy as np
from hs_observer.capture import read_image,crop_region
from hs_observer.recognition import NumberReader
from hs_observer.temporal_vision import TemporalVision
from hs_observer.diagnostic_execution import scene_from_references,Calibration,slot_geometry,preview,prepare_diagnostic
from hs_observer.live_vision import tier_reading,enrich
from hs_observer.knowledge import reconstruct,fact
from hs_observer.legal import visible_actions
from hs_observer.observer import card_candidates

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'hs_observer/live_profile.json').read_text())


def raw(value=0,phase='shopping'):
    return dict(fields=dict(gold=dict(value=value,status='observed',reason='OCR')),
                phase=dict(value=phase,status='observed'),shop=dict(candidates=[]),board=dict(candidates=[]),hand=dict(candidates=[]))


class TemporalTests(unittest.TestCase):
    def test_two_current_observations_confirm_real_zero(self):
        memory=TemporalVision()
        self.assertEqual(memory.update(raw())['fields']['gold']['status'],'candidate')
        self.assertEqual(memory.update(raw())['fields']['gold']['status'],'observed')

    def test_missing_is_not_zero_or_confirmed_history(self):
        memory=TemporalVision();memory.update(raw());memory.update(raw())
        missing=raw(None);missing['fields']['gold']['status']='unknown'
        self.assertIsNone(memory.update(missing)['fields']['gold']['value'])
        self.assertEqual(memory.update(raw())['fields']['gold']['status'],'candidate')

    def test_change_and_phase_transition_reset_confirmation(self):
        memory=TemporalVision();memory.update(raw());memory.update(raw())
        self.assertEqual(memory.update(raw(3))['fields']['gold']['status'],'candidate')
        self.assertEqual(memory.update(raw(3,'combat'))['fields']['gold']['status'],'candidate')

    def test_input_not_mutated(self):
        observation=raw();before=copy.deepcopy(observation);TemporalVision().update(observation)
        self.assertEqual(observation,before)


class LiveVisionTests(unittest.TestCase):
    def test_continuous_runs_past_two_frames_and_recovers_focus_loss(self):
        import torch
        from first_hs_match import diagnostic_run
        frame=np.zeros((1080,1920,3),np.uint8)
        data=raw(None);data['fields']['gold']['status']='unknown'
        observer=Mock();observer.profile=copy.deepcopy(PROFILE);observer.profile['scene_references']=[]
        observer.analyze.side_effect=lambda _, **kwargs:copy.deepcopy(data)
        agent=Mock();agent.path='fixture'
        agent.logits.return_value=torch.zeros(245)
        agent.recommend.side_effect=lambda state,history,conflicts=False,**kwargs:dict(status='blocked',action=None,
            reason='fixture_unknown',input=dict(history_length=len(history),analysis_performed=True))
        clock=[0]
        captures=itertools.chain([RuntimeError('foreground lost')],itertools.repeat((frame,None)))
        def capture(**kwargs):
            clock[0]+=1
            result=next(captures)
            if isinstance(result,Exception): raise result
            return result
        with tempfile.TemporaryDirectory() as folder:
            checkpoint=Path(folder)/'mock_loader_input.bin';checkpoint.write_bytes(b'mocked loader fixture')
            args=argparse.Namespace(output_root=Path(folder),checkpoint=checkpoint,profile=None,
                window_metadata=None,images=None,image=None,frames=1,continuous=True,duration=12,delay=0,interval=0)
            with patch('first_hs_match.Observer',return_value=observer),patch('first_hs_match.PartialRecommender',return_value=agent),\
                 patch('first_hs_match.capture_window',side_effect=capture),patch('pytesseract.image_to_string',return_value=''),\
                 patch('first_hs_match.time.monotonic',side_effect=lambda:clock[0]),patch('first_hs_match.time.sleep'),\
                 patch('hs_observer.action_execution.ActionTransaction.issue',side_effect=AssertionError('No input')):
                output=diagnostic_run(args)
            events=[json.loads(line) for line in (output/'events.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertGreater(events[-1]['frames'],2)
            self.assertTrue(any(e['event']=='capture_unavailable' for e in events))
            self.assertEqual(sum(e['event']=='recognition_gap_reset' for e in events),1)
            self.assertFalse(events[-1]['input_sent'])

    def test_real_white_gold_counter(self):
        reader=NumberReader();image=read_image(ROOT/'vision_data/live_shopping_20261101.png')
        self.assertEqual(reader.read_white(crop_region(image,PROFILE['regions']['gold']),100,True)['value'],[0,8])

    def test_later_real_gold_and_armor(self):
        reader=NumberReader();image=read_image(ROOT/'vision_data/live_shopping_t4_20261101.png')
        self.assertEqual(reader.read_white(crop_region(image,PROFILE['regions']['gold']),100,True)['value'],[0,9])
        self.assertEqual(reader.read_white(crop_region(image,PROFILE['regions']['armor']),100)['value'],5)

    def test_disagreeing_white_ocr_not_promoted(self):
        outputs=[dict(text=['0/8'],conf=[95]),dict(text=['8/8'],conf=[95]),dict(text=['0/8'],conf=[95])]
        with patch('hs_observer.recognition.pytesseract.image_to_data',side_effect=outputs):
            self.assertIsNone(NumberReader().read_white(np.zeros((37,77,3),np.uint8),100,True)['value'])

    def test_real_phases_including_modal_and_later_combat(self):
        for name,expected in [('live_shopping_20261101.png','shopping'),('live_shopping_t4_20261101.png','shopping'),
            ('live_shopping_t4_next_20261101.png','shopping'),('live_combat_20261101.png','combat'),
            ('live_combat_next_20261101.png','combat'),('live_trinket_20261101.png','selection'),
            ('diagnostic_hero_selection_20261101.png','hero_selection')]:
            with self.subTest(name=name):self.assertEqual(scene_from_references(read_image(ROOT/'vision_data'/name),PROFILE),expected)

    def test_later_frozen_shop_separate_frame(self):
        self.assertEqual(scene_from_references(read_image(ROOT/'vision_data/live_frozen_shop_next_20261101.png'),PROFILE),'shopping')

    def test_real_tier3_then_tier4(self):
        self.assertEqual(tier_reading(read_image(ROOT/'vision_data/live_shopping_20261101.png'),PROFILE)['value'],3)
        self.assertEqual(tier_reading(read_image(ROOT/'vision_data/live_shopping_t4_20261101.png'),PROFILE)['value'],4)

    def test_combat_does_not_invent_shop_or_gold(self):
        data=raw([0,9]);data['controls']={};image=read_image(ROOT/'vision_data/live_combat_20261101.png')
        data=enrich(data,image,PROFILE,'combat')
        self.assertIsNone(data['fields']['gold']['value']);self.assertEqual(data['shop']['candidates'],[])
        self.assertEqual(data['shop']['status'],'unknown')

    def test_unknown_hand_still_unknown_when_no_contours(self):
        self.assertEqual(card_candidates(np.zeros((150,680,3),np.uint8),NumberReader(),'hand',False),[])

    def test_color_alone_cannot_confirm_freeze(self):
        data=reconstruct(raw());data['controls']={'freeze':{'enabled':fact(True,'uncertain')}}
        self.assertNotEqual(visible_actions(data)['values'][2],1)

    def test_calibrated_freeze_with_current_zero_cost(self):
        data=reconstruct(raw());data['controls']={'freeze':{'enabled':fact(True,'confirmed',source='calibrated_enabled_control_template')}}
        data['fields']['freeze_price']=fact(0,'confirmed')
        self.assertEqual(visible_actions(data)['values'][2],1)
        self.assertFalse(any(a['index']==2 for a in visible_actions(data)['possible_actions']))
        data['phase']=fact('combat','confirmed')
        self.assertEqual(visible_actions(data)['values'][2],0)

    def test_offline_freeze_coordinate_in_expected_region(self):
        state=reconstruct(raw());cal=Calibration((1080,1920,3),PROFILE)
        result=preview(state,PROFILE,cal,[],2)
        self.assertEqual(result['target']['area'],'control:freeze')
        x,y=result['target']['client_pixels']
        self.assertTrue(1198<=x<1279 and 104<=y<248)
        state['controls']={'freeze':{'enabled':fact(True,'confirmed',source='calibrated_enabled_control_template')}}
        state['fields']['freeze_price']=fact(0,'confirmed')
        report=dict(reconstruction=state,recommendation=dict(status='blocked',action=None,reason='unknown version'))
        diagnostic=prepare_diagnostic(report,np.zeros((1080,1920,3),np.uint8),PROFILE,'f','h',0)
        self.assertEqual(diagnostic['legal_ui_targets'][0]['action'],2)
        self.assertEqual(diagnostic['legal_ui_targets'][0]['target']['area'],'control:freeze')
        self.assertFalse(diagnostic['input_sent'])


if __name__=='__main__':unittest.main()
