import copy
from pathlib import Path
from unittest.mock import patch
import pytest
import torch
from hs_observer.live_log import PowerLogTail,LogScreenBridge
from hs_observer.power_options import PREFIX
from hs_observer.knowledge import fact


def ent(i,card,controller=9,zone='PLAY',pos=1):
    return f'[entityName=PRIVATE id={i} zone={zone} zonePos={pos} cardId={card} player={controller}]'


def context():
    lines=['GameState.DebugPrintPower() - CREATE_GAME','GameState.DebugPrintGame() - GameType=GT_BATTLEGROUNDS',
           'GameState.DebugPrintPower() - GameEntity EntityID=1',
           'GameState.DebugPrintPower() - Player EntityID=2 PlayerID=1',
           'GameState.DebugPrintPower() - Player EntityID=3 PlayerID=9']
    for i,card,pos in [(101,'BG25_001',1),(102,'BGS_119',2)]:
        lines+=['GameState.DebugPrintPower() - FULL_ENTITY - Creating ID='+str(i)+' CardID='+card]
        lines+=['GameState.DebugPrintPower() - tag='+k+' value='+v for k,v in
                [('CONTROLLER','9'),('ZONE','PLAY'),('ZONE_POSITION',str(pos)),('CARDTYPE','MINION')]]
    return '\n'.join(lines)+'\n'


def options(i,targets=True):
    lines=[PREFIX+'id='+str(i),PREFIX+'option 0 type=POWER mainEntity='+ent(400,'TB_BaconShop_DragBuy',1,pos=0)+' error=NONE errorParam=']
    if targets:
        lines += [PREFIX+'target 0 entity='+ent(101,'BG25_001')+' error=NONE errorParam=',
                  PREFIX+'target 1 entity='+ent(102,'BGS_119',pos=2)+' error=NONE errorParam=']
    lines+=['PowerTaskList.DebugPrintPower() - packet_closed']
    return '\n'.join(lines)+'\n'


def screen():
    return dict(fields={},hero={},rules={},controls={},phase=fact('shopping','confirmed'),zones={
        'shop':dict(cards=[dict(slot=fact(i,'confirmed'),present=fact(True,'confirmed'),
            identity=fact(card,'confirmed'),bbox=[10+i*50,10,40,60]) for i,card in enumerate(['BG25_001','BGS_119'])]),
        'board':dict(cards=[]),'hand':dict(cards=[])})


class Agent:
    def __init__(self):self.calls=0
    def logits(self,history):
        self.calls+=1;scores=torch.zeros(245);scores[52]=100;scores[8]=90;scores[9]=80;return scores


def fresh(tmp_path):
    path=tmp_path/'Power.log';path.write_text(context()+options(1),encoding='utf-8')
    profile=dict(reference_size=[200,100],regions=dict(shop=[0,0,150,70],board=[0,70,150,20],hand=[0,90,150,10]))
    tail=PowerLogTail(path);bridge=LogScreenBridge(profile=profile)
    bridge.ingest(tail.poll(0)['packets'])
    with path.open('a',encoding='utf-8') as stream:stream.write(options(2))
    bridge.ingest(tail.poll(1)['packets'])
    return path,tail,bridge


def test_startup_backlog_never_fresh_and_new_headers_are_required(tmp_path):
    path=tmp_path/'Power.log';path.write_text(context()+options(1),encoding='utf-8')
    tail=PowerLogTail(path,max_bytes=100)
    while tail.poll(0)['status']=='catching_up':pass
    assert tail.current(1,.5)['reason']=='no_post_start_complete_option_packet'
    with path.open('a',encoding='utf-8') as stream:stream.write(options(2))
    while tail.poll(2)['status']=='catching_up':pass
    assert tail.current(3,2.5)['status']=='fresh_candidate'
    assert tail.current(3,1.5)['status']=='blocked'
    assert tail.current(30,29)['reason']=='packet_receive_age_exceeded'


def test_partial_line_and_partial_packet_do_not_authorize(tmp_path):
    path,tail,bridge=fresh(tmp_path)
    with path.open('a',encoding='utf-8') as stream:stream.write(PREFIX+'id=3')
    tail.poll(2)
    # A partial line at EOF can already be a changed decision: fail closed.
    assert tail.pending
    with path.open('a',encoding='utf-8') as stream:stream.write('\n'+PREFIX+'option 0 type=END_TURN mainEntity= error=NONE errorParam=\n')
    tail.poll(3)
    assert tail.current(4,3.5)['status']=='blocked'


