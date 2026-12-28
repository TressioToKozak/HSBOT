import copy
import pytest
import torch
from hs_observer.card_preflight import card_preflight
from hs_observer.client_actions import current_contract
from hs_observer.knowledge import fact
from hs_observer.legal import visible_actions
from partial_agent.proposals import rank_actions,ui_choices
from tests.test_client_actions import fixture,confirmed


@pytest.mark.parametrize('action',[8,46,47])
def test_explicit_complete_evidence_allows_diagnostic_card_action(action):
    result=card_preflight(fixture(),action)
    assert result['status']=='confirmed' and not result['missing'] and not result['executable']


@pytest.mark.parametrize('action',[8,46])
def test_catalog_cost_never_substitutes_for_payable_cost(action):
    state=fixture();area='shop' if action==8 else 'hand'
    card=state['zones'][area]['cards'][0]
    card['catalog_cost']=confirmed(0);card['cost']=fact()
    assert current_contract(state,action)['status']=='unknown'
    result=card_preflight(state,action)
    assert result['status']=='unknown' and 'live_cost' in result['missing']
    assert result['live_cost']['value'] is None


def test_play_insufficient_gold_and_illegal_position_are_distinct():
    state=fixture();state['fields']['gold']=confirmed(0)
    assert 'affordable' in card_preflight(state,46)['missing']
    assert current_contract(state,46)['status']=='unknown'
    result=card_preflight(state,52)
    assert result['status']=='illegal' and not result['checks']['board_position']


def test_transient_card_cannot_escape_through_native_freeze_fallback():
    state=fixture()
    state['controls']['freeze']['enabled']['source']='current_button_outline_cost'
    state['rules']={k:confirmed(v) for k,v in dict(needs_action=True,pending=False,action_cap_reached=False,skipping=False).items()}
    assert visible_actions(state)['values'][2]==1
    state['transient_card_candidates']=[dict(family_id='BG25_001')]
    assert visible_actions(state)['values'][2]==-1
    assert [c['action'] for c in ui_choices(state)]==[0]
    logits=torch.zeros(245);logits[2]=100;logits[46]=90
    result=rank_actions(logits,state,{})
    assert result['selected']['action']==0


@pytest.mark.parametrize('action',[8,46])
def test_catalog_value_mislabeled_as_live_field_is_still_rejected(action):
    state=fixture();area='shop' if action==8 else 'hand'
    state['zones'][area]['cards'][0]['cost']=fact(0,'confirmed',source='cached_bg_catalog')
    assert current_contract(state,action)['status']=='unknown'
    assert card_preflight(state,action)['status']=='unknown'
