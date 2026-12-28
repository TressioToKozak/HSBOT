"""Read-only, finite capture for offline vision debugging; never sends input."""
import argparse
import json
import time
from pathlib import Path
import cv2
from hs_observer.capture import capture_window

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--count',type=int,default=24)
    parser.add_argument('--interval',type=float,default=5)
    args=parser.parse_args()
    args.directory.mkdir(parents=True,exist_ok=False)
    for i in range(args.count):
        try:
            frame,metadata=capture_window(with_metadata=True)
            metadata['captured_at']=time.time()
            cv2.imencode('.png',frame)[1].tofile(str(args.directory/f'{i:04d}.png'))
            (args.directory/f'{i:04d}.json').write_text(json.dumps(metadata),encoding='utf-8')
        except Exception as error:
            with (args.directory/'errors.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(dict(index=i,error=str(error)))+'\n')
        time.sleep(args.interval)
