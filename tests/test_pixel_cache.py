import numpy as np
import pytest

from hs_observer.pixel_cache import PixelCache


def test_exact_pixels_and_options_are_required_and_results_are_isolated():
    cache = PixelCache(capacity=2)
    image = np.zeros((4, 4), dtype=np.uint8)
    initial = cache.read(image, ('ocr', 7), lambda: {'evidence': [1]})
    initial['evidence'].append(2)
    assert cache.read(image.copy(), ('ocr', 7), lambda: None) == {'evidence': [1]}
    assert cache.read(image, ('ocr', 8), lambda: {'value': 8}) == {'value': 8}
    image[0, 0] = 1
    assert cache.read(image, ('ocr', 7), lambda: {'value': None}) == {'value': None}
    assert cache.stats() == {'hits': 1, 'misses': 3, 'entries': 2}


def test_transient_failure_is_not_reused():
    cache = PixelCache()
    image = np.zeros((1, 1), dtype=np.uint8)

    def timeout():
        raise RuntimeError('OCR timeout')

    with pytest.raises(RuntimeError):
        cache.read(image, (), timeout)
    assert cache.read(image, (), lambda: 'new reading') == 'new reading'
