"""Exercise the diagnostic bridge on historical aligned reports, never live input."""
import argparse
from collections import Counter
import json
from pathlib import Path
import uuid

from hs_observer.live_log import LogScreenBridge
from partial_agent.inference import PartialRecommender

ROOT=Path(__file__).resolve().parent


def run(alignment_path, output_root, checkpoint):
    alignment_path=Path(alignment_path)
    saved=json.loads(alignment_path.read_text(encoding='utf-8'))
    archive=json.loads(Path(saved['options_report']).read_text(encoding='utf-8'))
    manifest=json.loads((Path(saved['session'])/'session.json').read_text(encoding='utf-8'))
    packets=archive['snapshots'];bridge=LogScreenBridge(profile=manifest['profile']);agent=PartialRecommender(checkpoint)
    bindings={b['frame_index']:b for b in saved['alignment']['bindings']}
    cursor=0;rows=[]
    for path in sorted(Path(saved['session']).glob('frame_*_report.json')):
        report=json.loads(path.read_text(encoding='utf-8'));video=report['video_observation']
        binding=bindings.get(video['frame_index'],{});packet_id=binding.get('packet_id')
        row=dict(frame_index=video['frame_index'],source=str(path),input_sent=False,executable=False)
        if binding.get('status')!='consistent_historical_binding' or packet_id is None:
            rows.append(dict(row,status='blocked',reason='historical_alignment_ambiguous'));continue
        index=next((i for i,p in enumerate(packets) if p['source_id']==saved['alignment']['source_id'] and
                    p['game']==saved['alignment']['game'] and p['packet_id']==packet_id),None)
        if index is None or index<cursor-1:
            rows.append(dict(row,status='blocked',reason='historical_packet_order_invalid'));continue
        bridge.ingest(packets[cursor:index+1]);cursor=index+1
        # Deliberately synthetic receive/capture timing. This cannot prove freshness.
        clock=video['video_seconds'];view=dict(status='fresh_candidate',reason=None,packet=packets[index])
        from hs_observer.capture import read_image
        import hashlib
        image_path=path.with_name(path.name.replace('_report.json','.png'))
        image=read_image(image_path)
        digest=hashlib.sha256(image.tobytes()).hexdigest()
        result=bridge.update(report['current_observation'],view,agent,clock,clock,(image.shape[1],image.shape[0]),frame_digest=digest)
        rows.append(dict(row,**result))
    summary=dict(frames=len(rows),statuses=dict(Counter(r['status'] for r in rows)),
        reasons=dict(Counter(r['reason'] for r in rows)),
        selected_actions=[r['selected']['action'] for r in rows if r.get('selected')],
        clock_scope='synthetic_receive_time_from_offline_alignment_not_live_freshness',
        proves_live_readiness=False,input_sent=False)
    folder=Path(output_root)/('log_bridge_'+uuid.uuid4().hex[:10]);folder.mkdir(parents=True,exist_ok=False)
    (folder/'report.json').write_text(json.dumps(dict(summary=summary,frames=rows),ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary));print(folder)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--alignment',type=Path,required=True)
    p.add_argument('--output-root',type=Path,default=ROOT/'runs/log_bridge_replays')
    p.add_argument('--checkpoint',type=Path,default=ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt')
    a=p.parse_args();run(a.alignment,a.output_root,a.checkpoint)
