"""Short-lived family sightings. No inferred physical instance or action success."""
import copy
import math


class CardMotionMemory:
    def __init__(self,horizon=4.0,max_gap=1.5):
        self.horizon=horizon;self.max_gap=max_gap;self.rows=[];self.source=None;self.last=None

    def update(self,sightings,seconds,source,phase):
        valid=isinstance(seconds,(int,float)) and math.isfinite(seconds)
        reset=(not valid or not source or phase!='shopping' or self.source!=source or
               (self.last is not None and (seconds<=self.last or seconds-self.last>self.max_gap)))
        if reset:self.rows=[]
        self.source=source;self.last=seconds if valid else None
        if not valid or not source or phase!='shopping':
            return dict(status='unknown',sightings=[],links=[],executable=False,reason='Invalid timing, source or phase')
        self.rows=[r for r in self.rows if 0<seconds-r['video_or_monotonic_seconds']<=self.horizon]
        current=[];links=[]
        for sighting in sightings:
            if not sighting.get('family_id'):continue
            row=dict(copy.deepcopy(sighting),video_or_monotonic_seconds=seconds,recording_source=source)
            prior=[r for r in self.rows if r['family_id']==row['family_id'] and r.get('area')!=row.get('area')]
            if prior:
                latest=max(r['video_or_monotonic_seconds'] for r in prior)
                possible=[r for r in prior if r['video_or_monotonic_seconds']==latest]
                links.append(dict(family_id=row['family_id'],before=possible[0] if len(possible)==1 else None,
                    before_candidates=possible,ambiguous=len(possible)>1,after=row,status='uncertain',
                    physical_instance=None,hand_slot=None,action=None,executable=False,
                    reason='Same family seen across areas; duplicates, ownership and causal action unresolved'))
            current.append(row)
        self.rows.extend(current)
        return dict(status='observed_family_history',sightings=copy.deepcopy(self.rows),links=links,
                    executable=False,reset=reset)
