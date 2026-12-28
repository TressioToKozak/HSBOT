"""Validated relative video clock. Never invents a capture UTC timestamp."""
import json
import math
from pathlib import Path


def load_video_manifest(path):
    path=Path(path).resolve();data=json.loads(path.read_text(encoding='utf-8'))
    fps=data.get('fps');rows=data.get('frames')
    if type(fps) not in (int,float) or not math.isfinite(fps) or fps<=0:raise ValueError('Invalid video FPS')
    if not isinstance(rows,list) or not rows:raise ValueError('Empty video manifest')
    if not isinstance(data.get('source'),str) or not data['source']:raise ValueError('Missing video source')
    images=[];context={};previous=-1
    for row in rows:
        index=row.get('frame_index');seconds=row.get('video_seconds')
        if type(index) is not int or index<0 or index<=previous:raise ValueError('Video frame indices must increase')
        if type(seconds) not in (int,float) or not math.isfinite(seconds) or abs(seconds-index/fps)>1e-6:raise ValueError('Video clock disagrees with frame index')
        image=(path.parent/row['image']).resolve()
        if not image.is_relative_to(path.parent) or not image.is_file():raise ValueError('Missing or external frame path')
        images.append(image);context[str(image)]=dict(frame_index=index,video_seconds=seconds,
            video_source=data['source'],timestamp_scope='relative_video_time_not_capture_UTC')
        previous=index
    return images,context
