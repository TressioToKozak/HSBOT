"""Offline interval alignment. Entire-fragment calibration never grants live input."""
import json
import math
from .knowledge import known
from .log_model_review import observation


def seconds(text):
    if not isinstance(text,str):return None
    try:
        h,m,s=text.split(':');h,m,s=int(h),int(m),float(s)
        if not 0<=h<24 or not 0<=m<60 or not 0<=s<60:return None
        return h*3600+m*60+s
    except (ValueError,TypeError):return None


def constraints(report):
    state=report['current_observation'];ids=[];counts=[]
    for area in ('shop','board','hand'):
        zone=state.get('zones',{}).get(area,{})
        if known(zone.get('complete',{})) and zone['complete']['value'] is True and known(zone.get('count',{})):
            counts.append((area,zone['count']['value']))
        for c in zone.get('cards',[]):
            identity=c.get('identity',{})
            if not known(identity):identity=c.get('family',{})
            if known(c.get('slot',{})) and known(identity) and not identity.get('retained_from_memory'):
                ids.append((area,c['slot']['value'],identity['value']))
    return dict(ids=sorted(ids),counts=sorted(counts))


def compatible(facts,state):
    matched=0
    for area,slot,identity in facts['ids']:
        cards=[c for c in state['zones'][area]['cards'] if c['slot']['value']==slot]
        if len(cards)!=1 or cards[0]['identity']['value']!=identity:return False,0
        matched+=1
    for area,count in facts['counts']:
        log_count=state['zones'][area]['count']
        if known(log_count) and log_count['value']!=count:return False,0
    return True,matched


def intersect(left,right):
    result=[]
    for a,b in left:
        for c,d in right:
            lo,hi=max(a,c),min(b,d)
            if lo<hi:result.append((lo,hi))
    merged=[]
    for lo,hi in sorted(result):
        if merged and lo<=merged[-1][1]:merged[-1]=(merged[-1][0],max(hi,merged[-1][1]))
        else:merged.append((lo,hi))
    return merged


def different_states(left,right):
    a={(area,slot):value for area,slot,value in left['ids']};b={(area,slot):value for area,slot,value in right['ids']}
    counts_a=dict(left['counts']);counts_b=dict(right['counts'])
    return any(a[k]!=b[k] for k in a.keys()&b.keys()) or any(counts_a[k]!=counts_b[k] for k in counts_a.keys()&counts_b.keys())


def synchronize(reports,packets):
    frames=[];video_sources=set();last=-1
    for report in reports:
        video=report.get('video_observation',{});v=video.get('video_seconds')
        if type(v) not in (int,float) or not math.isfinite(v) or v<=last or not video.get('video_source'):
            return dict(status='blocked',reason='Missing or non-increasing video clock',bindings=[],executable=False)
        last=v;video_sources.add(video['video_source'])
        frames.append((report,v,constraints(report)))
    if len(video_sources)!=1:return dict(status='blocked',reason='Mixed video sources',bindings=[],executable=False)
    groups={}
    for packet in packets:
        start,end=seconds(packet.get('log_time')),seconds(packet.get('valid_until_log_time'))
        if packet.get('mode')!='GT_BATTLEGROUNDS' or packet.get('complete') is not True or start is None or end is None:continue
        if end<start and start-end>43200:end+=86400
        if end<=start:continue
        key=(packet.get('source_id'),packet['game'])
        if not key[0]:continue
        groups.setdefault(key,[]).append((packet,start,end,observation(packet)))
    hypotheses=[]
    for key,views in groups.items():
        offsets=None;anchor_facts=[];anchors=[];rejected=False
        for report,v,facts in frames:
            phase=report['current_observation'].get('phase',{})
            if not known(phase) or phase['value']!='shopping' or len(facts['ids'])<2:continue
            possible=[(start-v,end-v) for packet,start,end,state in views if compatible(facts,state)[0]]
            if not possible:rejected=True;break
            offsets=possible if offsets is None else intersect(offsets,possible)
            if not offsets:rejected=True;break
            anchor_facts.append(facts);anchors.append(report['video_observation']['frame_index'])
        distinct=any(different_states(a,b) for a in anchor_facts for b in anchor_facts)
        if not rejected and offsets and distinct:
            hypotheses.append(dict(source_id=key[0],game=key[1],offset_intervals=offsets,anchor_frames=anchors,views=views))
    if len(hypotheses)!=1:
        return dict(status='blocked',reason='No unique game/time alignment with two distinct visual states',
                    game_hypotheses=len(hypotheses),bindings=[],executable=False)
    hypothesis=hypotheses[0];bindings=[]
    for report,v,facts in frames:
        possible=set();covered=True
        for lo,hi in hypothesis['offset_intervals']:
            choices=[packet for packet,start,end,state in hypothesis['views'] if start<=v+lo and v+hi<=end and compatible(facts,state)[0]]
            if len(choices)!=1:covered=False
            possible.update(p['packet_id'] for p in choices)
        selected=next(iter(possible)) if covered and len(possible)==1 else None
        bindings.append(dict(frame_index=report['video_observation']['frame_index'],video_seconds=v,packet_id=selected,
            status='consistent_historical_binding' if selected is not None else 'ambiguous_or_invalid_interval',executable=False))
    return dict(status='consistent_historical_alignment',source_id=hypothesis['source_id'],game=hypothesis['game'],
        offset_intervals=hypothesis['offset_intervals'],offset_scope='log_seconds_of_day_minus_video_seconds_not_UTC',
        anchor_frames=hypothesis['anchor_frames'],bindings=bindings,executable=False,proves_live_readiness=False,
        calibration_scope='offline_entire_fragment_not_online_validation')
