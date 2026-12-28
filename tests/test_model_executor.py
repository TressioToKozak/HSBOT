import pytest
import torch
from hs_observer.model_executor import ModelExecutionBridge,MockBattlegroundsUI,run_mock_match


class Agent:
    contract={}
    path='explicit_test_logits_not_a_trained_model'
    def logits(self,history):
        result=torch.zeros(245)
        for action,score in [(52,100),(46,95),(8,90),(30,80),(0,50)]:result[action]=score
        return result


def test_model_ranking_and_executor_complete_mock_sequence():
    result=run_mock_match(Agent())
    assert result['outcome']=='game_over'
    summary=result['summary']
    assert summary['actions']==[30,8,46,0,8,46,0]
    assert summary['mock_commands']==summary['verified_actions']==7
    assert summary['official_client_input_sent'] is False
    assert summary['proves_screen_recognition'] is False
    assert any(r['selected'] and r['selected']['rank']>1 for r in result['rankings'])
    assert all(e['official_client_input_sent'] is False for e in result['events'])


def test_missing_effect_never_reissues_model_action():
    result=run_mock_match(Agent(),ignore_inputs=True)
    assert result['outcome']=='unverified_stop'
    assert result['summary']['mock_commands']==1
    assert result['summary']['verified_actions']==0


def test_source_gate_cannot_turn_mock_bridge_into_client_transport():
    class NeverCalled(Agent):
        def logits(self,_):pytest.fail('Live source must not invoke this runner')
    bridge=ModelExecutionBridge(NeverCalled())
    assert bridge.decide(dict(source='live_window',state={}))['status']=='blocked'


def test_invalid_model_values_block_without_mock_or_real_input():
    class Invalid(Agent):
        def logits(self,_):return torch.full((245,),float('nan'))
    result=run_mock_match(Invalid())
    assert result['outcome']=='blocked'
    assert result['summary']['mock_commands']==0
    assert result['summary']['model_calls']==4
    assert result['summary']['valid_model_rankings']==0


def test_play_model_position_changes_mock_board_order():
    class RightInsert(Agent):
        def logits(self,history):
            scores=super().logits(history);scores[47]=99
            return scores
    result=run_mock_match(RightInsert())
    # Position 1 is illegal on an empty board, legal on the following turn.
    assert result['summary']['actions']==[30,8,46,0,8,47,0]
    assert result['summary']['verified_actions']==7


def test_mock_source_exhaustion_or_limit_is_not_full_match():
    result=run_mock_match(Agent(),frame_limit=1)
    assert result['outcome']=='frame_limit'
    assert result['summary']['mock_commands']==0
