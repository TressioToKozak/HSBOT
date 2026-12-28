import unittest
import numpy as np
from hs_observer.capture import crop_region, read_image


class CaptureTests(unittest.TestCase):
    def test_scaled_crop(self):
        self.assertEqual(crop_region(np.zeros((540,960,3), np.uint8), (100,100,80,40)).shape, (20,40,3))

    def test_invalid_geometry_rejected(self):
        for frame, rect in [(np.zeros((100,100,3)), (0,0,10,10)),
                            (np.zeros((1080,1920,3)), (1910,0,30,10))]:
            with self.assertRaises(ValueError): crop_region(frame, rect)

    def test_saved_screen(self):
        self.assertEqual(read_image('vision_data/hearthstone_screen.png').shape, (1080,1920,3))


if __name__ == '__main__': unittest.main()
