import copy
import unittest
import numpy as np
from hs_observer.knowledge import fact,known
from hs_observer.tracker import GameStateTracker,facts
from hs_observer.tracker_fixtures import base,unit,zone,demo_observations,confirmed
from hs_observer.adapter import adapt


class TrackerTests(unittest.TestCase):
    def setUp(self): self.tracker=GameStateTracker('test')
    def update(self,state,index): return self.tracker.update(state,f'2026-11-01T12:00:{index:02d}+01:00',str(index))

    def test_hidden_dynamic_values_are_not_confirmed_or_zeroed(self):
        first=base();self.update(first,0)
        hidden=copy.deepcopy(first);hidden['fields']['gold']=fact();hidden['hero']['identity']=fact();hidden['client_version']=fact()
        merged=self.update(hidden,1)
        self.assertEqual(merged['fields']['gold']['value'],3)
        self.assertEqual(merged['fields']['gold']['status'],'uncertain')
        self.assertTrue(known(merged['hero']['identity']))
        self.assertTrue(known(merged['client_version']))
        self.assertTrue(np.isnan(adapt(merged,3227,124).features[7]))

    def test_facts_have_source_timestamp_and_confidence(self):
        merged=self.update(base(),0)
        for _,reading in facts(merged):
            self.assertIn('source',reading);self.assertIn('observed_at',reading);self.assertIn('confidence',reading)

    def test_absent_board_detection_never_means_empty(self):
        first=base();first['zones']['board']=zone([unit(track='board-A')]);self.update(first,0)
        second=copy.deepcopy(first);second['zones']['board']=dict(cards=[],count=fact(),complete=fact())
        merged=self.update(second,1)
        self.assertEqual(len(merged['zones']['board']['last_seen_cards']),1)
        observation=adapt(merged,3227,124)
        self.assertTrue((observation.cards[19:26]==-1).all())
        self.assertTrue(np.isnan(observation.features[68:285]).all())
        again=self.update(second,2)
        self.assertEqual(len(again['zones']['board']['last_seen_cards']),1)

    def test_verified_identity_continuity_recovers_card_not_stats(self):
        first=base();first['zones']['board']=zone([unit(track='board-A')]);self.update(first,0)
        second=copy.deepcopy(first);card=second['zones']['board']['cards'][0]
        card['identity']=fact();card['golden']=fact();card['attack']=fact()
        merged=self.update(second,1);card=merged['zones']['board']['cards'][0]
        self.assertTrue(known(card['identity']));self.assertTrue(known(card['golden']))
        self.assertFalse(known(card['attack']))
        self.assertGreater(adapt(merged,3227,124).cards[19],0)

    def test_unverified_continuity_does_not_promote_identity(self):
        first=base();first['zones']['board']=zone([unit(track='board-A')]);self.update(first,0)
        second=copy.deepcopy(first);card=second['zones']['board']['cards'][0]
        card['identity']=fact();card['identity_continuity']=fact()
        merged=self.update(second,1)
        self.assertFalse(known(merged['zones']['board']['cards'][0]['identity']))
        self.assertEqual(adapt(merged,3227,124).cards[19],-1)

    def test_conflicting_versions_never_silently_replace(self):
        first=base();self.update(first,0)
        second=copy.deepcopy(first);second['client_version']=confirmed('99.0')
        merged=self.update(second,1)
        self.assertEqual(merged['client_version']['status'],'uncertain')
        self.assertTrue(self.tracker.conflicts)
        self.assertFalse(adapt(merged,3227,124).complete)

    def test_turn_gap_and_regression_detected(self):
        first=base();self.update(first,0)
        second=copy.deepcopy(first);second['fields']['turn']=confirmed(4)
        self.update(second,1)
        self.assertTrue(any(e['kind']=='observation_gap' for e in self.tracker.events))

    def test_gold_changes_do_not_prove_purchase(self):
        first=base();self.update(first,0)
        second=copy.deepcopy(first);second['fields']['gold']=confirmed(0);self.update(second,1)
        self.assertTrue(any(e['kind']=='fact_changed' and e['path']=='fields.gold' for e in self.tracker.events))
        self.assertFalse(any(e['kind']=='possible_purchase' for e in self.tracker.events))

    def test_uncertain_disagreement_is_logged_and_not_encoded(self):
        first=base();self.update(first,0)
        second=copy.deepcopy(first);second['fields']['gold']=fact(7,'uncertain',source='ocr_candidate')
        merged=self.update(second,1)
        self.assertTrue(any(e['kind']=='uncertain_disagreement' for e in self.tracker.events))
        self.assertTrue(np.isnan(adapt(merged,3227,124).features[7]))

    def test_demo_has_uncertain_purchase_play_sale_and_stat_change(self):
        for i,observation in enumerate(demo_observations()): self.update(observation,i)
        kinds={e['kind'] for e in self.tracker.events}
        self.assertTrue({'possible_purchase','possible_play','possible_sale','turn_changed'}<=kinds)
        self.assertTrue(all(e['status']=='uncertain' for e in self.tracker.events if e['kind'].startswith('possible_')))
        self.assertFalse(any(e['kind']=='combat_result' for e in self.tracker.events))

    def test_enemy_start_board_survives_hidden_next_frame(self):
        demo=demo_observations()
        for i,observation in enumerate(demo[:6]): merged=self.update(observation,i)
        encoded=adapt(merged,3227,124)
        self.assertEqual(int(np.isfinite(encoded.features[1708:1925]).sum()),217)
        self.assertTrue((encoded.cards[75:82]>=0).all())
        self.assertEqual(len(self.tracker.opponents),1)

    def test_mid_combat_not_recorded_as_start(self):
        state=base();state['phase']=confirmed('combat');state['combat_stage']=fact()
        state['opponent']=dict(relative_index=confirmed(0),board=zone([unit(track='enemy')]))
        merged=self.update(state,0)
        self.assertEqual(self.tracker.opponents,{})
        self.assertTrue((adapt(merged,3227,124).cards[75:82]<0).all())

    def test_missing_new_combat_start_invalidates_prior_current_memory(self):
        start=demo_observations()[4];self.update(start,0)
        shopping=base();self.update(shopping,1)
        mid=copy.deepcopy(start);mid['opponent']={};mid['combat_stage']=fact()
        merged=self.update(mid,2)
        self.assertTrue((adapt(merged,3227,124).cards[75:82]<0).all())

    def test_timestamps_duplicates_and_session_boundary(self):
        state=base();self.update(state,0)
        with self.assertRaises(ValueError): self.update(state,0)
        with self.assertRaises(ValueError): self.tracker.update(state,'2026-11-01T12:00:01+01:00','0')
        new=copy.deepcopy(state);new['phase']=confirmed('hero_selection')
        with self.assertRaises(ValueError): self.update(new,2)

    def test_duplicate_instance_ids_rejected(self):
        state=base();state['zones']['hand']=zone([unit(),unit()])
        with self.assertRaises(ValueError): self.update(state,0)

    def test_memory_remains_incomplete_without_native_mask(self):
        for i,state in enumerate(demo_observations()): merged=self.update(state,i)
        observation=adapt(merged,3227,124)
        self.assertFalse(observation.complete)
        self.assertIsNone(observation.legal_mask)
        self.assertGreater(np.isnan(observation.features).sum(),1000)

    def test_only_explicit_combat_result_is_remembered_as_historical(self):
        first=base();first['combat_result']=confirmed('loss')
        self.update(first,0)
        second=base();second['fields']['health']=confirmed(10)
        merged=self.update(second,1)
        result=self.tracker.summary()['last_observed_combat_result']
        self.assertEqual(result['value'],'loss')
        self.assertEqual(result['source_frame'],'0')
        self.assertIn('not_assumed_latest',result['scope'])
        self.assertTrue(np.isnan(adapt(merged,3227,124).features[27]))


if __name__=='__main__': unittest.main()

