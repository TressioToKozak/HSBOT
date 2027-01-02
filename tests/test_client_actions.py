import copy
import json
from pathlib import Path
import numpy as np
import pytest
import torch
from hs_observer.client_actions import ClientActionObserver,contracts,current_contract,verify_effect,verify_hero_accept
from hs_observer.knowledge import fact
from hs_observer.capture import read_image
from hs_observer.recognition import NumberReader
from hs_observer.diagnostic_execution import Calibration,slot_geometry,preview
from partial_agent.proposals import rank_actions

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'hs_observer/live_profile.json').read_text())


def confirmed(v):return fact(v,'confirmed',source='offline_contract_fixture')


def fixture():
    def card():return dict(slot=confirmed(0),present=confirmed(True),kind=confirmed('minion'),
        identity=confirmed('BGS_034'),cost=confirmed(3),locked=confirmed(0),unplayable=confirmed(False),
        bbox=[400,20,130,120],interaction={k:confirmed(v) for k,v in
            dict(buy_enabled=True,sell_enabled=True,play_enabled=True,requires_target=False).items()})
    return dict(client_evidence_frame='explicit_fixture',phase=confirmed('shopping'),hero={},rules={},
        client_ui=dict(unobstructed=confirmed(True)),client_version=fact(),
        fields={k:confirmed(v) for k,v in dict(gold=10,refresh_price=1,upgrade_price=5,freeze_price=0,tavern=3,frozen=False).items()},
        controls={name:dict(enabled=confirmed(True)) for name in ('refresh','freeze','upgrade')},
        zones={area:dict(count=confirmed(1),complete=confirmed(True),cards=[card()]) for area in ('shop','board','hand')})


@pytest.mark.parametrize('action',[1,2,3,8,16,46,47])
def test_independent_positive_contracts_on_explicit_fixtures(action):
    result=current_contract(fixture(),action)
    assert result['status']=='confirmed'
    assert not result['executable']


@pytest.mark.parametrize('action',[1,3,8])
def test_insufficient_gold_cannot_become_confirmed(action):
    state=fixture();state['fields']['gold']=confirmed(0)
    assert current_contract(state,action)['status']=='unknown'


def test_no_blue_outline_or_default_zero_as_rule_proof():
    state=fixture();state['zones']['board']['cards'][0]['interaction']={}
    assert current_contract(state,16)['status']=='unknown'
    state['fields']['refresh_price']=fact()
    assert current_contract(state,1)['status']=='unknown'
    state.pop('client_evidence_frame')
    assert current_contract(state,46) is None


def test_full_board_targeting_and_lock_each_block_play():
    for key,v in [('board',7),('locked',1),('requires_target',True),('unplayable',True)]:
        state=fixture();card=state['zones']['hand']['cards'][0]
        if key=='board':state['zones']['board']['count']=confirmed(v)
        elif key=='requires_target':card['interaction'][key]=confirmed(v)
        else:card[key]=confirmed(v)
        assert current_contract(state,46)['status']=='unknown'


def test_current_ui_contract_does_not_require_invented_native_flags_or_version():
    state=fixture();logits=torch.zeros(245);logits[1]=10
    selected=rank_actions(logits,state,{})['selected']
    assert selected['action']==1 and selected['scope']=='confirmed_client_ui_contract'
    assert not selected['executable']
    # Without actual button proof, high model score cannot create legality.
    state['controls']['refresh']['enabled']=fact()
    assert rank_actions(logits,state,{})['selected']['action']!=1


