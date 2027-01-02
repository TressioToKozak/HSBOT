"""Diagnostic proposals are NEVER executable recommendations.

The original execution gate is deliberately independent and unchanged.
Logits are preferences, not recognition confidence or calibrated probabilities.
"""
import torch
import taverngym
from hs_observer.knowledge import known
from hs_observer.legal import visible_actions


def assess(state, action, actions=None, *, action_contracts=None):
    from hs_observer.play_validation import check_play
    actions=visible_actions(state) if actions is None else actions
    value=actions['values'][action]
    from hs_observer.client_actions import current_contract
    client=current_contract(state,action) if action_contracts is None else action_contracts.get(action)
    client_confirmed=bool(client and client['status']=='confirmed' and action!=0 and value!=0)
    if client_confirmed:
        return dict(status='confirmed',reason=client['reason'],missing=[],specific_play_validation=check_play(state,action),
                    scope='confirmed_client_ui_contract',client_contract=client)
    missing=[]
    def require(path,reading):
        if not known(reading):missing.append(path)
    rules=state.get('rules',{})
    if value==-1:
        require('phase',state.get('phase',{}))
        for key in ('needs_action','pending'):require('rules.'+key,rules.get(key,{}))
        if action in (1,3):
            name={1:'refresh',3:'upgrade'}[action]
            require('fields.gold',state.get('fields',{}).get('gold',{}))
            require('fields.'+name+'_price',state.get('fields',{}).get(name+'_price',{}))
            require('controls.'+name+'.enabled',state.get('controls',{}).get(name,{}).get('enabled',{}))
        area,slot=None,None
        if 8<=action<16:area,slot='shop',action-8
        elif 16<=action<23:area,slot='board',action-16
        elif 46<=action<126:area,slot='hand',(action-46)//8
        if area:
            matches=[c for c in state.get('zones',{}).get(area,{}).get('cards',[]) if known(c.get('slot',{})) and c['slot']['value']==slot]
            if len(matches)!=1:missing.append(f'zones.{area}.slot[{slot}].confirmed_position')
            else:
                card=matches[0];require(f'zones.{area}.slot[{slot}].present',card.get('present',{}))
                if area in ('hand','shop'):
                    require(f'zones.{area}.slot[{slot}].cost',card.get('cost',{}))
                    require(f'zones.{area}.slot[{slot}].kind',card.get('kind',{}))
                require(f'zones.{area}.slot[{slot}].locked',card.get('locked',{}))
            if area in ('hand','shop'):require('fields.gold',state.get('fields',{}).get('gold',{}))
            if area=='shop':require('zones.hand.count',state.get('zones',{}).get('hand',{}).get('count',{}))
            if area=='hand':require('zones.board.count',state.get('zones',{}).get('board',{}).get('count',{}))
        if 30<=action<46:missing.append(f'zones.choice.slot[{action-30}].availability_and_mapping')
        if action in (4,5):missing.append(f'hero.powers[{action-4}].availability_cost_and_targets')
    return dict(status={-1:'unknown',0:'illegal',1:'confirmed'}[value],
                reason=actions['reasons'][action],missing=missing,specific_play_validation=check_play(state,action),scope='partial_native_action_constraints')


def ui_choices(state):
    choices=[]
    phase=state.get('phase',{})
    if known(phase) and phase['value']=='shopping':
        choices.append(dict(action=0,name='WaitUntilCombat',model_name='EndTurn',
            status='confirmed',scope='read_only_client_behaviour',
            reason='Mozna poczekac na koniec zakupow; nie ma klikniecia EndTurn ani dowodu natywnej maski'))
    elif known(phase) and phase['value']=='combat':
        choices.append(dict(action=0,name='ObserveCombat',model_name='EndTurn',status='confirmed',
            scope='read_only_client_behaviour',reason='Potwierdzona walka: tylko dalsza obserwacja, bez wejscia'))
    from hs_observer.client_actions import current_contract
    freeze_contract=current_contract(state,2)
    if visible_actions(state)['values'][2]==1 or (freeze_contract and freeze_contract['status']=='confirmed'):
        choices.append(dict(action=2,name='Freeze',model_name='Freeze',status='confirmed',
            scope='calibrated_client_button',reason='Biezacy aktywny przycisk z potwierdzonym kosztem 0'))
    return choices


