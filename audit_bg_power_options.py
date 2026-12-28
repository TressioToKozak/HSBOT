"""Inspect existing Power.log only. No config changes, capture or game input."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import uuid
from hs_observer.power_options import PowerOptionsParser


def audit(path,output_root,checkpoint=None,shared_duos=False):
    path=Path(path);parser=PowerOptionsParser(source_id=str(path.resolve()),shared_duos=shared_duos);digest=hashlib.sha256();lines=0
    with path.open('rb') as stream:
        while True:
            offset=stream.tell();line=stream.readline()
            if not line:break
            digest.update(line);parser.feed(line.decode('utf-8',errors='replace'),offset);lines+=1
    parser.close()
    for packet in parser.snapshots:packet['source_id']='sha256:'+digest.hexdigest()
    candidates=[c for p in parser.snapshots for c in p['candidates']]
    result=dict(source=str(path.resolve()),source_sha256=digest.hexdigest(),scope='historical_log_options_not_screen_bound',
        snapshots=parser.snapshots,summary=dict(lines=lines,bg_packets=len(parser.snapshots),
        filtered_non_bg_packets=parser.filtered_packets,incomplete_packets=parser.incomplete_packets,
        candidate_types=dict(Counter(c['kind'] for c in candidates)),screen_binding='unknown',
        modes=dict(Counter(p['mode'] for p in parser.snapshots)),shared_duos_enabled=shared_duos,
        official_client_input_sent=False,configuration_changed=False))
    if checkpoint:
        from partial_agent.inference import PartialRecommender
        from hs_observer.log_model_review import review
        result['model_review']=review(PartialRecommender(checkpoint),parser.snapshots)
    output=Path(output_root)/('bg_options_'+uuid.uuid4().hex[:10]);output.mkdir(parents=True,exist_ok=False)
    (output/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['summary']));print(output)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--log',type=Path,required=True)
    p.add_argument('--output-root',type=Path,default=Path(__file__).resolve().parent/'runs/power_options')
    p.add_argument('--model-review',action='store_true',help='Rank history with existing BC+GRU; no current execution')
    p.add_argument('--shared-duos',action='store_true',help='Own shared-action candidates only; no teammate/pass/full Duos contract')
    p.add_argument('--checkpoint',type=Path,default=Path(__file__).resolve().parent/'runs/partial_agent/20261101_184721_b0395294/student.pt')
    args=p.parse_args();audit(args.log,args.output_root,args.checkpoint if args.model_review else None,args.shared_duos)