def test_real_hero_options_mapping_and_no_false_commit():
    NumberReader();observer=ClientActionObserver()
    state=dict(phase=confirmed('hero_selection'))
    image=read_image(ROOT/'vision_data/diagnostic_hero_selection_20261101.png')
    observer.update(image,state,PROFILE)
    result,report=observer.update(read_image(ROOT/'runs/hero_diagnostic_1793561609585/selection.png'),state,PROFILE)
    options=result['hero_selection']['options']
    assert [o['available']['value'] for o in options]==[False,True,True,False]
    assert [r['action'] for r in report['actions'] if r['name']=='select_hero']==[30,31]
    assert current_contract(result,30)['target']['physical_slot']==1
    assert current_contract(result,31)['target']['physical_slot']==2
    target=preview(result,PROFILE,Calibration(image.shape,PROFILE),[],31)
    assert target['status']=='mapped' and target['target']['client_pixels']==[1150.0,500.0]
    assert result['hero_selection']['accept_enabled']['status']=='confirmed'
    assert result['hero_selection']['accept_enabled']['value'] is False
    assert result['hero_selection']['accept_bbox']['status']=='confirmed'
    from hs_observer.live_execution import hero_option_plan, select_plan
    from hs_observer.knowledge import reconstruct
    state = reconstruct(dict(fields={},phase=dict(value='hero_selection',status='observed'),
                         **{area:dict(candidates=[]) for area in ('shop','board','hand')}))
    state.update(result)
    logits = torch.zeros(245)
    logits[31] = 10
    annotated = copy.deepcopy(state)
    for option in annotated['hero_selection']['options']:
        option['name']['observed_at']='test-timestamp'
        option['identity']['source_frame']='f1'
    selection = rank_actions(logits, annotated, {})
    meta = dict(window=dict(id=42),screenshot=dict(width=1920,height=1080,originX=0,originY=0))
    token = state['client_evidence_frame']
    r = dict(current_observation=state,move_report=dict(selection=selection),
             capture_metadata=meta,live_frame=True)
    plan = hero_option_plan(r,'f1',token,meta,PROFILE,image.shape)
    assert plan['status']=='planned',plan
    r['hero_option_plan']=plan
    assert select_plan(r,'f1',token,42,current_contract)['command']['point']==dict(x=1150,y=500)
    assert select_plan(r,'f1','old',42,current_contract) is None
    assert select_plan(r,'f1',token,43,current_contract) is None
    plan['target']['plan']['point']['x']=1
    assert select_plan(r,'f1',token,42,current_contract) is None
    state['hero_selection']['accept_enabled']=fact()
    assert hero_option_plan(r,'f1',token,meta,PROFILE,image.shape)['status']=='blocked'

    assert verify_hero_accept(result,dict(phase=confirmed('shopping')))['status']=='unknown'
    _,occluded=observer.update(np.zeros_like(image),state,PROFILE)
    assert 'select_hero' not in occluded['confirmed_types']
    assert all(o['available']['status']=='unknown' for o in occluded['hero_selection']['options'])


def test_accept_verification_requires_actual_selected_identity_on_both_sides():
    before=dict(hero_selection=dict(selected_option=confirmed(2),options=[dict(physical_slot=2,identity=confirmed('HERO_FIXTURE'))]))
    after=dict(phase=confirmed('shopping'),hero=dict(identity=confirmed('HERO_FIXTURE')))
    assert verify_hero_accept(before,after)['status']=='confirmed'
    after['hero']['identity']=fact()
    assert verify_hero_accept(before,after)['status']=='unknown'


def test_real_offered_portrait_is_confirmed_in_later_player_hud():
    NumberReader();observer=ClientActionObserver()
    hero=dict(phase=confirmed('hero_selection'))
    image=read_image(ROOT/'vision_data/diagnostic_hero_selection_20261101.png')
    observer.update(image,hero,PROFILE);observer.update(image,hero,PROFILE)
    shopping=dict(phase=confirmed('shopping'),fields={})
    observer.update(read_image(ROOT/'vision_data/live_shopping_20261101.png'),shopping,PROFILE)
    _,report=observer.update(read_image(ROOT/'vision_data/live_shopping_t4_20261101.png'),shopping,PROFILE)
    proof=report['hero_choice_verification']
    assert proof['status']=='confirmed' and proof['physical_slot']==2
    assert proof['evidence'][0]['inliers']>=12
    assert not proof['accept_input_verified']
    assert not proof['exact_card_id_verified']


@pytest.mark.parametrize('action',[8,16,46,1,2,3,0])
def test_individual_effects_and_missing_observations(action):
    before=fixture();after=copy.deepcopy(before)
    if action==8:
        after['fields']['gold']=confirmed(7)
        after['zones']['hand']['count']=confirmed(2);after['zones']['shop']['count']=confirmed(0)
        bought=copy.deepcopy(before['zones']['shop']['cards'][0]);bought['slot']=confirmed(1)
        after['zones']['hand']['cards'].append(bought);after['zones']['shop']['cards']=[]
    elif action==16:
        after['fields']['gold']=confirmed(11);after['zones']['board']['count']=confirmed(0)
        after['zones']['board']['cards']=[]
    elif action==46:
        after['zones']['hand']['count']=confirmed(0);after['zones']['board']['count']=confirmed(2)
        played=copy.deepcopy(before['zones']['hand']['cards'][0]);played['slot']=confirmed(1)
        after['zones']['board']['cards'].append(played);after['zones']['hand']['cards']=[]
    elif action==1:
        after['fields']['gold']=confirmed(9);after['zones']['shop']['cards'][0]['identity']=confirmed('OTHER_FIXTURE')
    elif action==2:after['fields']['frozen']=confirmed(True)
    elif action==3:
        after['fields']['gold']=confirmed(5);after['fields']['tavern']=confirmed(4)
    elif action==0:after['phase']=confirmed('combat')
    assert verify_effect(before,after,action)['status']=='confirmed'
    assert verify_effect(before,dict(zones={},fields={}),action)['status']=='unknown'


