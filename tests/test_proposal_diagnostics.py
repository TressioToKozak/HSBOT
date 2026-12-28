import copy
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np
import torch
from partial_agent.proposals import diagnose,ui_choices
from partial_agent.inference import PartialRecommender
from partial_agent.observation import encode
from hs_observer.knowledge import fact,reconstruct
from hs_observer.action_execution import ActionTransaction
from hs_observer.capture import read_image
from hs_observer.slot_calibration import SlotReviews
from hs_observer.diagnostic_execution import prepare_diagnostic
import json

ROOT=Path(__file__).resolve().parents[1]
MODEL=ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt'


def state():
    return dict(fields={},zones={a:dict(cards=[]) for a in ('shop','board','hand')},rules={},hero={},
                phase=fact('shopping','confirmed'),controls={'freeze':{'enabled':fact(True,'confirmed',source='calibrated_enabled_control_template')}})


class ProposalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.agent=PartialRecommender(MODEL)

    def test_raw_unverified_and_model_ranked_verified_subset_separate(self):
        s=state();s['fields']['freeze_price']=fact(0,'confirmed')
        scores=torch.zeros(245);scores[8]=100;scores[2]=5;scores[0]=1
        with patch.object(self.agent,'logits',return_value=scores):
            execution=self.agent.recommend(s,[encode(s)])
            report=diagnose(self.agent,s,[encode(s)],execution)
        self.assertEqual(execution['status'],'blocked');self.assertIsNone(execution['action'])
        self.assertEqual(report['raw_proposal']['action'],8)
        self.assertEqual(report['raw_proposal']['status'],'unverified_proposal')
        self.assertEqual(report['raw_legality']['status'],'unknown')
        self.assertIn('zones.shop.slot[0].confirmed_position',report['raw_legality']['missing'])
        self.assertEqual(report['verified_ui_subset_proposal']['action'],2)
        self.assertEqual(report['verified_ui_subset_proposal']['candidate_count'],2)
        self.assertFalse(report['execution_allowed'])

    def test_proposals_cannot_enter_executor(self):
        s=state();s['fields']['freeze_price']=fact(0,'confirmed')
        result=diagnose(self.agent,s,[encode(s)],dict(status='blocked',reason='test'))
        for proposal in (result['raw_proposal'],result['verified_ui_subset_proposal']):
            with self.assertRaises(ValueError):ActionTransaction(proposal,'f','hash',s,{},0)

    def test_combat_proposal_is_visible_but_illegal(self):
        s=state();s['phase']=fact('combat','confirmed')
        report=diagnose(self.agent,s,[encode(s)],dict(status='blocked',reason='combat'))
        self.assertIsNotNone(report['raw_proposal'])
        self.assertEqual(report['raw_legality']['status'],'illegal')
        self.assertEqual(report['verified_ui_subset_proposal']['name'],'ObserveCombat')

    def test_wait_is_client_behaviour_not_native_endturn_proof(self):
        s=state();choices=ui_choices(s)
        self.assertEqual(len(choices),1)
        self.assertEqual(choices[0]['name'],'WaitUntilCombat')
        self.assertEqual(choices[0]['scope'],'read_only_client_behaviour')
        s['phase']=fact();self.assertEqual(ui_choices(s),[])

    def test_conflicts_keep_raw_only_and_no_history_does_not_infer(self):
        s=state();result=diagnose(self.agent,s,[encode(s)],dict(status='blocked'),conflicts=True)
        self.assertIsNotNone(result['raw_proposal']);self.assertIsNone(result['verified_ui_subset_proposal'])
        with patch.object(self.agent,'logits',side_effect=AssertionError('no history')):
            result=diagnose(self.agent,s,[],dict(status='blocked'))
        self.assertIsNone(result['raw_proposal'])

    def test_known_version_mismatch_still_blocks_original_gate(self):
        s=state();s['client_version']=fact('99.0','confirmed')
        execution=self.agent.recommend(s,[encode(s)])
        result=diagnose(self.agent,s,[encode(s)],execution)
        self.assertEqual(execution['status'],'blocked');self.assertFalse(result['execution_allowed'])
        self.assertIsNotNone(result['raw_proposal'])

    def test_invalid_logits_not_exposed_as_valid_proposal(self):
        with patch.object(self.agent,'logits',return_value=torch.full((245,),float('nan'))):
            result=diagnose(self.agent,state(),[encode(state())],dict(status='blocked'))
        self.assertIsNone(result['raw_proposal']);self.assertIn('analysis_error',result)


class SlotReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.reviews=SlotReviews(ROOT/'vision_annotations/slot_layouts_v1.json')

    def blank(self):
        raw=dict(fields={},phase=dict(value='shopping',status='observed'))
        for area in ('shop','board','hand'):raw[area]=dict(candidates=[])
        return reconstruct(raw)

    def test_real_complete_rows_and_partial_hand_without_fake_ids(self):
        image=read_image(ROOT/'vision_data/live_frozen_shop_next_20261101.png')
        knowledge=self.blank();before=copy.deepcopy(knowledge)
        result,review=self.reviews.apply(image,knowledge)
        self.assertEqual(knowledge,before)
        self.assertTrue(review['applied'])
        for area in ('shop','board'):
            self.assertEqual(result['zones'][area]['count']['value'],7)
            self.assertEqual([c['slot']['value'] for c in result['zones'][area]['cards']],list(range(7)))
            self.assertTrue(all(c['identity']['value'] is None for c in result['zones'][area]['cards']))
        self.assertEqual(result['zones']['hand']['cards'][0]['slot']['status'],'uncertain')
        self.assertEqual(result['zones']['hand']['count']['status'],'unknown')

    def test_one_pixel_change_revokes_entire_review(self):
        image=read_image(ROOT/'vision_data/live_shopping_t4_20261101.png');image=image.copy();image[0,0,0]^=1
        knowledge=self.blank();result,review=self.reviews.apply(image,knowledge)
        self.assertFalse(review['applied']);self.assertEqual(result,knowledge)

    def test_real_buy_slot_mapping_does_not_claim_legal_action(self):
        image=read_image(ROOT/'vision_data/live_shopping_t4_20261101.png')
        state,_=self.reviews.apply(image,self.blank())
        report=dict(reconstruction=state,recommendation=dict(status='blocked',action=None,reason='Missing legal proof'))
        report['move_report']=dict(raw_proposal=dict(action=8,status='unverified_proposal'),raw_legality=dict(status='unknown'))
        profile=json.loads((ROOT/'hs_observer/live_profile.json').read_text())
        result=prepare_diagnostic(report,image,profile,'f','hash',0)
        self.assertEqual(result['unverified_proposal_target']['status'],'mapped')
        self.assertEqual(result['unverified_proposal_target']['target']['area'],'hand')
        self.assertEqual(result['status'],'blocked');self.assertFalse(result['input_sent'])

    def test_other_real_screen_does_not_get_slots(self):
        result,review=self.reviews.apply(read_image(ROOT/'vision_data/live_combat_20261101.png'),self.blank())
        self.assertFalse(review['applied']);self.assertEqual(result['zones']['board']['count']['status'],'unknown')


if __name__=='__main__':unittest.main()
