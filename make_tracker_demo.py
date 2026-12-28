from pathlib import Path
import argparse
from hs_observer.tracker_fixtures import write_demo

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Generate explicitly synthetic offline tracker fixtures, no game or training')
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    print(write_demo(args.directory).resolve())
