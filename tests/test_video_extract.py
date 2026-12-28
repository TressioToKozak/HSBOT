import cv2
import numpy as np
import pytest
from extract_match_video import extract


def test_relative_timing_and_source_preserved(tmp_path):
    source = tmp_path/'source.avi'
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*'MJPG'), 10, (64, 48))
    assert writer.isOpened()
    for i in range(20):
        writer.write(np.full((48, 64, 3), i*10, dtype=np.uint8))
    writer.release()
    original = source.read_bytes()
    result = extract(source, tmp_path/'frames', .2, .5, 1.1)
    assert [r['frame_index'] for r in result['frames']] == [5, 7, 9]
    assert result['frames'][0]['video_seconds'] == .5
    assert result['input_sent'] is False
    assert source.read_bytes() == original
    with pytest.raises(FileExistsError):
        extract(source, tmp_path/'frames')


def test_invalid_interval_does_not_create_output(tmp_path):
    with pytest.raises(ValueError):
        extract(tmp_path/'absent.mp4', tmp_path/'out', 0)
    assert not (tmp_path/'out').exists()


def test_missing_source_does_not_create_output(tmp_path):
    with pytest.raises(ValueError):
        extract(tmp_path/'absent.mp4', tmp_path/'out')
    assert not (tmp_path/'out').exists()