def test_truncation_missing_file_and_replacement_reset_context(tmp_path):
    path,tail,bridge=fresh(tmp_path);generation=tail.parser.source_id
    path.write_text('empty\n',encoding='utf-8');tail.poll(2)
    assert tail.parser.source_id!=generation
    assert tail.current(3,2.5)['status']=='blocked'
    path.unlink();assert tail.poll(4)['status']=='unavailable'
    assert tail.current(5,4.5)['status']=='blocked'


def test_ranking_skips_unsupported_top_and_does_not_repeat(tmp_path):
    path,tail,bridge=fresh(tmp_path);agent=Agent()
    result=bridge.update(screen(),tail.current(2,1.5),agent,2,1.5,(200,100))
    assert result['selected']['action']==8 and result['selected']['rank']==2
    assert len(result['ranking'])==245 and not result['executable'] and not result['input_sent']
    again=bridge.update(screen(),tail.current(3,2.5),agent,3,2.5,(200,100))
    assert again['reason']=='awaiting_matching_event_and_transition' and agent.calls==1
    timed=bridge.update(screen(),tail.current(20,19.5,max_age=100),agent,20,19.5,(200,100))
    assert timed['reason']=='effect_timeout_no_retry' and agent.calls==1


@pytest.mark.parametrize('kind',['contradiction','one_anchor','uncertain','combat','geometry','conflict','overlay'])
def test_unreliable_screens_never_select(tmp_path,kind):
    path,tail,bridge=fresh(tmp_path);state=screen();agent=Agent()
    if kind=='contradiction':state['zones']['shop']['cards'][0]['identity']=fact('OTHER','confirmed')
    if kind=='one_anchor':state['zones']['shop']['cards'].pop()
    if kind=='uncertain':
        for c in state['zones']['shop']['cards']:c['present']=fact(True,'uncertain')
    if kind=='combat':state['phase']=fact('combat','confirmed')
    if kind=='overlay':state['client_ui']=dict(unobstructed=fact(False,'confirmed'))
    if kind=='geometry':
        for c in state['zones']['shop']['cards']:c['bbox']=[-1,0,10,10]
    result=bridge.update(state,tail.current(2,1.5),agent,2,1.5,(200,100),kind=='conflict')
    assert result['selected'] is None


def test_log_can_supply_exact_id_without_claiming_visual_variant(tmp_path):
    path,tail,bridge=fresh(tmp_path);state=screen()
    for card in state['zones']['shop']['cards']:
        card['family']=card['identity'];card['identity']=fact()
    result=bridge.update(state,tail.current(2,1.5),Agent(),2,1.5,(200,100))
    target=result['selected']['target']
    assert target['identity_source']=='client_option_exact_id_screen_family_only'
    assert not target['visual_variant_confirmed']
    assert state['zones']['shop']['cards'][0]['identity']['value'] is None


def test_pending_requires_actor_event_and_transition_not_just_new_options(tmp_path):
    path,tail,bridge=fresh(tmp_path)
    bridge.update(screen(),tail.current(2,1.5),Agent(),2,1.5,(200,100))
    with path.open('a',encoding='utf-8') as stream:stream.write(options(3))
    bridge.ingest(tail.poll(3)['packets'])
    result=bridge.update(screen(),tail.current(4,3.5),Agent(),4,3.5,(200,100))
    assert result['reason']=='new_options_without_matching_effect' and not result['effects']


def test_matching_buy_effect_is_observed_but_never_attributed_to_bot(tmp_path):
    path,tail,bridge=fresh(tmp_path)
    bridge.update(screen(),tail.current(2,1.5),Agent(),2,1.5,(200,100))
    changes=['GameState.DebugPrintPower() - BLOCK_START BlockType=PLAY Entity='+ent(400,'TB_BaconShop_DragBuy',1,pos=0)+' EffectCardId= EffectIndex=0 Target=101 SubOption=-1',
             'GameState.DebugPrintPower() - TAG_CHANGE Entity=101 tag=CONTROLLER value=1',
             'GameState.DebugPrintPower() - TAG_CHANGE Entity=101 tag=ZONE value=HAND']
    with path.open('a',encoding='utf-8') as stream:stream.write('\n'.join(changes)+'\n'+options(3,False))
    bridge.ingest(tail.poll(3)['packets'])
    assert bridge.pending is None and len(bridge.effects)==1
    assert bridge.effects[0]['attribution']=='historical_client_not_bot'


