import argparse
from hsbg_catalog.core import DEFAULT_STORE
from hsbg_catalog.vision import build_index

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Build immutable artwork descriptors from downloaded BG cards; no learning')
    parser.add_argument('--store',default=str(DEFAULT_STORE))
    args=parser.parse_args()
    print(build_index(args.store))
