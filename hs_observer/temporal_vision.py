"""Consecutive *current* HUD evidence; missing pixels never inherit certainty."""
import copy


def strong_current_gold(reading):
    """Three current OCR segmentation variants, not a remembered budget.

    Weak or conflicting readings still need consecutive frames. Confidence is
    an OCR score, not a calibrated probability. No gold-cap rule is assumed.
    """
    value=reading.get('value')
    if reading.get('source')!='frame_hud_white_ocr' or reading.get('retained_from_memory') or not isinstance(value,list) or len(value)!=2:return False
    expected='/'.join(map(str,value))
    votes=[e for e in reading.get('evidence',[]) if e.get('method')=='white_glyphs' and e.get('psm') in (6,7,8)]
    return len(votes)==3 and {e['psm'] for e in votes}=={6,7,8} and all(e.get('valid') and e.get('text')==expected and e.get('confidence',-1)>=35 for e in votes) and sum(e.get('confidence',-1)>=90 for e in votes)>=2


class TemporalVision:
    def __init__(self):
        self.previous={};self.phase=None

    def update(self,raw):
        raw=copy.deepcopy(raw)
        phase=raw.get('phase',{}).get('value')
        if phase!=self.phase: self.previous={}
        self.phase=phase
        for name in ('gold','armor','tavern','refresh_price','upgrade_price','freeze_price'):
            reading=raw.get('fields',{}).get(name)
            if not reading: continue
            value=reading.get('value');prior=self.previous.get(name)
            if value is None:
                self.previous.pop(name,None);continue
            count=prior[1]+1 if prior and prior[0]==value else 1
            self.previous[name]=(copy.deepcopy(value),count)
            reading['temporal_evidence']=dict(consecutive=count,current_frame_observed=True)
            if reading.get('status') in ('observed','candidate'):
                snapshot=name=='gold' and strong_current_gold(reading)
                reading['status']='observed' if count>=2 or snapshot else 'candidate'
                reading['temporal_evidence']['strong_current_snapshot']=snapshot
                reading['reason']+='; '+('trzy zgodne segmentacje OCR biezacego zlota' if snapshot else 'potwierdzone w kolejnych klatkach' if count>=2 else 'oczekiwanie na kolejna zgodna klatke')
        return raw
