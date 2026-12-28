import copy
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np
import torch
import taverngym

from hs_observer.knowledge import fact
from hs_observer.schema import CLIENT_VERSION,ROOT
from hs_observer.pipeline import tracked_report
from hs_observer.tracker import GameStateTracker
from hs_observer.tracker_fixtures import base
from hs_observer.policy import Recommender
from unittest.mock import Mock
from partial_agent.observation import encode,stack_history,project_game,TOKENS,DENSE
from partial_agent.model import PartialPolicy
from partial_agent.inference import PartialRecommender


def blank():
    return dict(schema_version=2,fields={},zones={},hero={},phase=fact('shopping','confirmed'),
                client_version=fact(CLIENT_VERSION,'confirmed'),rules={},controls={})


class PartialSchemaTests(unittest.TestCase):
    def test_known_zero_differs_from_unknown(self):
        state=blank();a=encode(state)
        state['fields']['gold']=fact(0,'confirmed');b=encode(state)
        self.assertEqual(a[1][0],b[1][0])
        np.testing.assert_array_equal(a[1][:3],[0,0,0])
        np.testing.assert_array_equal(b[1][:3],[0,1,1])

    def test_unknown_payload_values_are_ignored(self):
        state=blank();a=encode(state)
        state['fields']['gold']=dict(status='unknown',value=999)
        b=encode(state)
        np.testing.assert_array_equal(a[1],b[1])

    def test_empty_and_unrecognized_card_are_different_tokens(self):
        state=blank();a=encode(state)
        state['zones']['board']=dict(cards=[],complete=fact(True,'confirmed'),count=fact(0,'confirmed'))
        b=encode(state)
        self.assertTrue((a[0][11:18]==1).all())
        self.assertTrue((b[0][11:18]==0).all())

    def test_unknown_card_id_never_wraps_into_known_embedding(self):
        state=blank();state['zones']['board']=dict(cards=[dict(identity=fact('BG_FUTURE','confirmed'),slot=fact(0,'confirmed'))])
        self.assertEqual(encode(state)[0][11],1)

    def test_oracle_mask_not_part_of_input(self):
        state=blank();a=encode(state)
        state['native_mask']=[True]*245;b=encode(state)
        np.testing.assert_array_equal(a[1],b[1])

    def test_padding_after_last_valid_frame_does_not_affect_policy(self):
        torch.manual_seed(7);model=PartialPolicy().eval()
        ids,dense,length=stack_history([encode(blank())])
        x=torch.from_numpy(ids).unsqueeze(0);f=torch.from_numpy(dense).unsqueeze(0);n=torch.tensor([length])
        with torch.inference_mode():
            a=model(x,f,n);f[:,1:]=123;x[:,1:]=0;b=model(x,f,n)
        torch.testing.assert_close(a,b)

    def test_projection_hides_grouped_hand_and_never_max_health(self):
        from hs_observer.simulator_fixtures import sample_games
        game=next(g for g in sample_games(seeds=(1,2),per_seed=12)
                  if project_game(g,1,0,'clear')['zones']['hand']['cards'])
        clear=project_game(game,1,0,'clear')
        state=project_game(game,1,0,'screen_like')
        self.assertTrue(clear['zones']['hand']['cards'])
        self.assertIsNone(state['zones']['hand']['cards'][-1]['identity']['value'])
        for zone in state['zones'].values():
            for card in zone['cards']: self.assertNotIn('max_health',card)
        self.assertEqual(state['rules'],{})


CHECKPOINTS=sorted((ROOT/'runs/partial_agent').glob('*/student.pt'))


