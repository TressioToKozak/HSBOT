import copy
from unittest.mock import patch
import pytest
import torch
from hs_observer.power_options import PowerOptionsParser,PREFIX
from hs_observer.log_scope import SHARED_SCOPE,packet_supported,shared_candidate
from hs_observer.log_effects import verify
from hs_observer.log_model_review import review,observation
from hs_observer.live_log import PowerLogTail,LogScreenBridge


def entity(i,card,owner,zone='PLAY',pos=1):
    return f'[entityName=PRIVATE id={i} zone={zone} zonePos={pos} cardId={card} player={owner}]'


def lines(mode='GT_BATTLEGROUNDS_DUO'):
    return ['GameState.DebugPrintPower() - CREATE_GAME','GameState.DebugPrintGame() - GameType='+mode,
        PREFIX+'id=1',PREFIX+'option 0 type=POWER mainEntity='+entity(400,'TB_BaconShop_DragBuy',1,pos=0)+' error=NONE errorParam=',
        PREFIX+'target 0 entity='+entity(100,'BG25_001',9)+' error=NONE errorParam=',
        PREFIX+'option 1 type=POWER mainEntity='+entity(500,'BGS_119',2,'HAND')+' error=NONE errorParam=',
        PREFIX+'option 2 type=POWER mainEntity='+entity(600,'TB_BaconShop_DragPass',1,pos=0)+' error=NONE errorParam=',
        PREFIX+'target 0 entity='+entity(501,'BGS_119',1,'HAND')+' error=NONE errorParam=',
        'PowerTaskList.DebugPrintPower() - done']


def parsed(mode='GT_BATTLEGROUNDS_DUO',enabled=True):
    parser=PowerOptionsParser('fixture',shared_duos=enabled)
    for n,line in enumerate(lines(mode)):parser.feed(line,n)
    return parser


def test_duos_is_opt_in_and_ranked_is_never_enabled():
    assert parsed(enabled=False).snapshots==[]
    assert parsed('GT_RANKED').snapshots==[]
    packet=parsed().snapshots[0]
    assert packet_supported(packet) and packet['action_scope']==SHARED_SCOPE
    assert not packet['full_duos_supported']
    assert [(c['kind'],c['action']) for c in packet['candidates']]==[('buy',8)]


def test_teammate_hand_and_pass_do_not_become_our_play_or_observation():
    packet=parsed().snapshots[0]
    assert all(c['kind']!='play' for c in packet['candidates'])
    assert observation(packet)['zones']['hand']['cards']==[]
    teammate=next(o for o in packet['options'] if o['index']==1)
    assert teammate['entity']['card_id'] is None


def test_ambiguous_shop_controllers_never_authorize_teammate_purchase():
    source=lines();source.insert(5,PREFIX+'target 1 entity='+entity(999,'BGS_119',2,pos=2)+' error=NONE errorParam=')
    parser=PowerOptionsParser(shared_duos=True)
    for n,line in enumerate(source):parser.feed(line,n)
    assert not parser.snapshots[0]['candidates']


@pytest.mark.parametrize('kind,action',[('pass',8),('hero_power',4),('upgrade',3),('choose',30),('swap',126)])
def test_duos_exclusive_or_unmapped_action_cannot_be_injected(kind,action):
    packet=parsed().snapshots[0]
    packet['candidates']=[dict(kind=kind,action=action,slot=0)]
    class Agent:
        def logits(self,_):return torch.arange(245,dtype=torch.float32)
    result=review(Agent(),[packet])
    assert result['frames'][0]['selected_action'] is None


def test_history_resets_on_perspective_switch_and_unscoped_duos_not_scored():
    packet=parsed().snapshots[0];lengths=[]
    class Agent:
        def logits(self,history):lengths.append(len(history));return torch.zeros(245)
    review(Agent(),[packet,dict(packet,packet_id=2,local_controller=2),dict(packet,action_scope='full_duos')])
    assert lengths==[1,1]


def test_effect_requires_scoped_same_mode_and_same_owner():
    before=parsed().snapshots[0];candidate=before['candidates'][0]
    after=copy.deepcopy(before);after.update(byte_offset=100,events_before=[dict(type='PLAY',actor=400,target=100,byte_offset=90)],
        local_entities=[dict(entity_id=100,zone='HAND')])
    assert verify(before,after,candidate)['status']=='compatible_observed_effect'
    for changes in [dict(action_scope='unknown'),dict(mode='GT_BATTLEGROUNDS'),dict(local_controller=2)]:
        assert verify(before,dict(after,**changes),candidate)['status']=='unknown'


def test_shared_duos_tail_keeps_freshness_gate(tmp_path):
    path=tmp_path/'Power.log';path.write_text('\n'.join(lines())+'\n',encoding='utf-8')
    tail=PowerLogTail(path,shared_duos=True);first=tail.poll(0)
    assert len(first['packets'])==1
    assert tail.current(1,.5)['reason']=='no_post_start_complete_option_packet'
    text='\n'.join(lines()[2:]).replace('id=1\n','id=2\n',1)+'\n'
    with path.open('a',encoding='utf-8') as stream:stream.write(text)
    tail.poll(2)
    assert tail.current(3,2.5)['status']=='fresh_candidate'
    assert tail.current(30,29)['reason']=='packet_receive_age_exceeded'


def test_diagnostic_bridge_requires_its_own_duos_opt_in():
    packet=parsed().snapshots[0]
    bridge=LogScreenBridge();bridge.ingest([packet])
    assert bridge.hold=='unsupported_packet_scope'
    enabled=LogScreenBridge(shared_duos=True);enabled.ingest([packet])
    assert enabled.hold is None and enabled.game[-1]=='GT_BATTLEGROUNDS_DUO'


def test_cli_shared_duos_requires_log():
    from first_hs_match import main
    with patch('sys.argv',['first_hs_match.py','--shared-duos']):
        with pytest.raises(SystemExit) as error:main()
    assert error.value.code==2


def test_confirmed_combat_abandons_only_diagnostic_proposal_without_claiming_effect():
    from hs_observer.knowledge import fact
    bridge=LogScreenBridge(shared_duos=True)
    bridge.pending=dict(candidate=dict(action=8));bridge.hold='new_options_without_matching_effect'
    result=bridge.update(dict(phase=fact('combat','confirmed')),dict(status='blocked',reason='old'),None,2,1,(1920,1080))
    assert result['abandoned_diagnostic_proposal']==8
    assert bridge.pending is None and bridge.hold is None and bridge.effects==[]
    assert result['status']=='observe_combat' and not result['input_sent']
