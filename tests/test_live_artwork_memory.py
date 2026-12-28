import copy
import json
from pathlib import Path
import cv2
import numpy as np
import pytest
from hs_observer.live_artwork_memory import LiveArtworkMemory
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import DynamicSlots,shop_positions
from hs_observer.knowledge import reconstruct
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'hs_observer/live_profile.json').read_text())


def image(n):
    return cv2.resize(read_image(ROOT/f'runs/dobota_video_20261103/purchase_play_dense/frame_{n:07d}.png'),(1920,1080))


def crops(n):
    a=image(n)
    return [a[round(y):round(y+h),round(x):round(x+w)] for x,y,w,h in shop_positions(a)['boxes']]


@pytest.fixture(scope='module')
def anchor():
    verifier=HandCardVerifier(ArtworkMatcher(latest_index()))
    row,evidence=verifier.recognize(crops(2656)[0])
    assert row['external_id']=='BG25_001'
    return row,evidence


def memory(anchor):
    row,evidence=anchor;m=LiveArtworkMemory()
    m.begin(2656/30,'video','shopping')
    m.remember(crops(2656)[0],row,evidence,'shop','2656',confirmed=True)
    return m


@pytest.mark.parametrize('frame',[2728,2736,2744])
def test_frozen_current_pixels_supply_new_visual_evidence(anchor,frame):
    m=memory(anchor);m.begin(frame/30,'video','shopping')
    candidate,_=m.match(crops(frame)[0],'shop')
    assert candidate['family_id']=='BG25_001'
    assert candidate['inliers']>=16 and candidate['coverage']>=.12
    assert candidate['reference_frame']=='2656'
    assert 'status' not in candidate  # consumer may only expose an uncertain hypothesis


def test_wrong_card_blank_and_unconfirmed_reference_cannot_recover_identity(anchor):
    m=memory(anchor);m.begin(91,'video','shopping')
    assert m.match(crops(2736)[1],'shop')[0] is None
    assert m.match(np.zeros((190,130,3),np.uint8),'shop')[0] is None
    empty=LiveArtworkMemory();empty.begin(1,'video','shopping')
    empty.remember(crops(2656)[0],*anchor,'shop','x',confirmed=False)
    assert empty.references==[]


@pytest.mark.parametrize('clock,source,phase',[(100,'video','shopping'),(90,'other','shopping'),(90,'video','combat'),(80,'video','shopping')])
def test_expiry_source_phase_and_clock_reset_reference(anchor,clock,source,phase):
    m=memory(anchor);m.begin(clock,source,phase)
    assert m.match(crops(2736)[0],'shop')[0] is None


def test_ambiguous_family_is_not_selected(anchor):
    m=memory(anchor);other=copy.deepcopy(anchor[0]);other['external_id']='AMBIGUOUS_FIXTURE'
    m.remember(crops(2656)[0],other,anchor[1],'shop','fixture_same_visual',confirmed=True)
    m.begin(91,'video','shopping')
    assert m.match(crops(2736)[0],'shop')[0] is None


def test_unverified_special_variant_cannot_seed_visual_memory(anchor):
    m=LiveArtworkMemory();m.begin(1,'video','shopping')
    special=copy.deepcopy(anchor[0]);special['is_timewarped']=True
    m.remember(crops(2656)[0],special,anchor[1],'shop','special',confirmed=True)
    assert m.references==[]


def test_pipeline_candidate_remains_uncertain_and_is_available_to_partial_model():
    from partial_agent.observation import encode,GLOBALS,PHASES,TOKEN_FIELDS
    verifier=HandCardVerifier(ArtworkMatcher(latest_index()));slots=DynamicSlots()
    for frame in (2640,2648,2656,2728,2736,2744):
        raw=dict(fields={},phase=dict(value='shopping',status='observed'),
                 **{a:dict(candidates=[]) for a in ('shop','board','hand')})
        a=image(frame);state,_=slots.update(a,reconstruct(raw),PROFILE)
        state,reports=verifier.update_all(a,state,PROFILE,areas=('shop',),
            frame_context=dict(clock=frame/30,source='video',frame_id=str(frame)))
    card=state['zones']['shop']['cards'][0]
    assert card['family']['value']=='BG25_001' and card['family']['status']=='uncertain'
    assert card['kind']['status']=='uncertain' and card['identity']['value'] is None
    assert card['cost']['value'] is None
    ids,dense=encode(state)
    offset=len(GLOBALS)*3+len(PHASES)+3*(2+3*len(TOKEN_FIELDS))
    assert ids[3]>1 and list(dense[offset:offset+2])==[1.,0.]
    assert verifier.frame_context is None
    # An unmatched current image must withdraw this recognizer's previous candidate.
    blank=np.zeros_like(a)
    cleared,_=verifier.update_all(blank,state,PROFILE,areas=('shop',),
        frame_context=dict(clock=92,source='video',frame_id='blank'))
    assert cleared['zones']['shop']['cards'][0]['family']['value'] is None
