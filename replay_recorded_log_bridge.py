"""Historical same-host wall-clock replay. Never verifies live freshness or sends input."""
import argparse
from collections import Counter
from datetime import date,datetime,timedelta,timezone
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

from hs_observer.capture import read_image
from hs_observer.live_log import LogScreenBridge
from hs_observer.log_scope import packet_supported
from hs_observer.replay_sync import seconds,constraints,compatible
from hs_observer.log_model_review import observation
from partial_agent.inference import PartialRecommender

ROOT=Path(__file__).resolve().parent


def offset_timezone(text):
    match=re.fullmatch(r'([+-])(\d{2}):(\d{2})',text)
    if not match or int(match[2])>14 or int(match[3])>59:raise ValueError('Explicit log UTC offset required, e.g. +01:00')
    minutes=(int(match[2])*60+int(match[3]))*(1 if match[1]=='+' else -1)
    if abs(minutes)>14*60:raise ValueError('UTC offset outside supported range')
    return timezone(timedelta(minutes=minutes))


def timed_packets(packets,day,tz):
    views=[];previous=None;rollover=0
    for i,packet in enumerate(packets):
        start=seconds(packet.get('log_time'));end=seconds(packet.get('valid_until_log_time'))
        if not packet_supported(packet) or start is None:continue
        if previous is not None and previous-start>43200:rollover+=1
        elif previous is not None and start<previous:continue
        previous=start
        midnight=datetime.combine(day+timedelta(days=rollover),datetime.min.time(),tzinfo=tz).timestamp()
        if end is not None and end<start and start-end>43200:end+=86400
        views.append(dict(index=i,packet=packet,start=midnight+start,
            end=midnight+end if end is not None and end>start else None,state=observation(packet)))
    return views


def bind_frame(report,views,tz,margin):
    # Python 3.10 accepts only 3 or 6 fractional second digits. Normalize
    # capture timestamps to microsecond precision before parsing on any version.
    timestamp = re.sub(r'(?<=\d{2}:\d{2}:\d{2})[.,](\d+)',
                       lambda match: '.' + match[1][:6].ljust(6, '0'),
                       report['timestamp'], count=1)
    if timestamp.endswith('Z'):
        timestamp = timestamp[:-1] + '+00:00'
    stamp=datetime.fromisoformat(timestamp)
    if stamp.tzinfo is None:raise ValueError('Capture timestamp has no UTC offset')
    clock=stamp.timestamp();facts=constraints(report)
    choices=[v for v in views if v['end'] is not None and v['start']<=clock-margin and clock+margin<v['end']
             and compatible(facts,v['state'])[0]]
    return clock,choices[0] if len(choices)==1 else None


def run(session,options_report,output_root,checkpoint,log_utc_offset,margin=.5,shared_duos=False):
    if not math.isfinite(margin) or margin<0 or margin>10:raise ValueError('Clock margin must be 0..10 seconds')
    session=Path(session);archive=json.loads(Path(options_report).read_text(encoding='utf-8'))
    match=re.search(r'Hearthstone_(\d{4})_(\d{2})_(\d{2})_',archive['source'])
    if not match:raise ValueError('No explicit source log date')
    day=date(*map(int,match.groups()));tz=offset_timezone(log_utc_offset)
    packets=archive['snapshots'];views=timed_packets(packets,day,tz)
    profile=json.loads((session/'session.json').read_text(encoding='utf-8'))['profile']
    bridge=LogScreenBridge(profile=profile,shared_duos=shared_duos);agent=PartialRecommender(checkpoint)
    cursor=0;rows=[];last=-float('inf')
    for path in sorted(session.glob('frame_?????_report.json')):
        report=json.loads(path.read_text(encoding='utf-8'))
        clock,view=bind_frame(report,views,tz,margin)
        if clock<=last:raise ValueError('Non-increasing capture clock')
        last=clock
        while cursor<len(views) and views[cursor]['start']<=clock:
            bridge.ingest([views[cursor]['packet']]);cursor+=1
        image=read_image(path.with_name(path.name.replace('_report.json','.png')))
        state=report['current_observation']
        current=dict(status='fresh_candidate' if view else 'blocked',packet=view['packet'] if view else None,
                     reason=None if view else 'no_unique_historical_interval_with_matching_cards')
        result=bridge.update(state,current,agent,clock,clock,(image.shape[1],image.shape[0]),
            frame_digest=hashlib.sha256(image.tobytes()).hexdigest())
        rows.append(dict(frame_id=path.stem.replace('_report',''),timestamp=report['timestamp'],
            historical_packet_id=view['packet']['packet_id'] if view else None,**result))
    summary=dict(frames=len(rows),statuses=dict(Counter(r['status'] for r in rows)),
        reasons=dict(Counter(r['reason'] for r in rows)),selected_actions=[r['selected']['action'] for r in rows if r.get('selected')],
        mapped_frames=sum(r['historical_packet_id'] is not None for r in rows),
        clock_scope='explicit_log_utc_offset_same_host_clock_assumption_not_live_freshness',
        log_utc_offset=log_utc_offset,clock_margin_seconds=margin,shared_duos=shared_duos,
        full_duos_supported=False,input_sent=False,proves_live_readiness=False)
    output=Path(output_root)/('recorded_bridge_'+uuid.uuid4().hex[:10]);output.mkdir(parents=True,exist_ok=False)
    (output/'report.json').write_text(json.dumps(dict(summary=summary,session=str(session.resolve()),
        options_report=str(Path(options_report).resolve()),frames=rows),ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary));print(output)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',type=Path,required=True);p.add_argument('--options-report',type=Path,required=True)
    p.add_argument('--log-utc-offset',required=True);p.add_argument('--clock-margin',type=float,default=.5)
    p.add_argument('--shared-duos',action='store_true')
    p.add_argument('--checkpoint',type=Path,default=ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt')
    p.add_argument('--output-root',type=Path,default=ROOT/'runs/recorded_log_bridge')
    args=p.parse_args();run(args.session,args.options_report,args.output_root,args.checkpoint,
        args.log_utc_offset,args.clock_margin,args.shared_duos)
