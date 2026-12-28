from pathlib import Path
import numpy as np
import pytest
from hs_observer.scene_reader import SceneReader
from hs_observer.capture import read_image
from hs_observer.recognition import NumberReader

ROOT=Path(__file__).resolve().parents[1]
SESSION=ROOT/'runs/first_match/20261102_121037_d8c9ef82'


@pytest.fixture(scope='module',autouse=True)
def tesseract():NumberReader()


@pytest.mark.parametrize('frame,expected',[('00065','combat'),('00195','selection'),('00243','shopping'),('00281','combat'),('00283','game_over')])
def test_reviewed_live_scenes(frame,expected):
    result=SceneReader().read(read_image(SESSION/f'frame_{frame}.png'))
    assert result['value']==expected,result
    if expected=='game_over':assert result['placement']==1


def test_missing_result_label_cannot_confirm_end_of_match():
    image=read_image(SESSION/'frame_00283.png');image[705:770,820:1150]=0
    assert SceneReader().read(image)['value']!='game_over'


def test_hidden_choice_title_does_not_authorize_shopping():
    image=read_image(SESSION/'frame_00195.png');image[100:210,680:1240]=0
    assert SceneReader().read(image)['value']!='shopping'


def test_blank_image_stays_unknown():
    assert SceneReader().read(np.zeros((1080,1920,3),np.uint8))['value'] is None


def test_white_and_green_control_costs_are_not_catalog_defaults():
    reader=NumberReader();image=read_image(SESSION/'frame_00089.png')
    assert reader.read_control(image[123:168,1106:1149],20)['value']==1
    assert reader.read_control(image[129:175,765:812],20)['value']==10
    assert reader.read_control(np.zeros((45,43,3),np.uint8),20)['value'] is None


def test_outline_requires_multiple_sides_not_just_green_area():
    from hs_observer.client_actions import control_outline
    for frame in ('00088','00089','00090'):
        image=read_image(SESSION/f'frame_{frame}.png')
        assert control_outline(image[118:275,1070:1175])[0]
    image=read_image(SESSION/'frame_00065.png')  # opponent hero-power art is green inside that rectangle
    assert not control_outline(image[118:275,1070:1175])[0]


def test_generic_choice_uses_current_positions_without_inventing_card_ids():
    import torch
    from hs_observer.client_actions import ClientActionObserver,current_contract,verify_effect
    from hs_observer.knowledge import fact
    from partial_agent.proposals import rank_actions
    observer=ClientActionObserver();state=dict(phase=fact('selection','confirmed'),zones={})
    observer.update(read_image(SESSION/'frame_00070.png'),state,{})
    result,report=observer.update(read_image(SESSION/'frame_00071.png'),state,{})
    assert report['confirmed_types']==['choose_card']
    assert [current_contract(result,i)['target']['physical_slot'] for i in (30,31,32)]==[0,1,2]
    assert all(c['identity']['value'] is None for c in result['zones']['choice']['cards'])
    logits=torch.zeros(245);logits[52]=100;logits[31]=10
    assert rank_actions(logits,result,{})['selected']['action']==31
    after=dict(phase=fact('shopping','confirmed'),hero_choice_verification=dict(status='confirmed',physical_slot=1))
    assert verify_effect(result,after,31)['status']=='unknown'


def test_unsupported_choice_layout_stays_unknown():
    from hs_observer.choice_slots import choice_slots
    assert choice_slots(read_image(SESSION/'frame_00257.png'))==[]


def test_strong_current_gold_does_not_need_a_stale_previous_budget():
    import copy,json
    from hs_observer.temporal_vision import TemporalVision
    raw=json.loads((SESSION/'frame_00089_report.json').read_text(encoding='utf-8'))['state']
    assert TemporalVision().update(raw)['fields']['gold']['status']=='observed'
    bad=copy.deepcopy(raw);bad['fields']['gold']['evidence'][2]['text']='1/10'
    assert TemporalVision().update(bad)['fields']['gold']['status']=='candidate'
    missing=copy.deepcopy(raw);missing['fields']['gold']['value']=None;missing['fields']['gold']['status']='unknown'
    assert TemporalVision().update(missing)['fields']['gold']['value'] is None
