import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import torch
import taverngym

from hs_observer.adapter import adapt,from_simulator,PartialObservation
from hs_observer.knowledge import fact,reconstruct
from hs_observer.legal import visible_actions,compare_masks,audit_observation
from hs_observer.policy import Recommender
from hs_observer.schema import FEATURE_NAMES,CARD_NAMES,CARD_INDEX,runtime_contract
from hs_observer.simulator_fixtures import view_from_simulator
from hs_observer.review import template,apply_review


def confirmed(value): return fact(value,'confirmed',source='test_fixture')


def generated_games():
    for seed in (1,2,11):
        game=taverngym.Game(seed=seed)
        captured=0
        for _ in range(200):
            if game.is_over() or captured>=12: break
            for seat in range(game.num_players):
                if not game.needs_action(seat): continue
                if seat==0:
                    captured+=1
                    yield taverngym.Game.from_json(game.state_json())
                game.step(seat,int(game.bot_action(seat)))


class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games=list(generated_games())
        cls.recommender=Recommender('hearthstone_ppo_best.pt','hearthstone_teacher_v2.pt')

    def test_exact_schema_and_runtime(self):
        self.assertEqual(len(set(FEATURE_NAMES)),3227)
        self.assertEqual(len(set(CARD_NAMES)),124)
        self.assertEqual(CARD_INDEX['shop[0]'],36)
        self.assertTrue(runtime_contract()['valid'])

    def test_decoded_simulator_fields_equal_native_observation(self):
        for game in self.games:
            view=view_from_simulator(game)
            partial=adapt(view,3227,124)
            native=from_simulator(game)
            f=np.isfinite(partial.features);c=partial.cards>=0
            np.testing.assert_allclose(partial.features[f],native.features[f],rtol=0,atol=1e-6)
            np.testing.assert_array_equal(partial.cards[c],native.cards[c])
            self.assertNotIn('golden_variant_mismatch',','.join(partial.blockers))

    def test_partial_action_constraints_match_engine(self):
        compared=0
        for game in self.games:
            result=compare_masks(visible_actions(view_from_simulator(game)),from_simulator(game).legal_mask)
            self.assertEqual(result['mismatches'],[])
            compared+=result['compared_actions']
        self.assertGreater(compared,100)

    def test_real_model_legal_recommendations_on_generated_states(self):
        actions=[]
        for game in self.games[::3]:
            observation=from_simulator(game)
            audit_observation(observation,visible_actions(view_from_simulator(game)))
            result=self.recommender.recommend(observation)
            self.assertEqual(result['status'],'ready',result)
            self.assertTrue(observation.legal_mask[result['action']])
            actions.append(result['action'])
        self.assertGreater(len(actions),5)

    def test_unknown_card_never_becomes_empty(self):
        state=view_from_simulator(self.games[0])
        state['zones']['board']=dict(count=confirmed(1),complete=confirmed(True),cards=[dict(
            slot=confirmed(0),present=confirmed(True),identity=confirmed('BG_UNKNOWN_FUTURE'),kind=confirmed('minion'),golden=confirmed(False))])
        o=adapt(state,3227,124)
        self.assertEqual(o.cards[CARD_INDEX['board[0]']],-1)
        self.assertIn('card_not_in_simulator:BG_UNKNOWN_FUTURE',o.blockers)

    def test_unresolved_and_wrong_golden_variant_block(self):
        state=view_from_simulator(self.games[0])
        card=dict(slot=confirmed(0),present=confirmed(True),identity=confirmed('BG20_100_G'),kind=confirmed('minion'),golden=fact())
        state['zones']['board']=dict(count=confirmed(1),complete=confirmed(True),cards=[card])
        o=adapt(state,3227,124)
        self.assertEqual(o.cards[CARD_INDEX['board[0]']],-1)
        self.assertTrue(any('unresolved_golden_variant' in b for b in o.blockers))
        card['golden']=confirmed(False)
        o=adapt(state,3227,124)
        self.assertTrue(any('golden_variant_mismatch' in b for b in o.blockers))
        card['golden']=confirmed(True)
        o=adapt(state,3227,124)
        self.assertGreater(o.cards[CARD_INDEX['board[0]']],0)

    def test_incomplete_board_not_zero_filled(self):
        state=view_from_simulator(self.games[0])
        state['zones']['board']=dict(count=fact(),complete=fact(),cards=[])
        o=adapt(state,3227,124)
        self.assertTrue(np.isnan(o.features[68:285]).all())
        self.assertTrue((o.cards[19:26]==-1).all())

    def test_duplicate_slots_block_without_inventing_empties(self):
        state=view_from_simulator(self.games[0])
        card=dict(slot=confirmed(0),present=confirmed(True))
        state['zones']['board']=dict(count=confirmed(2),complete=confirmed(True),cards=[card,copy.deepcopy(card)])
        o=adapt(state,3227,124)
        self.assertIn('invalid_or_duplicate_slots:board',o.blockers)
        self.assertTrue((o.cards[19:26]==-1).all())

    def test_version_mismatch_blocks_before_forward(self):
        state=view_from_simulator(self.games[0]);state['client_version']=confirmed('99.0.0')
        o=adapt(state,3227,124)
        with patch.object(self.recommender.model,'forward',wraps=self.recommender.model.forward) as forward:
            self.assertEqual(self.recommender.recommend(o)['status'],'blocked')
            forward.assert_not_called()
        self.assertIn('screen_simulator_version_mismatch',o.blockers)

    def test_mask_disagreement_blocks_before_forward(self):
        observation=from_simulator(self.games[0])
        visible={'values':[-1]*245}
        index=int(np.flatnonzero(observation.legal_mask)[0]);visible['values'][index]=0
        self.assertEqual(audit_observation(observation,visible)['mismatches'],[index])
        with patch.object(self.recommender.model,'forward',wraps=self.recommender.model.forward) as forward:
            self.assertEqual(self.recommender.recommend(observation)['status'],'blocked')
            forward.assert_not_called()

    def test_illegal_maximum_logit_cannot_win(self):
        observation=from_simulator(self.games[0]);illegal=int(np.flatnonzero(~observation.legal_mask)[0])
        logits=torch.zeros((1,245));logits[0,illegal]=1e12
        with patch.object(self.recommender.model,'forward',return_value=logits):
            result=self.recommender.recommend(observation)
        self.assertNotEqual(result['action'],illegal)
        self.assertTrue(observation.legal_mask[result['action']])

    def test_finite_unverified_arrays_do_not_authorize_inference(self):
        native=from_simulator(self.games[0])
        fake=PartialObservation(native.features,native.cards,native.legal_mask)
        self.assertFalse(fake.complete)

    def test_review_bound_to_pixels_and_rejects_native_masks(self):
        frame=np.zeros((20,20,3),np.uint8)
        knowledge=reconstruct(dict(fields={},phase={'value':None}))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'review.json';payload=template(frame,knowledge)
            path.write_text(json.dumps(payload),encoding='utf-8')
            self.assertEqual(apply_review(frame,knowledge,path)['source'],'reviewed_screen')
            with self.assertRaises(ValueError): apply_review(frame+1,knowledge,path)
            payload['reconstruction']['native_mask']=[True]*245
            path.write_text(json.dumps(payload),encoding='utf-8')
            with self.assertRaises(ValueError): apply_review(frame,knowledge,path)


if __name__=='__main__': unittest.main()