def test_offline_images_cannot_be_attached_to_live_log():
    from first_hs_match import main
    with patch('sys.argv',['first_hs_match.py','--image','fixture.png','--power-log','Power.log']):
        with pytest.raises(SystemExit) as error:main()
    assert error.value.code==2


def test_actual_existing_model_accepts_combined_partial_state(tmp_path):
    from first_hs_match import CHECKPOINT
    from partial_agent.inference import PartialRecommender
    path,tail,bridge=fresh(tmp_path)
    result=bridge.update(screen(),tail.current(2,1.5),PartialRecommender(CHECKPOINT),2,1.5,(200,100))
    assert result['selected']['action'] in (8,9) and len(result['ranking'])==245


def test_log_panel_escapes_untrusted_reason():
    from hs_observer.panel import ranking_html
    html=ranking_html(dict(log_bridge=dict(status='blocked',reason='<script>bad()</script>')))
    assert '&lt;script&gt;' in html and '<script>bad()' not in html


def test_unchanged_pixels_cannot_reissue_after_pending_is_cleared(tmp_path):
    path,tail,bridge=fresh(tmp_path)
    first=bridge.update(screen(),tail.current(2,1.5),Agent(),2,1.5,(200,100),frame_digest='same')
    assert first['selected']
    # Simulate a completed transaction, with an unchanged screen still arriving.
    bridge.pending=None
    with path.open('a',encoding='utf-8') as stream:stream.write(options(3))
    bridge.ingest(tail.poll(3)['packets'])
    again=bridge.update(screen(),tail.current(4,3.5),Agent(),4,3.5,(200,100),frame_digest='same')
    assert again['reason']=='unchanged_pixels_since_previous_proposal'


def test_full_diagnostic_wiring_uses_mock_capture_and_existing_model(tmp_path):
    import argparse
    import json
    from first_hs_match import diagnostic_run,CHECKPOINT,ROOT
    from hs_observer.capture import read_image
    path=tmp_path/'Power.log';path.write_text(context()+options(1),encoding='utf-8')
    image=read_image(ROOT/'vision_data/hearthstone_screen.png')
    args=argparse.Namespace(output_root=tmp_path/'runs',checkpoint=CHECKPOINT,profile=None,window_metadata=None,
        images=None,image=None,frames=1,interval=0,delay=0,continuous=False,max_errors=2,power_log=path)
    with patch('first_hs_match.capture_window',return_value=(image,None)) as capture:
        folder=diagnostic_run(args)
    capture.assert_called_once()
    report=json.loads((folder/'frame_00001_report.json').read_text(encoding='utf-8'))
    assert report['log_bridge']['reason']=='no_post_start_complete_option_packet'
    assert not report['log_bridge']['input_sent']
    assert 'Log + aktualny ekran' in (folder/'ranking.html').read_text(encoding='utf-8')


def test_zone_coordinates_are_transformed_before_reporting_target(tmp_path):
    path,tail,bridge=fresh(tmp_path)
    result=bridge.update(screen(),tail.current(2,1.5),Agent(),2,1.5,(200,100))
    target=result['selected']['target']
    assert target['bbox_canonical']==[10,10,40,60]
    assert target['bbox_client'][0]==pytest.approx(10*150/1059)
    assert target['bbox_client'][1]==pytest.approx(10*70/242)
    assert target['geometry']['status']=='mapped'
    assert target['geometry']['target']['area']=='hand'
    assert target['geometry']['target']['screen_logical'] is None


def test_missing_calibration_never_produces_source_or_destination(tmp_path):
    path,tail,bridge=fresh(tmp_path);bridge.profile=None
    result=bridge.update(screen(),tail.current(2,1.5),Agent(),2,1.5,(200,100))
    assert result['selected'] is None
    assert result['ranking'][1]['reason']=='source_geometry_invalid_or_uncalibrated'


def test_duos_is_explicitly_unsupported_not_reported_as_empty_log(tmp_path):
    path=tmp_path/'Power.log'
    path.write_text(context().replace('GT_BATTLEGROUNDS','GT_BATTLEGROUNDS_DUO')+options(1),encoding='utf-8')
    tail=PowerLogTail(path);result=tail.poll(0)
    assert result['mode']=='GT_BATTLEGROUNDS_DUO'
    assert result['filtered_packets']==1 and result['packets']==[]
    assert tail.current(1,.5)['reason']=='unsupported_game_mode_GT_BATTLEGROUNDS_DUO'
