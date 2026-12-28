import unittest
import numpy as np
from hs_observer.adapter import adapt, PartialObservation
from hs_observer.policy import Recommender


class AdapterTests(unittest.TestCase):
    def test_unknown_is_not_zero_or_empty(self):
        o=adapt({'fields':{},'phase':{'value':None}},3227,124)
        self.assertTrue(np.isnan(o.features).all())
        self.assertTrue((o.cards==-1).all())
        self.assertFalse(o.complete)
        # No weights are needed to verify that missing state blocks before inference.
        r=Recommender.__new__(Recommender)
        self.assertEqual(r.recommend(o)['status'],'blocked')

    def test_global_offsets_and_candidate_exclusion(self):
        s={'fields':{'gold':{'value':[3,3],'status':'observed'},
                     'armor':{'value':16,'status':'observed'},
                     'health':{'value':30,'status':'observed'},
                     'tavern':{'value':1,'status':'candidate'}},'phase':{'value':None}}
        o=adapt(s,3227,124)
        self.assertAlmostEqual(o.features[7],.3)
        self.assertAlmostEqual(o.features[5],.75)
        self.assertAlmostEqual(o.features[6],.8)
        self.assertTrue(np.isnan(o.features[10]))

    def test_empty_mask_blocks(self):
        o=PartialObservation(np.ones(3227,np.float32),np.zeros(124,np.int64),np.zeros(245,bool))
        self.assertFalse(o.complete)

    def test_schema_change_rejected(self):
        with self.assertRaises(ValueError): adapt({},3228,124)


if __name__=='__main__': unittest.main()
