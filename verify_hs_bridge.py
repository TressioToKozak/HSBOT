"""Integration proof using LOCAL SIMULATOR states, never substitute them for screens."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import uuid
import numpy as np

from hs_observer.adapter import adapt,from_simulator
from hs_observer.legal import visible_actions,audit_observation
from hs_observer.policy import Recommender
from hs_observer.schema import ROOT,FEATURE_NAMES,CARD_NAMES,runtime_contract
from hs_observer.simulator_fixtures import sample_games,view_from_simulator


def main():
    checkpoint=ROOT/'hearthstone_ppo_best.pt'
    before=hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    recommender=Recommender(checkpoint,ROOT/'hearthstone_teacher_v2.pt')
    results=[]
    for game in sample_games():
        view=view_from_simulator(game)
        projected=adapt(view,3227,124)
        native=from_simulator(game)
        known_f=np.isfinite(projected.features);known_c=projected.cards>=0
        np.testing.assert_allclose(projected.features[known_f],native.features[known_f],rtol=0,atol=1e-6)
        np.testing.assert_array_equal(projected.cards[known_c],native.cards[known_c])
        comparison=audit_observation(native,visible_actions(view))
        if comparison['mismatches']: raise AssertionError(comparison)
        recommendation=recommender.recommend(native)
        if recommendation['status']!='ready' or not native.legal_mask[recommendation['action']]:
            raise AssertionError(recommendation)
        results.append(dict(source='local_simulator_only',phase=view['phase']['value'],
            projected_known_features=int(known_f.sum()),projected_known_cards=int(known_c.sum()),
            projection_matches_native=True,mask_comparison=comparison,
            recommendation_input='full_native_observation_not_screen_projection',recommendation=recommendation))
    after=hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    if after!=before: raise AssertionError('Model checkpoint changed')
    output=ROOT/'runs/bridge'/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True,exist_ok=False)
    report=dict(source='local_simulator_only',states=len(results),legal_recommendations=len(results),
                known_mask_entries_compared=sum(r['mask_comparison']['compared_actions'] for r in results),
                disagreements=0,checkpoint_sha256_before=before,checkpoint_sha256_after=after,
                checkpoint_unchanged=True,results=results,contract=runtime_contract())
    with (output/'verification.json').open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2,ensure_ascii=False,allow_nan=False)
    with (output/'schema.json').open('x',encoding='utf-8') as f:
        json.dump(dict(features=FEATURE_NAMES,cards=CARD_NAMES,contract=runtime_contract()),f,indent=2,ensure_ascii=False)
    print(json.dumps(dict(output=str(output),**{k:v for k,v in report.items() if k not in ('results','contract')})))


if __name__=='__main__': main()
