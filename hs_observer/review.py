"""Explicit visual review bound to exact pixels; no simulator vectors or masks."""
import copy
import hashlib
import json
import numpy as np
from .knowledge import STATUSES


def frame_hash(frame):
    return hashlib.sha256(np.ascontiguousarray(frame).tobytes()).hexdigest()


def template(frame,knowledge):
    return dict(schema_version=1,frame_sha256=frame_hash(frame),
                instructions='Potwierdz tylko sprawdzone fakty. Nie zmieniaj unknown na zero. Nie podawaj bazowych statystyk zamiast widocznych.',
                reconstruction=copy.deepcopy(knowledge))


def apply_review(frame,knowledge,path):
    payload=json.loads(path.read_text(encoding='utf-8-sig'))
    if payload.get('schema_version')!=1 or payload.get('frame_sha256')!=frame_hash(frame):
        raise ValueError('Review nie pasuje do pikseli analizowanej klatki')
    review=payload['reconstruction']
    if review.get('schema_version')!=2: raise ValueError('Nieznany schemat review')
    allowed={'schema_version','fields','phase','client_version','hero','zones','controls','rules','source',
             'combat_stage','opponent','combat_result','observed_events'}
    if set(review)-allowed: raise ValueError('Review nie moze zawierac tensorow ani maski symulatora')
    def validate(node):
        if isinstance(node,dict):
            if 'status' in node:
                if node['status'] not in STATUSES: raise ValueError('Nieznany status review')
                if node['status']=='confirmed' and node.get('value') is None: raise ValueError('Potwierdzony fakt nie moze byc null')
                if node['status']=='unknown' and node.get('value') is not None: raise ValueError('Nieznany fakt musi byc null')
                node['source']='visual_review_for_exact_frame'
            for item in node.values(): validate(item)
        elif isinstance(node,list):
            for item in node: validate(item)
    def merge(left,right):
        if isinstance(left,dict) and isinstance(right,dict):
            result=copy.deepcopy(left)
            for key,value in right.items(): result[key]=merge(result.get(key),value)
            return result
        return copy.deepcopy(right)
    result=merge(knowledge,review) if payload.get('merge_with_observation') is True else copy.deepcopy(review)
    validate(result)
    result['source']='reviewed_screen'
    return result
