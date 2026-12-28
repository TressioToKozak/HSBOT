import unittest
import numpy as np
from unittest.mock import patch
from hs_observer.recognition import NumberReader
from hs_observer.observer import strict_match


class RecognitionTests(unittest.TestCase):
    def test_unknown_images_rejected(self):
        black=np.zeros((64,160,3),np.uint8)
        self.assertIsNone(strict_match(black,[('3/3',np.full_like(black,255))])['value'])
        self.assertIsNone(strict_match(black,[('3/3',black),('4/4',black)])['value'])

    def test_matching_reference(self):
        im=np.zeros((64,160,3),np.uint8)
        self.assertEqual(strict_match(im,[('3/3',im)])['value'],'3/3')

    def test_ocr_disagreement_is_unknown(self):
        reader=NumberReader()
        outputs=[dict(text=['30'],conf=[95]),dict(text=['80'],conf=[95])]*2
        with patch('hs_observer.recognition.pytesseract.image_to_data',side_effect=outputs):
            self.assertIsNone(reader.read(np.zeros((40,40,3),np.uint8))['value'])


if __name__ == '__main__': unittest.main()
