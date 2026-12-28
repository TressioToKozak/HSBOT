import json
import unittest
from pathlib import Path
from hs_observer.knowledge import fact
from hs_observer.play_validation import check_play
from hs_observer.action_execution import ActionTransaction, effect
from verify_native_hand_actions import run_cases
from hs_observer.hand_cards import HandCardVerifier
from hsbg_catalog.vision import ArtworkMatcher,latest_index
from hs_observer.capture import read_image
import numpy as np

ROOT=Path(__file__).resolve().parents[1]


def state(kind='spell',count=6,unplayable=True,status='confirmed'):
    card=dict(slot=fact(0,'confirmed'),present=fact(True,'confirmed'),kind=fact(kind,status),
              unplayable=fact(unplayable,status),cost=fact(),identity=fact())
    return dict(zones=dict(hand=dict(cards=[card]),board=dict(count=fact(count,'confirmed'))))


class HandPlayTests(unittest.TestCase):
    def test_actual_artwork_crops_and_blank(self):
        verifier=HandCardVerifier(ArtworkMatcher(latest_index()))
        for path,expected in [('runs/live_samples_20261101_2039/0010.png','BG36_520t'),
                              ('vision_data/live_frozen_shop_20261101.png','BGS_034')]:
            row,evidence=verifier.recognize(read_image(ROOT/path)[930:1080,850:995])
            self.assertIsNotNone(row,path)
            self.assertEqual(row['external_id'],expected)
            self.assertGreaterEqual(evidence[0]['inliers'],12)
        row,_=verifier.recognize(np.zeros((150,145,3),np.uint8))
        self.assertIsNone(row)

    def test_lockbox_rejects_all_positions(self):
        for action in range(46,54):
            verdict=check_play(state(),action)
            self.assertEqual(verdict['status'],'illegal')
            self.assertIsNone(verdict['target'])

    def test_uncertain_rule_does_not_become_proof(self):
        self.assertEqual(check_play(state(status='uncertain'),52)['status'],'unknown')

    def test_geometry_alone_does_not_allow_minion(self):
        verdict=check_play(state('minion',6,False),52)
        self.assertTrue(verdict['position_fits_minion_insertion'])
        self.assertEqual(verdict['status'],'unknown')

    def test_full_board_blocks_unknown_variant(self):
        self.assertEqual(check_play(state('minion',7,False),52)['status'],'illegal')

    def test_unknown_card_not_zero(self):
        self.assertIsNone(state()['zones']['hand']['cards'][0]['cost']['value'])
        self.assertEqual(check_play(dict(zones={}),52)['status'],'unknown')

    def test_forged_ready_decision_cannot_execute_lockbox(self):
        with self.assertRaises(ValueError):
            ActionTransaction(dict(status='ready',action=52,legality_source='confirmed_visible_constraints'),
                              'frame','hash',state(),{},0)

    def test_mock_sell_effect_requires_gold_and_board_change(self):
        before=dict(fields=dict(gold=fact(3,'confirmed')),zones=dict(board=dict(count=fact(2,'confirmed'))))
        after=dict(fields=dict(gold=fact(4,'confirmed')),zones=dict(board=dict(count=fact(1,'confirmed'))))
        self.assertTrue(effect(16,before,after))
        self.assertFalse(effect(16,before,before))

    def test_real_saved_reports(self):
        cases=[('20261101_221008_ede3cd7a','BG36_520t','spell'),
               ('20261101_221320_b9aa7eef','BGS_034','minion')]
        for directory,family,kind in cases:
            files=sorted((ROOT/'runs/first_match'/directory).glob('*.json'))
            reports=[json.loads(p.read_text(encoding='utf-8')) for p in files]
            reports=[r for r in reports if 'hand_card_analysis' in r]
            self.assertTrue(reports)
            report=reports[-1]
            self.assertEqual(report['hand_card_analysis']['family_id'],family)
            self.assertEqual(report['hand_card_analysis']['kind'],kind)
            self.assertEqual(report['requested_play_validation']['status'],'illegal')

    def test_native_mask_and_execution_eight_cases(self):
        report=run_cases()
        self.assertTrue(report['build_matches_sources'])
        for case in report['cases']:
            expected=case['case'] not in ('lockbox_pos6','lockbox_pos0','minion_full_board')
            self.assertEqual(case['mask_legal'],expected,case['case'])
            self.assertEqual(case['accepted'],expected,case['case'])
            self.assertFalse(case['client_input_sent'])


if __name__=='__main__':unittest.main()
