import copy
from pathlib import Path
from unittest.mock import patch
import json
from audit_shop_hand_board import family_transfers
from hs_observer.capture import read_image
from hs_observer.dynamic_slots import DynamicSlots
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.knowledge import reconstruct
from hsbg_catalog.vision import ArtworkMatcher,latest_index

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'hs_observer/live_profile.json').read_text())


def frame(shop,hand,board,time):
    return dict(phase='shopping',timestamp=f'2026-11-02T11:16:{time:02d}+00:00',
        zones={area:dict(geometry_complete=True,cards=[dict(family_id=i) for i in ids])
               for area,ids in [('shop',shop),('hand',hand),('board',board)]})


def test_purchased_and_played_cards_are_not_conflated_when_hand_count_is_unchanged():
    before=frame(['SCOUT'],['BUBBLE'],['BUBBLE'],20)
    after=frame([],['SCOUT'],['BUBBLE','BUBBLE'],25)
    events=family_transfers(before,after)
    assert {(e['kind'],e['family_id']) for e in events}=={('purchase_candidate','SCOUT'),('play_candidate','BUBBLE')}
    assert all(e['status']=='uncertain' and not e['executable'] for e in events)
    assert all('Individual purchase cost' in e['unknown'] for e in events)


def test_obscured_board_does_not_prevent_separate_purchase_candidate():
    before=frame(['SCOUT'],['BUBBLE'],['BUBBLE'],20)
    after=frame([],['SCOUT'],[None,'BUBBLE'],25)
    assert [e['kind'] for e in family_transfers(before,after)]==['purchase_candidate']
    after['zones']['hand']['geometry_complete']=False
    assert family_transfers(before,after)==[]


def test_gaps_combat_and_missing_timestamps_cannot_create_transfer_events():
    before=frame(['SCOUT'],[],[],0);after=frame([],['SCOUT'],[],30)
    assert not family_transfers(before,after)
    after['timestamp']='2026-11-02T11:16:05+00:00';after['phase']='combat'
    assert not family_transfers(before,after)
    after['phase']='shopping';after['timestamp']=None
    assert not family_transfers(before,after)


def test_one_visible_hand_card_can_get_position_proof_without_inventing_identity():
    image=read_image(ROOT/'runs/first_match/20261102_121037_d8c9ef82/frame_00088.png')
    raw=dict(fields={},phase=dict(value='shopping',status='observed'),**{a:dict(candidates=[]) for a in ('shop','hand','board')})
    state,_=DynamicSlots().update(image,reconstruct(raw),PROFILE)
    assert state['zones']['hand']['count']['value'] is None
    verifier=HandCardVerifier(ArtworkMatcher(latest_index()))
    result,reports=verifier.update_all(image,state,PROFILE,areas=('hand',))
    assert result['zones']['hand']['count']['value']==1
    assert reports[0]['position_snapshot_confirmed']
    assert result['zones']['hand']['cards'][0]['family']['status']=='uncertain'
    assert result['zones']['hand']['cards'][0]['identity']['value'] is None
    with patch.object(verifier,'recognize',return_value=(None,[])):
        failed,_=verifier.update_all(image,state,PROFILE,areas=('hand',))
    assert failed['zones']['hand']['count']['value'] is None
