import unittest
import numpy as np
from hs_observer.capture import read_image
from hs_observer.observer import Observer, strict_match, phase_from_words
from hs_observer.cards import CardReferences
from hs_observer.adapter import adapt
from hs_observer.policy import Recommender
from hs_observer.panel import diagnostic_image
from hs_observer.knowledge import reconstruct
from hs_observer.review import apply_review
from hs_observer.schema import FEATURE_INDEX
from pathlib import Path


class ObserverIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.observer=Observer()
        cls.frame=read_image('vision_data/hearthstone_screen.png')
        cls.state=cls.observer.analyze(cls.frame)

    def test_known_screen_regression_not_holdout(self):
        for key,value in [('gold',[3,3]),('health',30),('armor',16),('tavern',1)]:
            self.assertEqual(self.state['fields'][key]['value'],value)
        self.assertEqual(self.state['phase']['value'],'shopping')
        self.assertEqual(len(self.state['shop']['candidates']),4)
        self.assertTrue(all(c['card_id'] is None for c in self.state['shop']['candidates']))
        self.assertIsNone(self.state['board']['value'])

    def test_eight_gold_references_regression_not_holdout(self):
        for label,image in self.observer.gold_refs:
            with self.subTest(label=label):
                self.assertEqual(strict_match(image,self.observer.gold_refs)['value'],label)

    def test_phase_rules_and_conflict(self):
        for words,expected in [('choose your hero','hero_selection'),('walka','combat'),
                               ('defeat','game_over'),('combat defeat',None),('',None)]:
            self.assertEqual(phase_from_words(words),expected)

    def test_card_reference_validation(self):
        empty=CardReferences([])
        self.assertIsNone(empty.identify(self.frame)['card_id'])
        with self.assertRaises(ValueError): CardReferences([dict(card_id='NOT_A_REAL_CARD',verified=True)])
        with self.assertRaises(ValueError): CardReferences([dict(card_id='AT_121',verified=False)])

    def test_real_checkpoint_legal_action_and_live_block(self):
        recommender=Recommender('hearthstone_ppo_best.pt','hearthstone_teacher_v2.pt')
        self.assertEqual(recommender.simulator_smoke()['result']['status'],'ready')
        observation=adapt(self.state,3227,124)
        self.assertEqual(recommender.recommend(observation)['status'],'blocked')

    def test_panel_render(self):
        observation=adapt(self.state,3227,124)
        report=dict(state=self.state,adapter=observation.summary(),recommendation=dict(status='blocked',reason='Brak danych'))
        image=diagnostic_image(self.frame,report)
        self.assertEqual(image.width,1570)
        self.assertGreaterEqual(image.height,760)

    def test_screenshot_knowledge_does_not_promote_families_or_empty_hand(self):
        state=reconstruct(self.state)
        self.assertEqual(len(state['zones']['shop']['cards']),4)
        self.assertTrue(all(c['identity']['status']=='unknown' for c in state['zones']['shop']['cards']))
        self.assertTrue(all(c['golden']['status']=='unknown' for c in state['zones']['shop']['cards']))
        self.assertIsNone(state['zones']['hand']['count']['value'])
        self.assertEqual(state['client_version']['status'],'unknown')

    def test_explicit_review_maps_only_visually_confirmed_facts(self):
        knowledge=apply_review(self.frame,reconstruct(self.state),Path('vision_annotations/hearthstone_screen_review_v1.json'))
        partial=adapt(knowledge,3227,124)
        self.assertEqual(partial.summary()['known_cards'],15)
        self.assertGreater(partial.summary()['known_features'],400)
        self.assertFalse(partial.complete)
        self.assertEqual(partial.features[FEATURE_INDEX['board[0].present']],0)
        import numpy as np
        self.assertTrue(np.isnan(partial.features[FEATURE_INDEX['shop[0].payload.max_health']]))


if __name__=='__main__': unittest.main()
