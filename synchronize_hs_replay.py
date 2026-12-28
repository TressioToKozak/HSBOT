"""Offline video/log alignment and existing model proposals. No input transport."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import uuid
from hs_observer.replay_sync import synchronize
from hs_observer.log_model_review import review
from partial_agent.inference import PartialRecommender

ROOT=Path(__file__).resolve().parent


def run(session,options_report,output_root,checkpoint):
    session=Path(session);options_report=Path(options_report)
    reports=[json.loads(f.read_text(encoding='utf-8')) for f in sorted(session.glob('frame_*_report.json'))]
    archive=json.loads(options_report.read_text(encoding='utf-8'))
    alignment=synchronize(reports,archive['snapshots'])
    agent=PartialRecommender(checkpoint)
    proposals=review(agent,archive['snapshots'])
    lookup={(p['game'],p['packet_id']):p for p in proposals['frames']}
    for bound in alignment['bindings']:
        bound['archived_model_proposal']=lookup.get((alignment.get('game'),bound['packet_id'])) if bound['packet_id'] is not None else None
    counts=Counter(b['status'] for b in alignment['bindings'])
    selected=Counter(b['archived_model_proposal']['candidate']['kind'] for b in alignment['bindings']
                     if b['archived_model_proposal'] and b['archived_model_proposal']['candidate'])
    result=dict(session=str(session.resolve()),options_report=str(options_report.resolve()),
        checkpoint=str(Path(checkpoint).resolve()),checkpoint_sha256=hashlib.sha256(Path(checkpoint).read_bytes()).hexdigest(),
        alignment=alignment,model_review=proposals,summary=dict(frames=len(reports),alignment_status=alignment['status'],
        bindings=dict(counts),bound_proposal_types=dict(selected),official_client_input_sent=False,
        complete_real_match_played=False,proves_live_readiness=False))
    output=Path(output_root)/('synchronized_'+uuid.uuid4().hex[:10]);output.mkdir(parents=True,exist_ok=False)
    (output/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['summary']));print(output)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',type=Path,required=True);p.add_argument('--options-report',type=Path,required=True)
    p.add_argument('--output-root',type=Path,default=ROOT/'runs/synchronized_replays')
    p.add_argument('--checkpoint',type=Path,default=ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt')
    args=p.parse_args();run(args.session,args.options_report,args.output_root,args.checkpoint)
