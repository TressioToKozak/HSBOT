import json
from hs_observer.power_options import PowerOptionsParser,PREFIX


def e(i,card,controller=9,zone='PLAY',position=1):
    return f'[entityName=PRIVATE_PLAYER#1234 id={i} zone={zone} zonePos={position} cardId={card} player={controller}]'


def feed(mode='GT_BATTLEGROUNDS',target_error='NONE',extra=()):
    p=PowerOptionsParser()
    lines=['GameState.DebugPrintPower() - CREATE_GAME',f'GameState.DebugPrintGame() - GameType={mode}',
        PREFIX+'id=1',PREFIX+'option 0 type=END_TURN mainEntity= error=INVALID errorParam=',
        PREFIX+f'option 1 type=POWER mainEntity={e(400,"TB_BaconShop_DragBuy",1,position=0)} error=NONE errorParam=',
        PREFIX+f'target 0 entity={e(399,"BG25_001")} error={target_error} errorParam=',
        *extra,'GameState.DebugPrintPower() - unrelated_update']
    for n,line in enumerate(lines):p.feed(line,n)
    p.close();return p


def test_buy_uses_parent_drag_buy_and_valid_target_without_names():
    p=feed();packet=p.snapshots[0]
    assert packet['local_controller']==1
    assert packet['candidates'][0]['action']==8
    assert packet['candidates'][0]['target_entity']==399
    assert not packet['candidates'][0]['executable']
    assert packet['screen_binding']=='unknown'
    assert 'PRIVATE_PLAYER' not in json.dumps(packet)


def test_standard_hs_and_unknown_modes_are_not_bg():
    for mode in ('GT_RANKED','GT_UNKNOWN','GT_BATTLEGROUNDS_DUO'):
        p=feed(mode);assert not p.snapshots and p.filtered_packets==1


def test_numeric_or_named_error_cannot_become_buy():
    for error in ('127','REQ_ENOUGH_MANA','REQ_ENEMY_TARGET'):
        assert feed(target_error=error).snapshots[0]['candidates']==[]


def test_shop_entity_option_alone_is_not_buy_evidence():
    p=feed(target_error='127',extra=[PREFIX+f'option 2 type=POWER mainEntity={e(399,"BG25_001")} error=NONE errorParam='])
    assert p.snapshots[0]['candidates']==[]


def test_tasklist_duplicate_create_does_not_reset_game_mode():
    p=PowerOptionsParser()
    for line in ['GameState.DebugPrintPower() - CREATE_GAME','GameState.DebugPrintGame() - GameType=GT_BATTLEGROUNDS',
        'PowerTaskList.DebugPrintPower() - CREATE_GAME',PREFIX+'id=1',
        PREFIX+f'option 0 type=POWER mainEntity={e(387,"TB_BaconShop_8p_Reroll_Button",1,position=0)} error=NONE errorParam=',
        'GameState.DebugPrintPower() - next']:
        p.feed(line)
    assert p.snapshots[0]['game']==1 and p.snapshots[0]['candidates'][0]['kind']=='refresh'


def test_new_game_forgets_mode_and_incomplete_packet_cannot_authorize():
    p=feed()
    for line in ['GameState.DebugPrintPower() - CREATE_GAME',PREFIX+'id=2',
        PREFIX+f'option 0 type=POWER mainEntity={e(400,"TB_BaconShop_DragBuy",1,position=0)} error=NONE errorParam=']:
        p.feed(line)
    p.close();assert len(p.snapshots)==1
    q=PowerOptionsParser()
    for line in ['GameState.DebugPrintPower() - CREATE_GAME','GameState.DebugPrintGame() - GameType=GT_BATTLEGROUNDS',
        PREFIX+'id=1',PREFIX+'option 0 type=END_TURN mainEntity= error=INVALID errorParam=']:
        q.feed(line)
    q.close();assert not q.snapshots and q.incomplete_packets==1


def test_foreign_hand_identity_is_redacted_and_suboptions_are_not_guessed():
    extra=[PREFIX+f'option 2 type=POWER mainEntity={e(500,"SECRET_FOREIGN_HAND",2,"HAND")} error=NONE errorParam=']
    p=feed(extra=extra)
    assert 'SECRET_FOREIGN_HAND' not in json.dumps(p.snapshots)
    assert feed(extra=[PREFIX+'subOption 0 error=NONE']).snapshots==[]


def test_two_entities_in_one_shop_position_are_not_chosen_arbitrarily():
    p=feed(extra=[PREFIX+f'target 1 entity={e(777,"BGS_119")} error=NONE errorParam='])
    assert p.snapshots[0]['ambiguous_actions']==[8]
    assert p.snapshots[0]['candidates']==[]


def test_partial_agent_receives_only_observed_ids_and_no_fabricated_budget():
    from hs_observer.log_model_review import observation
    state=observation(feed().snapshots[0])
    assert state['phase']['value'] is None and state['fields']=={}
    card=state['zones']['shop']['cards'][0]
    assert card['identity']['value']=='BG25_001'
    assert card['cost']['value'] is None and card['kind']['value'] is None
    assert state['zones']['shop']['count']['value'] is None


def test_archive_model_skips_illegal_top_proposal_but_never_authorizes_live_input():
    import torch
    from hs_observer.log_model_review import review
    class Agent:
        def logits(self,history):
            values=torch.zeros(245);values[52]=100;values[8]=90;return values
    result=review(Agent(),feed().snapshots)
    row=result['frames'][0]
    assert row['raw_action']==52 and row['selected_action']==8 and row['selected_rank']==2
    assert not row['executable'] and not result['summary']['proves_live_readiness']
    assert 'screen_binding' in row['unknown_fields']


def test_archive_review_does_not_score_standard_or_incomplete_packets():
    from hs_observer.log_model_review import review
    class Never:
        def logits(self,_):raise AssertionError('Wrong mode or incomplete packet')
    packet=feed().snapshots[0]
    assert review(Never(),[dict(packet,mode='GT_RANKED'),dict(packet,complete=False)])['frames']==[]


def test_recurrent_history_does_not_cross_log_sources():
    import torch
    from hs_observer.log_model_review import review
    lengths=[]
    class Agent:
        def logits(self,history):
            lengths.append(len(history));return torch.zeros(245)
    packet=feed().snapshots[0]
    review(Agent(),[dict(packet,source_id='a'),dict(packet,source_id='b')])
    assert lengths==[1,1]
