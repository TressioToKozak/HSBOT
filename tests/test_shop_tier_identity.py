import copy
import json
from pathlib import Path
import cv2
import pytest
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import DynamicSlots,shop_positions
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.knowledge import fact,reconstruct
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'hs_observer/live_profile.json').read_text())


def image(frame):
    return cv2.resize(read_image(ROOT/f'runs/dobota_video_20261103/purchase_play_dense/frame_{frame:07d}.png'),(1920,1080))


def crop(frame,slot):
    a=image(frame);x,y,w,h=map(round,shop_positions(a)['boxes'][slot])
    return a[y:y+h,x:x+w]


@pytest.fixture(scope='module')
def verifier():return HandCardVerifier(ArtworkMatcher(latest_index()))


@pytest.mark.parametrize('frame,slot',[(2648,1),(2736,1),(2736,2)])
def test_visible_tier_disambiguates_similar_artwork(verifier,frame,slot):
    row,evidence=verifier.recognize(crop(frame,slot),observed_tier=fact(1,'confirmed',source='explicit_current_tier_fixture'))
    assert row['external_id']=='BGS_119'
    assert evidence[0]['observed_tier']==evidence[0]['catalog_tier']==1
    assert evidence[0]['inliers']>=12


def test_uncertain_or_remembered_tier_is_not_used_as_filter(verifier):
    for reading in [fact(1,'uncertain'),dict(fact(1,'confirmed'),retained_from_memory=True)]:
        _,evidence=verifier.recognize(crop(2648,1),observed_tier=reading)
        assert evidence and all(e['observed_tier'] is None for e in evidence)


def sequence():
    verifier=HandCardVerifier(ArtworkMatcher(latest_index()));geometry=DynamicSlots()
    for frame in (2640,2648,2656):
        raw=dict(fields={},phase=dict(value='shopping',status='observed'),**{a:dict(candidates=[]) for a in ('shop','hand','board')})
        a=image(frame);state,_=geometry.update(a,reconstruct(raw),PROFILE)
        state,reports=verifier.update_all(a,state,PROFILE,areas=('shop',),frame_context=dict(clock=frame/30,source='video',frame_id=str(frame)))
    return verifier,state


def test_pipeline_reads_current_stars_instead_of_copying_catalog_tier():
    _,state=sequence()
    cards=state['zones']['shop']['cards']
    assert len(cards)==3
    assert all(c['tier']['value']==1 and c['tier']['status']=='confirmed' for c in cards)
    assert all(c['tier']['source']=='current_shop_tier' for c in cards)
    assert all(c.get('family',{}).get('value')!='BG34_Giant_012' for c in cards)
    assert all(c['identity']['value'] is None for c in cards)
    assert all(c['cost']['value'] is None for c in cards)


def test_occluded_current_badge_withdraws_tier_confirmation():
    verifier,state=sequence();a=image(2656)
    x,y,w,h=map(round,shop_positions(a)['boxes'][1]);center=round(x+w/2)
    a[298:350,center-22:center+22]=0
    result,_=verifier.update_all(a,state,PROFILE,areas=('shop',),frame_context=dict(clock=89,source='video',frame_id='occluded'))
    assert result['zones']['shop']['cards'][1]['tier']['value'] is None


def test_source_change_requires_new_confirmation():
    verifier,state=sequence()
    result,_=verifier.update_all(image(2656),state,PROFILE,areas=('shop',),frame_context=dict(clock=90,source='another_recording',frame_id='new'))
    assert all(c['tier']['status']=='uncertain' for c in result['zones']['shop']['cards'])
    assert all(c.get('family',{}).get('status')!='confirmed' for c in result['zones']['shop']['cards'])


def test_independent_live_crop_with_four_stars_keeps_its_family(verifier):
    a=cv2.resize(read_image(ROOT/'runs/first_match/20261102_121037_d8c9ef82/frame_00088.png'),(1920,1080))
    x,y,w,h=map(round,shop_positions(a)['boxes'][0])
    row,_=verifier.recognize(a[y:y+h,x:x+w],observed_tier=fact(4,'confirmed',source='explicit_current_tier_fixture'))
    assert row['name']=='Headhunter Gryphon' and row['tier']==4


def test_shop_star_geometry_reads_one_two_and_four_without_catalog():
    from hs_observer.shop_tier import read_shop_tier
    a=cv2.resize(read_image(ROOT/'runs/first_match/20261102_121037_d8c9ef82/frame_00088.png'),(1920,1080))
    boxes=shop_positions(a)['boxes']
    for slot,expected in [(0,4),(1,1),(5,2)]:
        x,y,w,h=boxes[slot]
        assert read_shop_tier(a,[round(x+w/2)-22,round(y)-6,44,52])['value']==expected


@pytest.mark.parametrize('keep',[0,2])
def test_one_remaining_star_of_four_is_not_tier_one(keep):
    from hs_observer.shop_tier import read_shop_tier
    from hs_observer.live_vision import tier_reading
    a=cv2.resize(read_image(ROOT/'runs/first_match/20261102_121037_d8c9ef82/frame_00088.png'),(1920,1080))
    x,y,w,h=shop_positions(a)['boxes'][0];left,top=round(x+w/2)-22,round(y)-6
    patch=cv2.resize(a[top:top+52,left:left+44],(53,53));masked=patch*0
    mask=cv2.inRange(cv2.cvtColor(patch,cv2.COLOR_BGR2HSV),(18,120,145),(38,255,255))
    stars=[s for s in cv2.connectedComponentsWithStats(mask)[2][1:] if 7<=s[2]<=21 and 7<=s[3]<=21 and 35<=s[4]<=180]
    kx,ky,kw,kh,_=map(int,stars[keep]);masked[ky-2:ky+kh+2,kx-2:kx+kw+2]=patch[ky-2:ky+kh+2,kx-2:kx+kw+2]
    a[top:top+52,left:left+44]=cv2.resize(masked,(44,52),interpolation=cv2.INTER_NEAREST)
    assert tier_reading(a,dict(reference_size=[1920,1080],regions=dict(tavern=[left,top,44,52])))['value']==1
    assert read_shop_tier(a,[left,top,44,52])['value'] is None