def test_refresh_effect_not_generic_animation():
    before=fixture();after=copy.deepcopy(before)
    assert verify_effect(before,after,1)['status']=='unknown'
    after['fields']['gold']=confirmed(9)
    after['zones']['shop']['cards'][0]['identity']=confirmed('OTHER_FIXTURE')
    assert verify_effect(before,after,1)['status']=='confirmed'


@pytest.mark.parametrize('action',[8,16,46,1,2,3])
def test_geometry_maps_all_basic_client_contracts(action):
    state=fixture();slots=slot_geometry(state,PROFILE,Calibration((1080,1920,3),PROFILE))
    result=preview(state,PROFILE,Calibration((1080,1920,3),PROFILE),slots,action)
    assert result['status']=='mapped',result
    assert result['plan']['kind'] in ('click','drag')


def test_real_positive_gold_frame_refresh_contract():
    observer=ClientActionObserver(NumberReader())
    image=read_image(ROOT/'vision_data/hearthstone_screen.png')
    assert observer.phase(image,None)=='shopping'
    state=dict(phase=confirmed('shopping'),fields=dict(gold=confirmed([3,3])),zones={},controls={})
    observer.update(image,state,PROFILE)
    result,report=observer.update(image,state,PROFILE)
    assert current_contract(result,1)['status']=='confirmed'
    assert result['fields']['refresh_price']['value']==1
    assert current_contract(result,3)['status']=='unknown'  # cost 5 > 3
    logits=torch.zeros(245);logits[1]=10
    assert rank_actions(logits,result,{})['selected']['action']==1


def test_complete_fixture_flow_hero_buy_play_sell_refresh_upgrade_freeze_combat_end():
    """Observed fixture transitions, not fabricated measurements from real pixels."""
    state=fixture()
    template=copy.deepcopy(state['zones']['shop']['cards'][0])
    def zone(cards):
        for i,card in enumerate(cards):card['slot']=confirmed(i)
        return dict(count=confirmed(len(cards)),complete=confirmed(True),cards=cards)
    def choose(state,action):
        scores=torch.zeros(245);scores[52]=100;scores[action]=90
        selection=rank_actions(scores,state,{})['selected']
        assert selection is not None and selection['action']==action
        assert not selection['executable']
    hero=dict(phase=confirmed('hero_selection'),client_evidence_frame='hero_fixture',
        hero_selection=dict(complete=confirmed(True),selected_option=confirmed(1),options=[
            dict(available=confirmed(True),physical_slot=1,bbox=[666,320,280,360],identity=confirmed('HERO_FIXTURE'))]))
    choose(hero,30)
    state['hero']=dict(identity=confirmed('HERO_FIXTURE'))
    assert verify_hero_accept(hero,state)['status']=='confirmed'
    state['zones']['board']=zone([]);state['zones']['hand']=zone([])
    second=copy.deepcopy(template);second['identity']=confirmed('OTHER_FIXTURE')
    state['zones']['shop']=zone([copy.deepcopy(template),second])
    actions=[]
    for action in (8,46,16,1,3,2,0):
        if action==2:
            state['controls']['refresh']['enabled']=confirmed(False)
            state['controls']['upgrade']['enabled']=confirmed(False)
        if action==0:state['controls']['freeze']['enabled']=confirmed(False)
        choose(state,action)
        after=copy.deepcopy(state);after['client_evidence_frame']='fixture_after_'+str(action)
        if action==8:
            bought=after['zones']['shop']['cards'][0]
            after['zones']['hand']=zone([bought]);after['zones']['shop']=zone(after['zones']['shop']['cards'][1:])
            after['fields']['gold']=confirmed(7)
        elif action==46:
            after['zones']['board']=zone(after['zones']['hand']['cards']);after['zones']['hand']=zone([])
        elif action==16:
            after['zones']['board']=zone([]);after['fields']['gold']=confirmed(8)
        elif action==1:
            after['fields']['gold']=confirmed(7);after['zones']['shop']['cards'][0]['identity']=confirmed('REFRESHED_FIXTURE')
        elif action==3:
            after['fields']['gold']=confirmed(2);after['fields']['tavern']=confirmed(4)
        elif action==2:after['fields']['frozen']=confirmed(True)
        elif action==0:after['phase']=confirmed('combat')
        assert verify_effect(state,after,action)['status']=='confirmed'
        actions.append(action);state=after
    assert rank_actions(torch.zeros(245),state,{})['selected']['name']=='ObserveCombat'
    state['phase']=confirmed('shopping');state['fields']['gold']=confirmed(3)
    state['controls']['refresh']['enabled']=confirmed(True)
    choose(state,1)  # next turn remains usable
    state['phase']=confirmed('game_over')
    assert rank_actions(torch.zeros(245),state,{})['status']=='complete'
    assert actions==[8,46,16,1,3,2,0]


