from pathlib import Path
import cv2
import pytest
from hs_observer.card_motion import CardMotionMemory
from hs_observer.card_preview import inspect_floating_cards
from hs_observer.capture import read_image
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.recognition import NumberReader
from hs_observer.scene_reader import SceneReader
from hs_observer.choice_slots import choice_slots
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parents[1]


def sight(area,family='CARD'):
    return dict(area=area,family_id=family,bbox=[100,100,80,90],status='uncertain')


def test_family_path_does_not_establish_hand_index_or_executed_action():
    memory=CardMotionMemory()
    memory.update([sight('shop')],1,'video','shopping')
    motion=memory.update([sight('floating')],1.5,'video','shopping')
    assert len(motion['links'])==1
    link=motion['links'][0]
    assert link['hand_slot'] is None and link['action'] is None and link['physical_instance'] is None
    assert not link['executable'] and link['status']=='uncertain'
    memory.update([sight('preview')],2,'video','shopping')
    end=memory.update([sight('board')],2.5,'video','shopping')
    assert end['links'][0]['before']['area']=='preview'


@pytest.mark.parametrize('clock,source,phase',[(0,'video','shopping'),(10,'video','shopping'),
    (1.5,'other','shopping'),(1.5,'video','combat'),(float('nan'),'video','shopping')])
def test_memory_rejects_gaps_reverse_time_new_sources_and_combat(clock,source,phase):
    memory=CardMotionMemory();memory.update([sight('shop')],1,'video','shopping')
    assert memory.update([sight('floating')],clock,source,phase)['links']==[]


def test_same_family_duplicates_never_become_instance_confirmation():
    memory=CardMotionMemory()
    memory.update([sight('shop'),sight('hand')],1,'video','shopping')
    result=memory.update([sight('floating')],1.5,'video','shopping')
    assert result['links'][0]['before'] is None and result['links'][0]['ambiguous']
    assert all(link['physical_instance'] is None and link['hand_slot'] is None for link in result['links'])


@pytest.fixture(scope='module')
def verifier():
    return HandCardVerifier(ArtworkMatcher(latest_index()))


@pytest.mark.parametrize('frame',[2784,2792,2816,2824])
def test_real_dragged_rider_is_outside_slots(frame,verifier):
    image=read_image(ROOT/f'runs/dobota_video_20261103/purchase_play_dense/frame_{frame:07d}.png')
    cards=inspect_floating_cards(image,verifier)
    assert any(c['family_id']=='BG25_001' for c in cards)
    assert all(c['slot'] is None and c['origin_zone'] is None and not c['executable'] for c in cards)
    assert all(c['bbox'][2]>0 and c['bbox'][3]>0 for c in cards)


@pytest.mark.parametrize('frame',[2880,2896,2904])
def test_resting_board_card_does_not_become_dragged_card(verifier,frame):
    image=read_image(ROOT/f'runs/dobota_video_20261103/purchase_play_dense/frame_{frame:07d}.png')
    assert inspect_floating_cards(image,verifier)==[]


@pytest.mark.parametrize('frame',[5,6,15,32])
def test_new_duos_shop_artwork_does_not_become_floating_card(verifier,frame):
    image=read_image(ROOT/f'runs/live_log_20261104_3d904697/20261104_122312_df881a2b/frame_{frame:05d}.png')
    assert inspect_floating_cards(image,verifier)==[]


def test_coins_cannot_hide_choice_behind_regular_shopping():
    NumberReader()
    image=read_image(ROOT/'runs/dobota_video_20261103/later_turn/frame_0005730.png')
    result=SceneReader().read(image)
    assert result['value']=='selection',result
    assert len(choice_slots(image))==3
    # Without the title, geometry alone must not authorize a choice or shopping.
    hidden=cv2.resize(image,(1920,1080));hidden[100:210,680:1250]=0
    assert SceneReader().read(hidden)['value'] is None


def test_real_consecutive_choices_tolerate_glow_without_inventing_identity():
    from hs_observer.client_actions import ClientActionObserver,current_contract
    from hs_observer.knowledge import fact
    observer=ClientActionObserver();state=dict(phase=fact('selection','confirmed'),zones={})
    for frame in (5724,5732):
        image=read_image(ROOT/f'runs/dobota_video_20261103/choice_motion/frame_{frame:07d}.png')
        state,report=observer.update(image,state,{})
    assert report['confirmed_types']==['choose_card']
    assert all(current_contract(state,i)['status']=='confirmed' for i in (30,31,32))
    assert all(c['identity']['value'] is None for c in state['zones']['choice']['cards'])


def test_unassigned_card_blocks_active_moves_but_not_waiting():
    from tests.test_client_actions import fixture
    from hs_observer.client_actions import current_contract
    state=fixture();state['transient_card_candidates']=[sight('floating')]
    for action in (1,2,3,8,16,46):
        assert current_contract(state,action)['status']=='unknown'
        assert 'Karta poza slotami' in current_contract(state,action)['reason']
    assert current_contract(state,0)['status']=='confirmed'


def test_drag_outside_hand_does_not_prove_empty_hand():
    from tests.test_purchase_play_audit import PROFILE
    from hs_observer.dynamic_slots import DynamicSlots
    from hs_observer.knowledge import reconstruct
    image=read_image(ROOT/'runs/first_match/20261102_121037_d8c9ef82/frame_00088.png')
    state=reconstruct(dict(fields={},phase=dict(value='shopping',status='observed'),
                          **{a:dict(candidates=[]) for a in ('shop','hand','board')}))
    detector=DynamicSlots();detector.update(image,state,PROFILE)
    result,_=detector.update(image,state,PROFILE,unassigned_cards=True)
    assert result['zones']['hand']['count']['value'] is None
    assert result['zones']['hand']['geometry_candidate']['complete'] is False
