from pathlib import Path
import cv2
import numpy as np
import pytest
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import shop_positions
from hs_observer.hand_cards import HandCardVerifier
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def verifier():return HandCardVerifier(ArtworkMatcher(latest_index()))


def crop(frame):
    image=cv2.resize(read_image(ROOT/f'runs/dobota_video_20261103/purchase_play_dense/frame_{frame:07d}.png'),(1920,1080))
    x,y,w,h=map(round,shop_positions(image)['boxes'][0])
    return image[y:y+h,x:x+w]


def family_id(verifier,family):
    return next(i for i,row in verifier.rows.items() if row['external_id']==family)


def test_seed_is_retrieval_hint_not_identity_override(verifier):
    wrong=family_id(verifier,'BGS_034')
    row,_=verifier.recognize(crop(2640),candidate_ids=[wrong])
    assert row['external_id']=='BG25_001'


def test_frozen_card_cannot_be_confirmed_only_from_previous_identity(verifier):
    rider=family_id(verifier,'BG25_001')
    row,evidence=verifier.recognize(crop(2736),candidate_ids=[rider])
    assert row is None
    assert any(e['hsbg_id']==rider for e in evidence)


def test_blank_current_pixels_invalidate_even_correct_seed(verifier):
    rider=family_id(verifier,'BG25_001')
    row,_=verifier.recognize(np.zeros((190,130,3),np.uint8),candidate_ids=[rider])
    assert row is None