def test_frost_requires_distinct_clear_frames():
    from hs_observer.dynamic_slots import DynamicSlots
    from hs_observer.knowledge import reconstruct
    reader, slots = ClientActionObserver(), DynamicSlots()
    def observe(name, covered=False):
        frame = read_image(ROOT/('vision_data/live_'+name+'_20261101.png'))
        state = reconstruct(dict(fields={},phase=dict(value='shopping',status='observed'),
            **{area:dict(candidates=[]) for area in ('shop','board','hand')}))
        state,_ = slots.update(frame,state,PROFILE)
        if covered:state['shop_overlay_candidates']=[[500,340,240,300]]
        state,_ = reader.update(frame,state,PROFILE)
        return state['fields']['frozen']
    assert observe('shopping_t4')['status']=='uncertain'
    assert observe('shopping_t4')['status']=='uncertain'
    normal=observe('shopping_t4_next')
    assert normal['status']=='confirmed' and normal['value'] is False
    assert observe('frozen_shop')['status']=='uncertain'
    ice=observe('frozen_shop_next')
    assert ice['status']=='confirmed' and ice['value'] is True
    assert observe('frozen_shop',True)['status']=='unknown'
    assert observe('frozen_shop_next')['status']=='uncertain'


def test_accept_evidence_resets_on_occlusion_and_timeout(monkeypatch):
    from unittest.mock import Mock
    observer = ClientActionObserver()
    gray = np.full((1080,1920,3),100,np.uint8)
    ocr=Mock(side_effect=['Akceptuj','',RuntimeError('timeout'),'Akceptuj','Akceptuj'])
    monkeypatch.setattr('pytesseract.image_to_string',ocr)
    for index,expected in enumerate(['unknown','unknown','unknown','unknown','confirmed']):
        gray[810,891,0]=index  # independent cache keys
        reading,_=observer.accept_button(gray)
        assert reading['status']==expected
    assert reading['value'] is False
    color=gray.copy()
    color[810:900,891:1046]=(0,185,235)
    ocr.side_effect=None
    ocr.return_value='Akceptuj'
    assert observer.accept_button(color)[0]['status']=='uncertain'


def test_reviewed_accept_style_requires_current_label_and_matching_pixels(tmp_path,monkeypatch):
    import cv2
    from unittest.mock import Mock
    image=np.zeros((1080,1920,3),np.uint8)
    image[810:900,891:1046]=(20,160,230)
    cv2.putText(image,'Akceptuj',(893,858),0,1,(255,255,255),2)
    reference=tmp_path/'active.png'
    assert cv2.imwrite(str(reference),image)
    profile={'hero_accept_references':[{'image':str(reference),'reviewed_active':True}]}
    ocr=Mock(return_value='Akceptuj')
    monkeypatch.setattr('pytesseract.image_to_string',ocr)
    reader=ClientActionObserver()
    assert reader.accept_button(image,profile)[0]['status']=='uncertain'
    assert reader.accept_button(image,profile)[0]['source']=='reviewed_active_accept'
    image[810:900,891:945]=0
    assert reader.accept_button(image,profile)[0]['status']!='confirmed'