def rank_actions(scores,state,contract,conflicts=False):
    """Rank all actions once; UI fallbacks are considered after active moves.

    This is an advisory selector, never an input transport or a native oracle.
    Unknown client semantics cannot authorize an active native action.
    """
    if not isinstance(scores,torch.Tensor) or scores.shape!=(245,) or not torch.isfinite(scores).all():
        raise ValueError('Nieprawidlowe logity modelu')
    scores=scores.detach().cpu()
    order=torch.argsort(scores,descending=True,stable=True).tolist()
    visible=visible_actions(state)
    version=state.get('client_version',{})
    matching=known(version) and version['value']==contract.get('client_version')
    from hs_observer.client_actions import contracts
    action_contracts = {}
    if state.get('client_evidence_frame'):
        for entry in contracts(state):
            key = entry['action']
            # Ambiguous entries have the same meaning as current_contract returning None.
            action_contracts[key] = None if key in action_contracts else entry
    rows=[]
    for rank,action in enumerate(order,1):
        assessment=assess(state,action,visible,action_contracts=action_contracts)
        accepted=assessment['status']=='confirmed' and action not in (0,2)
        reason=assessment['reason']
        if action in (0,2):
            accepted=False;reason+='; zachowanie UI oceniane dopiero po aktywnych ruchach'
        elif accepted and not matching and assessment.get('scope')!='confirmed_client_ui_contract':
            accepted=False;reason+='; niepotwierdzona zgodnosc wersji/semantyki klienta'
        if conflicts:
            accepted=False;reason+='; sprzecznosci trackera'
        rows.append(dict(rank=rank,action=action,name=taverngym.action_name(action),logit=float(scores[action]),
                         legality=assessment['status'],missing=assessment['missing'],reason=reason,
                         outcome='eligible_active' if accepted else 'rejected',
                         scope=assessment.get('scope'),client_contract=assessment.get('client_contract'),
                         specific_play_validation=assessment['specific_play_validation']))
    active=next((r for r in rows if r['outcome']=='eligible_active'),None)
    choices=ui_choices(state)
    fallback=max(choices,key=lambda c:float(scores[c['action']])) if choices and not conflicts else None
    selected=None
    if active:
        selected=dict(active,scope='confirmed_client_ui_contract' if active.get('client_contract') else 'confirmed_visible_constraints',status='diagnostic_legal_action',executable=False)
    elif fallback:
        selected=dict(fallback,logit=float(scores[fallback['action']]),status='diagnostic_legal_ui_proposal',
                      rank=order.index(fallback['action'])+1,executable=False)
    phase=state.get('phase',{})
    complete=known(phase) and phase['value']=='game_over'
    return dict(ranking=rows,selected=selected,active_candidates=sum(r['outcome']=='eligible_active' for r in rows),
                ui_candidates=choices,status='complete' if complete else 'selected' if selected else 'blocked',
                reason='Mecz zakonczony' if complete else selected['reason'] if selected else
                    'Brak potwierdzonego ruchu lub zachowania UI; kontynuuj obserwacje',
                ranking_count=len(rows),execution_allowed=False)


def diagnose(agent,state,history,execution_result,conflicts=False,*,scores=None):
    result=dict(raw_proposal=None,raw_legality=None,verified_ui_subset_proposal=None,
                ui_choices=ui_choices(state),execution_allowed=False,
                execution_gate=dict(status=execution_result.get('status'),reason=execution_result.get('reason')),
                note='Propozycja diagnostyczna nie jest poleceniem wykonania')
    if not history:
        result['analysis_error']='Brak historii obserwacji';return result
    try:
        if scores is None:
            scores=agent.logits(history)
        if not isinstance(scores,torch.Tensor) or scores.shape!=(245,) or not torch.isfinite(scores).all():
            raise ValueError('Nieprawidlowe logity modelu')
        scores=scores.detach().cpu()
        ranking=torch.argsort(scores,descending=True,stable=True).tolist()
        action=int(ranking[0])
        result['raw_proposal']=dict(status='unverified_proposal',action=action,name=taverngym.action_name(action),
            logit=float(scores[action]),top5=[dict(action=i,name=taverngym.action_name(i),logit=float(scores[i])) for i in ranking[:5]],
            executable=False,reason='Argmax bez maski; legalnosc i cel sprawdzane osobno')
        result['raw_legality']=assess(state,action)
        result['selection']=rank_actions(scores,state,getattr(agent,'contract',{}),conflicts)
        # Human masks / simulator oracles do not enter this UI subset.
        if result['ui_choices'] and not conflicts:
            chosen=max(result['ui_choices'],key=lambda c:float(scores[c['action']]))
            result['verified_ui_subset_proposal']=dict(chosen,status='diagnostic_legal_ui_proposal',
                logit=float(scores[chosen['action']]),executable=False,
                candidate_count=len(result['ui_choices']),
                reason=chosen['reason']+'; ranking BC tylko wsrod wskazanego podzbioru')
        if conflicts:result['analysis_warning']='Sprzecznosci trackera; propozycja surowa nieweryfikowana, bez wyboru podzbioru'
    except (ValueError,TypeError,RuntimeError) as error:
        result['analysis_error']=str(error)
    return result
