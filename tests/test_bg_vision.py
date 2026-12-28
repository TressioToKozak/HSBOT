import unittest
import numpy as np
from hsbg_catalog.core import DEFAULT_STORE
from hsbg_catalog.vision import ArtworkMatcher,latest_index
from hs_observer.capture import read_image


@unittest.skipUnless(latest_index() is not None,'Requires downloaded BG artwork index')
class BGArtworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher=ArtworkMatcher(latest_index())
        cls.shop=read_image('vision_data/shop.png')

    def test_real_screenshot_families(self):
        # Compared visually against the actual source renders. This is a regression
        # screenshot, not a representative benchmark or a gold/normal classifier.
        for x,card_id in [(268,113346),(548,113346),(688,103791)]:
            with self.subTest(x=x):
                reading=self.matcher.identify(self.shop[40:230,x:x+130])
                self.assertEqual(reading['hsbg_id'],card_id)
                self.assertEqual(reading['status'],'candidate')
                self.assertIsNone(reading['variant'])
                self.assertIsNone(reading['card_id'])

    def test_geomancer_family_not_promoted_to_verified_card(self):
        result=self.matcher.identify(self.shop[40:230,408:538])
        self.assertEqual(result['status'],'candidate')
        self.assertEqual(result['hsbg_id'],70143)
        self.assertIsNone(result['card_id'])
        self.assertIsNone(result['variant'])

    def test_noncard_and_blank_remain_unknown(self):
        images=[np.zeros((190,130,3),np.uint8),read_image('vision_data/gold.png'),read_image('vision_data/health.png')]
        for image in images:
            self.assertEqual(self.matcher.identify(image)['status'],'unknown')


if __name__=='__main__': unittest.main()
