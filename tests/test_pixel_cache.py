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


def test_missing_artwork_catalog_returns_unknown(tmp_path):
    from hs_observer.hand_cards import HandCardVerifier
    verifier=HandCardVerifier(object(),tmp_path)
    assert verifier.recognize(np.zeros((40,30,3),np.uint8))==(None,[])


def test_reference_cache_invalidates_when_fixture_is_replaced(tmp_path):
    import cv2
    from hs_observer.capture import reference_crop
    path=tmp_path/'reference.png'
    for shape,color in [((8,8,3),0),((16,16,3),255)]:
        assert cv2.imwrite(str(path),np.full(shape,color,np.uint8))
        patch=reference_crop(path,[0,0,4,4],[8,8])
        assert patch.min()==patch.max()==color
        assert not patch.flags.writeable
