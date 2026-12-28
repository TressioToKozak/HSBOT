import copy
from pathlib import Path
from unittest.mock import Mock
import torch
from hs_observer.knowledge import fact
from hs_observer.schema import CLIENT_VERSION
from partial_agent.proposals import rank_actions
from partial_agent.inference import PartialRecommender
from replay_ranked_actions import demo_sequence,replay,CHECKPOINT
from hs_observer.action_execution import ActionTransaction


def scores():
    result=torch.zeros(245);result[52]=100;result[8]=90;result[2]=80;result[0]=70;result[16]=60
    return result


def test_skip_illegal_and_unknown_before_legal_sell():
    state=demo_sequence()[1]
    state['controls']['freeze']=dict(enabled=fact(True,'confirmed',source='calibrated_enabled_control_template'))
    state['fields']['freeze_price']=fact(0,'confirmed')
    result=rank_actions(scores(),state,dict(client_version=CLIENT_VERSION))
    assert len(result['ranking'])==245
    assert result['ranking'][0]['legality']=='illegal'
    assert result['selected']['action']==16  # active before higher-ranked UI actions
    assert not result['execution_allowed']


def test_search_extends_beyond_top_five_to_last_rank():
    logits=torch.ones(245);logits[16]=-100
    result=rank_actions(logits,demo_sequence()[1],dict(client_version=CLIENT_VERSION))
    assert result['selected']['action']==16
    assert result['selected']['rank']==245


def test_full_html_contains_every_action_and_escapes_text():
    from hs_observer.panel import ranking_html
    selection=rank_actions(scores(),demo_sequence()[1],dict(client_version=CLIENT_VERSION))
    selection['ranking'][0]['reason']='<script>bad</script>'
    html=ranking_html(dict(move_report=dict(selection=selection)))
    assert html.count('<td>')==245*8
    assert '<script>bad</script>' not in html
    assert '&lt;script&gt;' in html


def test_unknowns_rejected_and_no_freeze_without_proof():
    state=demo_sequence()[2]
    state['zones']['shop']['complete']=fact();state['zones']['shop']['count']=fact()
    result=rank_actions(scores(),state,dict(client_version=CLIENT_VERSION))
    assert next(r for r in result['ranking'] if r['action']==8)['legality']=='unknown'
    assert result['selected']['name']=='WaitUntilCombat'


def test_fallback_freeze_only_with_evidence_and_model_preference():
    state=demo_sequence()[2]
    state['controls']['freeze']=dict(enabled=fact(True,'confirmed',source='calibrated_enabled_control_template'))
    state['fields']['freeze_price']=fact(0,'confirmed')
    assert rank_actions(scores(),state,dict(client_version=CLIENT_VERSION))['selected']['action']==2
    altered=scores();altered[0]=90
    assert rank_actions(altered,state,dict(client_version=CLIENT_VERSION))['selected']['action']==0


def test_version_and_conflicts_do_not_authorize_active_moves():
    state=demo_sequence()[1];state['client_version']=fact('other_patch','confirmed')
    result=rank_actions(scores(),state,dict(client_version=CLIENT_VERSION))
    assert result['active_candidates']==0
    assert result['selected']['name']=='WaitUntilCombat'
    assert rank_actions(scores(),state,dict(client_version=CLIENT_VERSION),True)['selected'] is None


def test_full_sequence_with_illegal_first_choice_and_transient_unknown():
    agent=Mock(contract=dict(client_version=CLIENT_VERSION),path='deterministic_test_scores')
    agent.logits.return_value=scores()
    result=replay(agent,demo_sequence())
    assert result['summary']['frames']==9
    assert result['summary']['active_selected']==2
    assert result['summary']['continued_after_block']
    assert result['summary']['reached_game_over']
    assert result['summary']['blocked_frames']==[0,3]
    assert not result['summary']['client_input_sent']
    assert result['frames'][1]['move_report']['selection']['selected']['action']==16


def test_real_model_full_offline_sequence():
    result=replay(PartialRecommender(CHECKPOINT),demo_sequence())
    assert result['summary']['frames']==9
    assert result['summary']['active_selected']==2
    assert result['summary']['continued_after_block']
    assert result['summary']['reached_game_over']


def test_normal_recommender_prefers_active_over_wait():
    agent=PartialRecommender(CHECKPOINT);agent.logits=Mock(return_value=scores())
    from partial_agent.observation import encode
    state=demo_sequence()[1]
    result=agent.recommend(state,[encode(state)])
    assert result['status']=='ready' and result['action']==16


def test_selected_sell_executes_and_verifies_on_mock_transport():
    states=demo_sequence();state=states[1]
    selected=rank_actions(scores(),state,dict(client_version=CLIENT_VERSION))['selected']
    geometry={'16':dict(status='confirmed',frame_id='fixture',pixel_sha256='fixture',
        plan=dict(kind='drag',**{'from':dict(x=960,y=600),'to':dict(x=960,y=200)}))}
    transaction=ActionTransaction(dict(selected,status='ready',legality_source='confirmed_visible_constraints'),
        'fixture','fixture',state,geometry,0)
    mock_transport=[]
    transaction.issue(mock_transport.append,'fixture','fixture',1)
    assert transaction.verify(states[2],2)=='confirmed'
    assert len(mock_transport)==1


def test_full_native_game_with_existing_partial_model():
    from replay_ranked_actions import native_match
    result=native_match(PartialRecommender(CHECKPOINT))
    assert result['summary']['completed']
    assert result['summary']['illegal_actions']==0
    assert result['summary']['skipped_first_proposal']>0
    assert not result['summary']['client_input_sent']
