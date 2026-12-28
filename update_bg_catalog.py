"""Refresh immutable Battlegrounds snapshots; never change TavernGym/model files."""
import argparse
import time
from hsbg_catalog.core import DEFAULT_STORE
from hsbg_catalog.sync import synchronize


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store',type=str,default=str(DEFAULT_STORE))
    parser.add_argument('--no-images',action='store_true')
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--watch',action='store_true',help='Check for source changes periodically until Ctrl+C')
    parser.add_argument('--no-vision-index',action='store_true',help='Skip rebuilding artwork descriptors')
    parser.add_argument('--interval',type=float,default=21600,help='Seconds between update attempts (minimum 3600)')
    args=parser.parse_args()
    if not 1<=args.workers<=6: parser.error('--workers must be 1..6')
    if args.interval<3600: parser.error('--interval must be >=3600')
    while True:
        try:
            snapshot=synchronize(args.store,not args.no_images,args.workers)
            if not args.no_images and not args.no_vision_index:
                from hsbg_catalog.vision import build_index,latest_index
                existing=latest_index(args.store)
                print('Vision index:',existing or build_index(args.store,snapshot),flush=True)
        except Exception:
            if not args.watch: raise
            import traceback
            traceback.print_exc()
        if not args.watch: break
        # Signal-friendly bounded sleep, no busy loop.
        deadline=time.monotonic()+args.interval
        while time.monotonic()<deadline: time.sleep(min(30,deadline-time.monotonic()))


if __name__=='__main__': main()
