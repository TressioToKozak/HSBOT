from pathlib import Path
import cv2
import numpy as np
import pytest
from audit_shop_hand_board import family_transfers
from hs_observer.card_preview import floating_boxes,inspect_floating_cards,inspect_previews,preview_boxes
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import DynamicSlots
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.knowledge import reconstruct
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parents[1]
VIDEO=ROOT/'runs/dobota_video_20261103/first_turn'


@pytest.fixture(scope='module')
def verifier():
    return HandCardVerifier(ArtworkMatcher(latest_index()))


@pytest.mark.parametrize('second,name',[(89,'Tavern Coin'),(92,'Risen Rider'),(93,'Risen Rider')])
def test_real_video_preview_is_not_assigned_to_hand(second,name,verifier):
    image=read_image(VIDEO/f'frame_{second*30:07d}.png')
    previews=inspect_previews(image,verifier)
    assert [p['name'] for p in previews]==[name]
    assert all(p['slot'] is None and p['origin_zone'] is None and not p['executable'] for p in previews)
    assert all(p['status']=='uncertain' and p['exact_variant'] is None for p in previews)
    assert inspect_previews(image,verifier,boxes=preview_boxes(image)) == previews


def test_empty_candidate_lists_do_not_run_artwork_matching():
    from unittest.mock import Mock
    verifier = Mock()
    image = np.zeros((1080,1920,3),dtype=np.uint8)
    assert inspect_previews(image,verifier,boxes=preview_boxes(image)) == []
    assert inspect_floating_cards(image,verifier,boxes=floating_boxes(image)) == []
    verifier.recognize.assert_not_called()


@pytest.mark.parametrize('second',[88,96,100])
def test_controls_and_small_cards_are_not_previews(second,verifier):
    assert inspect_previews(read_image(VIDEO/f'frame_{second*30:07d}.png'),verifier)==[]


def test_preview_breaks_geometry_streak_without_erasing_prior_memory():
    from tests.test_purchase_play_audit import PROFILE
    image=read_image(ROOT/'runs/first_match/20261102_121037_d8c9ef82/frame_00088.png')
    raw=dict(fields={},phase=dict(value='shopping',status='observed'),**{a:dict(candidates=[]) for a in ('shop','hand','board')})
    state=reconstruct(raw);tracker=DynamicSlots()
    tracker.update(image,state,PROFILE)
    good,_=tracker.update(image,state,PROFILE)
    assert good['zones']['hand']['count']['value']==1
    hidden,report=tracker.update(image,good,PROFILE,occlusions=[[700,550,350,530]])
    assert hidden['zones']['hand']['count']['value'] is None
    assert not hidden['zones']['hand']['geometry_candidate']['complete']
    assert 'podglad' in report['areas']['hand']['reason']
    next_frame,_=tracker.update(image,state,PROFILE)
    assert next_frame['zones']['hand']['count']['value'] is None


def test_relative_video_time_never_mixes_recordings_or_guesses_utc():
    def f(seconds,shop,hand):
        return dict(phase='shopping',video_source='recording_A',video_seconds=seconds,
            zones={a:dict(geometry_complete=True,cards=[dict(family_id=x) for x in cards])
                   for a,cards in [('shop',shop),('hand',hand),('board',[])]})
    a,b=f(92,['CARD'],[]),f(93,[],['CARD'])
    assert family_transfers(a,b)[0]['kind']=='purchase_candidate'
    assert 'timestamp' not in a
    b['video_source']='recording_B'
    assert family_transfers(a,b)==[]
    b['video_source']='recording_A';b['video_seconds']=float('nan')
    assert family_transfers(a,b)==[]
    b['video_seconds']=91
    assert family_transfers(a,b)==[]


def test_solid_purple_background_is_not_card_geometry():
    assert preview_boxes(np.zeros((1080,1920,3),dtype=np.uint8))==[]


def test_spell_animation_glow_cannot_promote_small_shop_card_to_preview(verifier):
    image=read_image(ROOT/'runs/dobota_video_20261103/purchase_play_dense/frame_0002656.png')
    # A spell's glow encloses a small Cyclone in the shop; that is not an enlarged card.
    assert all(p['name']!='Crackling Cyclone' for p in inspect_previews(image,verifier))