def test_reviewed_hero_selection_then_accept_preview(tmp_path):
    import cv2
    from hs_observer.live_execution import hero_accept_preview
    from hs_observer.client_actions import current_contract
    image=np.zeros((1080,1920,3),np.uint8)
    image[320:335,666:680]=255
    reference=tmp_path/'selection.png'
    assert cv2.imwrite(str(reference),image)
    profile=dict(reference_size=[1920,1080],hero_accept_references=[dict(image=str(reference),
        reviewed_active=True,selected_slot=1,selection_marker_xywh=[0,0,14,15])])
    reader=ClientActionObserver()
    enabled=confirmed(True)
    options=[dict(physical_slot=i,bbox=[x,320,280,360],available=confirmed(True)) for i,x in enumerate((322,666,1010,1354))]
    assert reader.selected_hero(image,profile,options,enabled)['status']=='uncertain'
    chosen=reader.selected_hero(image,profile,options,enabled)
    assert chosen['value']==1 and chosen['status']=='confirmed'
    state=dict(phase=confirmed('hero_selection'),client_evidence_frame='current',hero_selection=dict(
        complete=confirmed(True),options=options,selected_option=chosen,accept_enabled=enabled,
        accept_bbox=confirmed([891,810,155,90])))
    choice=dict(action=31,legality='confirmed',client_contract=current_contract(state,31))
    report=dict(current_observation=state,move_report=dict(selection=dict(selected=choice)))
    preview=hero_accept_preview(report,'f1','current',None,profile,image.shape)
    assert preview['status']=='planned' and preview['target']['client_pixels']==[968.5,855]
    assert not preview['execution_allowed']
    choice.update(action=30,client_contract=current_contract(state,30))
    assert hero_accept_preview(report,'f1','current',None,profile,image.shape)['status']=='blocked'
    image[320:335,322:336]=255
    assert reader.selected_hero(image,profile,options,enabled)['status']=='unknown'


def test_portrait_accept_and_hud_receipts_use_the_same_slot():
    from unittest.mock import Mock
    from hs_observer.live_execution import LiveExecutionSession, hero_option_plan, hero_accept_preview
    from hs_observer.client_actions import current_contract
    from partial_agent.proposals import rank_actions
    meta=dict(source='foreground_client_mss_physical_pixels',window=dict(id=42,title='Hearthstone'),
              screenshot=dict(width=1920,height=1080,originX=20,originY=10))
    options=[dict(physical_slot=i,portrait_token=str(i),bbox=[x,320,280,360],available=confirmed(True))
             for i,x in enumerate((322,666,1010,1354))]
    state=dict(phase=confirmed('hero_selection'),client_evidence_frame='a',hero_selection=dict(
        complete=confirmed(True),options=options,selected_option=fact(),accept_enabled=confirmed(False)))
    from hs_observer.knowledge import reconstruct
    base=reconstruct(dict(fields={}, phase=dict(value='hero_selection',status='observed'),
        **{area:dict(candidates=[]) for area in ('shop','board','hand')}))
    state={**base,**state}
    import torch
    logits=torch.zeros(245)
    logits[31]=100
    def report():
        return dict(current_observation=state,move_report=dict(selection=rank_actions(logits,state,{})),
                    capture_metadata=meta,live_frame=True)
    shape=(1080,1920,3)
    r=report()
    r['hero_option_plan']=hero_option_plan(r,'f1','a',meta,PROFILE,shape)
    mouse=Mock(target_pid=100)
    clock=[1.]
    session=LiveExecutionSession(clock=lambda:clock[0],controller_factory=lambda *a,**k:mouse,
                                 window_check=lambda m:True)
    assert session.step(r,'f1','a','a',1.)['status']=='submitted'
    state['client_evidence_frame']='b'
    state['hero_selection'].update(accept_bbox=confirmed([891,810,155,90]),
        accept_enabled=fact(True,'confirmed',source='reviewed_active_accept'),
        selected_option=fact(1,'confirmed',source='reviewed_selected_row'))
    r=report()
    r['hero_accept_plan']=hero_accept_preview(r,'f2','b',meta,PROFILE,shape)
    clock[0]=2.
    r['hero_accept_plan']['window_id']=7
    assert session.step(r,'f2','b','b',2.)['status']=='pending'
    r['hero_accept_plan']['window_id']=42
    options[1]['portrait_token']='rerolled'
    assert session.step(r,'f2','b','b',2.)['status']=='pending'
    options[1]['portrait_token']='1'
    assert session.step(r,'f2','b','b',2.)['source']=='confirmed_hero_accept'
    assert session.step(r,'f2','b','b',2.)['status']=='pending'
    r['current_observation']=dict(phase=confirmed('shopping'),client_evidence_frame='c',
        hero_choice_verification=dict(status='confirmed',physical_slot=1))
    clock[0]=3.
    assert session.step(r,'f3','c','c',3.)['status']=='verified'
    assert mouse.left_click.call_count==2 and session.verified==2
