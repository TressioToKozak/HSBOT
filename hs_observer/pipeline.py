"""Shared single-frame and temporal inference gate."""
import copy
from time import perf_counter
import numpy as np
from .adapter import adapt
from .legal import visible_actions,audit_observation


def tracked_report(frame,raw,knowledge,recommender,tracker,timestamp,frame_id,source,regions,reference_size,partial_agent=None,*,timings=None):
    metadata=recommender.metadata if recommender is not None else dict(num_features=3227,num_cards=124)
    baseline=adapt(knowledge,metadata['num_features'],metadata['num_cards'])
    merged=tracker.update(knowledge,timestamp,frame_id)
    partial=adapt(merged,metadata['num_features'],metadata['num_cards'])
    if tracker.conflicts: partial.blockers.append('tracker_unresolved_conflicts')
    actions=visible_actions(merged)
    comparison=audit_observation(partial,actions)
    memory=tracker.summary()
    memory.update(additional_known_features=int((np.isfinite(partial.features)&~np.isfinite(baseline.features)).sum()),
                  additional_known_cards=int(((partial.cards>=0)&(baseline.cards<0)).sum()),
                  stateless_known_features=int(np.isfinite(baseline.features).sum()),
                  stateless_known_cards=int((baseline.cards>=0).sum()))
    report=dict(timestamp=timestamp,source=source,state=raw,reconstruction=merged,
                current_observation=copy.deepcopy(knowledge),tracker=memory,
                regions=regions,reference_size=reference_size,visible_actions=actions,
                legal_comparison=comparison,adapter=partial.summary(),
                recommendation=recommender.recommend(partial) if recommender is not None else
                    dict(status='disabled',action=None,reason='Stary model nie jest wymagany w trybie partial'),
                model=dict(loaded=recommender is not None,checkpoint=recommender.path if recommender is not None else None))
    if partial_agent is not None:
        from partial_agent.observation import encode,HISTORY
        history=getattr(tracker,'partial_policy_history',[])
        history.append(encode(merged));tracker.partial_policy_history=history[-HISTORY:]
        report['legacy_recommendation']=report['recommendation']
        if timings is None:
            result=partial_agent.recommend(merged,tracker.partial_policy_history,conflicts=bool(tracker.conflicts))
            scores=None
        else:
            start=perf_counter()
            scores=partial_agent.logits(tracker.partial_policy_history)
            timings['ai_inference']=perf_counter()-start
            start=perf_counter()
            result=partial_agent.recommend(merged,tracker.partial_policy_history,
                conflicts=bool(tracker.conflicts),scores=scores)
        report['recommendation']=result
        report['partial_policy']=dict(checkpoint=partial_agent.path,format_version=1,**result.get('input',{}))
        report['model']['legacy_checkpoint']=report['model']['checkpoint']
        report['model']['checkpoint']=partial_agent.path
        report['model']['loaded']=True
        report['model']['active_agent']='partial_bc_v1'
        from partial_agent.proposals import diagnose
        report['move_report']=diagnose(partial_agent,merged,tracker.partial_policy_history,result,bool(tracker.conflicts),scores=scores)
        if timings is not None:
            timings['ai_validation_and_ranking']=perf_counter()-start
    return report
