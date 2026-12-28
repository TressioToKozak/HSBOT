import copy
from unittest.mock import patch
import numpy as np
from hs_observer.client_actions import ClientActionObserver,verify_effect,current_contract
from hs_observer.session_guard import ObservationGuard
from hs_observer.action_execution import ActionTransaction
from tests.test_client_actions import fixture,confirmed


def test_color_candidate_cannot_confirm_accept_without_real_positive_validation():
    observer=ClientActionObserver();image=np.zeros((1080,1920,3),np.uint8)
    image[810:900,891:1046]=(20,160,230)
    with patch('pytesseract.image_to_string',return_value='Akceptuj'):
        observer.accept_button(image);enabled,bbox=observer.accept_button(image)
    assert enabled['value'] is True and enabled['status']=='uncertain'
    assert bbox['status']=='confirmed'  # knowing geometry does not establish legality


def test_counts_alone_and_unknown_id_do_not_confirm_purchase():
    before=fixture();after=copy.deepcopy(before)
    after['fields']['gold']=confirmed(7)
    after['zones']['hand']['count']=confirmed(2);after['zones']['shop']['count']=confirmed(0)
    assert verify_effect(before,after,8)['status']=='unknown'
    bought=copy.deepcopy(before['zones']['shop']['cards'][0]);bought['slot']=confirmed(1)
    after['zones']['hand']['cards'].append(bought);after['zones']['shop']['cards']=[]
    assert verify_effect(before,after,8)['status']=='confirmed'
    bought['identity']=dict(value=None,status='unknown')
    assert verify_effect(before,after,8)['status']=='unknown'


def test_combat_and_other_turn_cannot_fake_purchase_effect():
    before=fixture();after=copy.deepcopy(before);after['phase']=confirmed('combat')
    assert verify_effect(before,after,8)['status']=='unknown'
    before['fields']['turn']=confirmed(5);after['fields']['turn']=confirmed(6);after['phase']=confirmed('shopping')
    assert verify_effect(before,after,8)['status']=='unknown'


def test_executor_does_not_verify_forged_changes_on_identical_pixels():
    before=fixture();geometry={'8':dict(status='confirmed',frame_id='f',pixel_sha256='same',plan=dict(kind='drag'))}
    transaction=ActionTransaction(dict(status='ready',action=8,legality_source='confirmed_visible_constraints'),'f','same',before,geometry,0)
    calls=[];transaction.issue(calls.append,'f','same',1)
    assert transaction.verify(before,2,pixel_hash='same')=='pending_observation'
    assert transaction.verify(before,16,pixel_hash='same')=='unverified_stop'
    assert len(calls)==1


def test_changed_button_eligibility_is_a_meaningful_new_observation():
    state=fixture();state['zones']={};state['controls']['refresh']['enabled']=dict(value=None,status='unknown')
    guard=ObservationGuard()
    waiting=dict(selected=dict(action=0,status='diagnostic_legal_ui_proposal'))
    assert guard.update(state,waiting,'one',0)['new_advisory']
    state['controls']['refresh']['enabled']=confirmed(True)
    active=dict(selected=dict(action=1,status='diagnostic_legal_action'))
    assert guard.update(state,active,'two',1)['new_advisory']


def test_conflicting_cost_is_not_silently_reconfirmed_by_another_reader():
    from hs_observer.live_vision import enrich
    from hs_observer.capture import read_image
    from tests.test_client_actions import ROOT,PROFILE
    image=read_image(ROOT/'vision_data/live_shopping_20261101.png')
    raw=dict(fields=dict(freeze_price=dict(value=1,status='observed')),controls=dict(freeze=dict(enabled=confirmed(True))))
    result=enrich(raw,image,PROFILE,'shopping')
    assert result['fields']['freeze_price']['value'] is None
    assert result['controls']['freeze']['enabled']['value'] is None


def test_hero_phase_does_not_need_exact_reference_pixels():
    from hs_observer.capture import read_image
    from hs_observer.recognition import NumberReader
    from tests.test_client_actions import ROOT
    NumberReader();observer=ClientActionObserver()
    image=read_image(ROOT/'vision_data/diagnostic_hero_selection_20261101.png')
    assert observer.phase(image,None)=='hero_selection'
    assert observer.phase_evidence['four_visible_option_plates']


def test_spell_price_is_read_from_badge_geometry_not_catalog_cost():
    from hs_observer.client_actions import read_spell_price_badge
    from hs_observer.capture import read_image
    from hs_observer.recognition import NumberReader
    from tests.test_client_actions import ROOT
    reader=NumberReader()
    for name in ('0009','0010','0012'):
        image=read_image(ROOT/f'runs/live_samples_20261101_2039/{name}.png')
        result=read_spell_price_badge(image[329:384,1105:1143],reader)
        assert result.get('value')==2
    assert read_spell_price_badge(np.zeros((55,38,3),np.uint8),reader)=={}
