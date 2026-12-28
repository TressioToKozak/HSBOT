import argparse
import copy
import json
from pathlib import Path
from unittest.mock import Mock,patch
import numpy as np
import pytest
from first_hs_match import diagnostic_run,CHECKPOINT,main
from hs_observer.hand_cards import HandCardVerifier
from hs_observer.knowledge import fact


def args(root,**changes):
    result=argparse.Namespace(output_root=root,checkpoint=CHECKPOINT,profile=None,window_metadata=None,
        images=None,image=None,frames=1,interval=0,delay=0,continuous=False,max_errors=2)
    for k,v in changes.items():setattr(result,k,v)
    return result


def observer():
    result=Mock();result.profile=dict(reference_size=[1920,1080],regions={},scene_references=[])
    result.artwork_matcher=None
    return result


def test_stop_file_prevents_capture_and_analysis(tmp_path):
    stop=tmp_path/'STOP';stop.touch();fake=observer()
    with patch('first_hs_match.Observer',return_value=fake),patch('first_hs_match.capture_window',side_effect=AssertionError('No capture')):
        folder=diagnostic_run(args(tmp_path/'runs',continuous=True,stop_file=stop))
    fake.analyze.assert_not_called()
    events=[json.loads(line) for line in (folder/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert any(r['event']=='emergency_stop' for r in events)
    assert json.loads((folder/'session.json').read_text(encoding='utf-8'))['input_enabled'] is False


def test_capture_error_budget_stops_instead_of_infinite_retry(tmp_path):
    with patch('first_hs_match.Observer',return_value=observer()),patch('first_hs_match.capture_window',side_effect=RuntimeError('fixture unavailable')) as capture,patch('first_hs_match.time.sleep'):
        folder=diagnostic_run(args(tmp_path,continuous=True))
    assert capture.call_count==2
    assert 'capture_error_limit' in (folder/'events.jsonl').read_text(encoding='utf-8')


def test_initialization_error_is_persisted_without_starting_capture(tmp_path):
    with patch('first_hs_match.capture_window',side_effect=AssertionError('No capture')):
        with pytest.raises(FileNotFoundError):diagnostic_run(args(tmp_path,checkpoint=tmp_path/'missing.pt'))
    events=list(tmp_path.glob('*/events.jsonl'))
    assert len(events)==1 and 'fatal_error' in events[0].read_text(encoding='utf-8')


def test_cli_resume_rebuilds_from_original_images_in_new_output(tmp_path):
    source=tmp_path/'source';source.mkdir()
    for name in ['frame_00002.png','frame_00001.png','frame_00001_panel.png']:(source/name).touch()
    with patch('sys.argv',['first_hs_match.py','--replay-session',str(source),'--output-root',str(tmp_path/'new')]),patch('first_hs_match.diagnostic_run') as run:
        main()
    passed=run.call_args.args[0]
    assert [p.name for p in passed.images]==['frame_00001.png','frame_00002.png']
    assert passed.output_root!=source


def test_hand_slots_have_independent_history_and_withdraw_failed_readings():
    verifier=HandCardVerifier(None)
    lockbox=next(r for r in verifier.rows.values() if r['external_id']=='BG36_520t')
    minion=next(r for r in verifier.rows.values() if r['external_id']=='BGS_034')
    def card(i):return dict(slot=fact(i,'confirmed'),present=fact(True,'confirmed'),bbox=[i*120,0,100,150])
    state=dict(phase=fact('shopping','confirmed'),zones=dict(hand=dict(cards=[card(0),card(1)])))
    profile=dict(regions=dict(hand=[520,930,680,150]));image=np.zeros((1080,1920,3),np.uint8)
    with patch.object(verifier,'recognize',side_effect=[(lockbox,[]),(minion,[])]*2):
        verifier.update_all(image,state,profile)
        result,reports=verifier.update_all(image,state,profile)
    assert [r['status'] for r in reports]==['confirmed','confirmed']
    assert result['zones']['hand']['cards'][0]['unplayable']['value'] is True
    assert result['zones']['hand']['cards'][1]['identity']['value'] is None
    with patch.object(verifier,'recognize',return_value=(None,[])):
        failed,_=verifier.update_all(image,result,profile)
    assert all(c['family']['status']=='unknown' for c in failed['zones']['hand']['cards'])


def test_grouped_split_never_separates_duplicates_or_episodes(tmp_path,monkeypatch):
    import cv2
    import offline_dataset as data
    monkeypatch.setattr(data,'ROOT',tmp_path)
    image=np.random.default_rng(13).integers(0,256,(720,1280,3),dtype=np.uint8)
    paths=[]
    for folder,name,pixels in [('A','one',image),('B','same',image),('C','other',255-image)]:
        target=tmp_path/folder;target.mkdir();path=target/(name+'.png');cv2.imencode('.png',pixels)[1].tofile(str(path));paths.append(path)
    split=data.make_split(paths)
    assert split['frames'][0]['split']==split['frames'][1]['split']
    assert split['summary']['unique_images']==2
    for group in {r['group'] for r in split['frames']}:
        assert len({r['split'] for r in split['frames'] if r['group']==group})==1
