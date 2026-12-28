import json
from pathlib import Path
import pytest
from hs_observer.video_replay import load_video_manifest
from hs_observer.action_execution import autonomous_loop
from hs_observer.knowledge import fact


def manifest(tmp_path,rows=None):
    (tmp_path/'a.png').write_bytes(b'offline placeholder, loader does not decode')
    path=tmp_path/'manifest.json'
    path.write_text(json.dumps(dict(source='movie.mp4',fps=30,frames=rows or [
        dict(image='a.png',frame_index=30,video_seconds=1.0)])))
    return path


def test_video_clock_and_provenance_do_not_invent_capture_utc(tmp_path):
    images,context=load_video_manifest(manifest(tmp_path))
    row=context[str(images[0])]
    assert row['video_seconds']==1 and row['frame_index']==30
    assert 'relative_video_time' in row['timestamp_scope']
    assert 'timestamp' not in row


@pytest.mark.parametrize('rows',[
    [dict(image='a.png',frame_index=30,video_seconds=0)],
    [dict(image='a.png',frame_index=30,video_seconds=1)]*2,
    [dict(image='../outside.png',frame_index=30,video_seconds=1)],
    [dict(image='a.png',frame_index=30,video_seconds=float('nan'))]])
def test_invalid_clock_order_and_external_paths_are_rejected(tmp_path,rows):
    (tmp_path.parent/'outside.png').write_bytes(b'not a frame')
    with pytest.raises(ValueError):load_video_manifest(manifest(tmp_path,rows))


def observation(index,phase='shopping',**counts):
    return dict(frame_id=str(index),pixel_sha256=str(index),clock=float(index),
        state=dict(phase=fact(phase,'confirmed'),fields={},zones={},**counts))


def test_closed_loop_waits_for_warmup_and_reaches_observed_end_without_input():
    frames=iter([observation(0),observation(1),observation(2,'combat'),observation(3,'game_over')])
    decisions=iter([dict(status='blocked',reason='warmup'),
                    dict(status='ready',action=0,legality_source='confirmed_visible_constraints')])
    calls=[];logs=[]
    result=autonomous_loop(lambda:next(frames),lambda _:next(decisions),calls.append,
                           lambda *x:logs.append(x),blocked_grace_frames=2)
    assert result=='game_over' and calls==[dict(kind='wait')]
    assert any(kind=='verification' for kind,_ in logs)


def test_uncertainty_has_a_limit_and_never_calls_transport():
    calls=[];i=iter(range(10))
    result=autonomous_loop(lambda:observation(next(i)),lambda _:dict(status='blocked'),calls.append,
                           lambda *x:None,blocked_grace_frames=2)
    assert result=='blocked' and not calls


def test_exhausted_movie_is_not_a_completed_match():
    frames=iter([observation(0)])
    result=autonomous_loop(lambda:next(frames),lambda _:dict(status='blocked'),lambda _:pytest.fail(),
                           lambda *x:None,blocked_grace_frames=2)
    assert result=='source_exhausted'


def test_duplicate_pixels_do_not_generate_more_decisions():
    frames=iter([observation(0),dict(observation(1),pixel_sha256='0'),observation(2,'game_over')])
    calls=[]
    def decide(frame):calls.append(frame);return dict(status='blocked')
    result=autonomous_loop(lambda:next(frames),decide,lambda _:pytest.fail(),lambda *x:None,blocked_grace_frames=2)
    assert result=='game_over' and len(calls)==1


def test_global_clock_regression_cannot_issue_action():
    frames=iter([observation(2),observation(1)])
    result=autonomous_loop(lambda:next(frames),lambda _:dict(status='blocked'),lambda _:pytest.fail(),
                           lambda *x:None,blocked_grace_frames=2)
    assert result=='invalid_clock'
