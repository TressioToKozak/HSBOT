"""Read-only video sampling with explicit relative timestamps; no client input."""
import argparse
import json
import math
from pathlib import Path
import cv2
import numpy as np


def extract(source, output, interval=20.0, start=0.0, end=None):
    if interval <= 0:
        raise ValueError('interval must be positive')
    source, output = Path(source), Path(output)
    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise ValueError('Cannot open video')
    try:
        fps, count = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps <= 0 or count <= 0:
            raise ValueError('Missing video timing')
        stop = count if end is None else min(count, math.ceil(end * fps))
        first = round(start * fps)
        if first < 0 or first >= stop:
            raise ValueError('Empty or invalid video range')
        output.mkdir(parents=True, exist_ok=False)
        rows, thumbs = [], []
        step = max(1, round(interval * fps))
        for index in range(first, stop, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, image = cap.read()
            if not ok:
                raise ValueError(f'Failed decoding frame {index}')
            name = f'frame_{index:07d}.png'
            if not cv2.imwrite(str(output / name), image):
                raise IOError(name)
            seconds = index / fps
            rows.append(dict(image=name, frame_index=index, video_seconds=seconds,
                             timestamp_scope='relative_video_time_not_wall_clock'))
            thumb = cv2.resize(image, (480, 270))
            cv2.rectangle(thumb, (0, 0), (480, 25), (0, 0, 0), -1)
            cv2.putText(thumb, f'{seconds:.1f}s', (8, 19), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 1)
            thumbs.append(thumb)
        sheet = np.zeros((math.ceil(len(thumbs)/3)*270, 1440, 3), dtype=np.uint8)
        for i, thumb in enumerate(thumbs):
            y, x = (i//3)*270, (i%3)*480
            sheet[y:y+270, x:x+480] = thumb
        cv2.imwrite(str(output/'contact_sheet.jpg'), sheet)
        report = dict(source=str(source.resolve()), fps=fps, frame_count=count,
                      duration_seconds=count/fps, interval_seconds=interval,
                      effective_interval_seconds=step/fps, start_seconds=start, end_seconds=end,
                      frames=rows, input_sent=False)
        (output/'manifest.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
        return report
    finally:
        cap.release()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--interval', type=float, default=20)
    p.add_argument('--start', type=float, default=0)
    p.add_argument('--end', type=float)
    args = p.parse_args()
    extract(args.source, args.output, args.interval, args.start, args.end)