@unittest.skipUnless(CHECKPOINTS,'Requires trained partial student')
class PartialIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.agent=PartialRecommender(CHECKPOINTS[-1])

    def test_model_analyzes_incomplete_state_without_leaking_action(self):
        state=blank();result=self.agent.recommend(state,[encode(state)])
        self.assertEqual(result['status'],'blocked')
        self.assertIsNone(result['action'])
        self.assertTrue(result['input']['analysis_performed'])
        self.assertFalse(result['input']['requires_full_taverngym_observation'])

    def test_only_confirmed_visible_action_can_be_recommended(self):
        state=blank();state['rules']={k:fact(v,'confirmed') for k,v in dict(needs_action=True,pending=False,action_cap_reached=False,skipping=False).items()}
        result=self.agent.recommend(state,[encode(state)])
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['action'],0)

    def test_true_native_mask_allows_partial_input_and_blocks_illegal_maximum(self):
        game=taverngym.Game(seed=17)
        state=project_game(game,17,0,'minimal');history=[encode(state)]
        mask=np.frombuffer(game.legal_mask(0),dtype=np.uint8).astype(bool)
        illegal=int(np.flatnonzero(~mask)[0]);scores=torch.zeros(245);scores[illegal]=1e12
        with patch.object(self.agent,'logits',return_value=scores):
            result=self.agent.recommend(state,history,native_mask=mask)
        self.assertEqual(result['status'],'ready')
        self.assertTrue(mask[result['action']]);self.assertNotEqual(result['action'],illegal)

    def test_version_conflict_blocks_network(self):
        state=blank();state['client_version']=fact('99.0','confirmed')
        with patch.object(self.agent,'logits',side_effect=AssertionError('must not run')):
            result=self.agent.recommend(state,[encode(state)])
        self.assertEqual(result['status'],'blocked')

    def test_contradictory_visible_and_native_mask_rejected(self):
        state=blank();state['phase']=fact('combat','confirmed')
        mask=np.zeros(245,bool);mask[0]=True
        result=self.agent.recommend(state,[encode(state)],native_mask=mask)
        self.assertEqual(result['status'],'blocked')

    def test_pipeline_partial_policy_can_recommend_while_legacy_is_incomplete(self):
        state=base();state['rules']={k:fact(v,'confirmed') for k,v in dict(needs_action=True,pending=False,action_cap_reached=False,skipping=False).items()}
        legacy=Recommender.__new__(Recommender)
        legacy.metadata=dict(num_features=3227,num_cards=124);legacy.path='legacy_test_no_forward'
        legacy.model=Mock(side_effect=AssertionError('Legacy must stay blocked'))
        tracker=GameStateTracker('partial-test')
        report=tracked_report(np.zeros((540,960,3),np.uint8),{},state,legacy,tracker,
            '2026-11-01T12:00:00+01:00','1','synthetic_gate_fixture',{},[960,540],self.agent)
        self.assertEqual(report['legacy_recommendation']['status'],'blocked')
        self.assertEqual(report['recommendation']['status'],'ready')
        self.assertEqual(report['recommendation']['action'],0)
        legacy.model.assert_not_called()

    def test_session_history_is_not_shared_between_trackers(self):
        self.assertFalse(hasattr(GameStateTracker('new'),'partial_policy_history'))

    def test_trained_model_distinguishes_unknown_gold_from_confirmed_zero(self):
        state=blank();unknown=self.agent.logits([encode(state)])
        state['fields']['gold']=fact(0,'confirmed')
        zero=self.agent.logits([encode(state)])
        self.assertGreater(float(torch.max(torch.abs(unknown-zero))),1e-5)

    def test_partial_pipeline_does_not_require_legacy_weights(self):
        state=blank();tracker=GameStateTracker('standalone-partial')
        report=tracked_report(np.zeros((540,960,3),np.uint8),{},state,None,tracker,
            '2026-11-01T12:00:00+01:00','1','standalone_fixture',{},[960,540],self.agent)
        self.assertEqual(report['legacy_recommendation']['status'],'disabled')
        self.assertTrue(report['partial_policy']['analysis_performed'])
        self.assertEqual(report['model']['checkpoint'],self.agent.path)


if __name__=='__main__': unittest.main()
