from pathlib import Path
import numpy as np
import torch
from hs_observer.knowledge import known
from hs_observer.schema import runtime_contract
from hs_observer.legal import visible_actions,compare_masks
from .model import PartialPolicy
from .observation import encode,stack_history,HISTORY,DENSE,TOKENS


class PartialRecommender:
    def __init__(self,path):
        self.path=str(Path(path).resolve())
        checkpoint=torch.load(path,map_location='cpu',weights_only=True)
        if checkpoint.get('format_version')!=1 or checkpoint['schema']!=dict(history=HISTORY,dense=DENSE,tokens=TOKENS):
            raise ValueError('Unsupported partial observation schema')
        contract=runtime_contract()
        if not contract['valid'] or checkpoint['contract']['catalog_sha256']!=contract['catalog_sha256']:
            raise ValueError('Partial model/catalog contract mismatch')
        self.contract=contract
        self.model=PartialPolicy();self.model.load_state_dict(checkpoint['model'],strict=True);self.model.eval()
        torch.set_num_threads(1)

    def logits(self,history):
        ids,dense,length=stack_history(history)
        if length<1: raise ValueError('Empty partial history')
        with torch.inference_mode():
            logits=self.model(torch.from_numpy(ids).unsqueeze(0),torch.from_numpy(dense).unsqueeze(0),torch.tensor([length]))[0]
        if not torch.isfinite(logits).all(): raise ValueError('Invalid student logits')
        return logits

    def recommend(self,state,history,native_mask=None,conflicts=False,*,scores=None):
        visible=visible_actions(state)
        version=state.get('client_version',{})
        summary=dict(history_length=min(len(history),HISTORY),unknown_card_tokens=int((history[-1][0]==1).sum()) if history else TOKENS,
                     requires_full_taverngym_observation=False,analysis_performed=False)
        summary['missing_legal_information']=[f'rules.{key}' for key in ('needs_action','pending','action_cap_reached','skipping')
                                              if not known(state.get('rules',{}).get(key,{}))]
        def blocked(reason): return dict(status='blocked',action=None,reason=reason,agent='partial_bc_v1',input=summary)
        if conflicts: return blocked('Sprzecznosci w trackerze wymagaja wyjasnienia')
        if known(version) and version['value']!=self.contract['client_version']:
            return blocked('Niezgodna wersja rzeczywistej gry i kontraktu akcji')
        if not history: return blocked('Brak obserwacji do analizy')
        if scores is None:
            scores=self.logits(history)
        summary['analysis_performed']=True
        if native_mask is not None:
            mask=np.asarray(native_mask)
            comparison=compare_masks(visible,mask)
            if comparison['mismatches']: return blocked('Niezgodnosc maski natywnej i widocznych warunkow')
            source='local_simulator_native_oracle_not_screen'
        else:
            mask=np.asarray(visible['values'],dtype=np.int8)==1
            source='confirmed_visible_constraints'
            if not mask.any(): return blocked('Brak potwierdzonych legalnych akcji; potrzebne pewne sloty, faza i warunki dostepnosci akcji')
            if not known(version): return blocked('Legalnosc wymaga potwierdzenia wersji i semantyki akcji')
        if mask.shape!=(245,) or mask.dtype!=np.bool_ or not mask.any(): return blocked('Brak dostepnej legalnej akcji')
        if native_mask is None:
            from .proposals import rank_actions
            selection=rank_actions(scores,state,self.contract,conflicts)
            chosen=selection['selected']
            if chosen is None or not mask[chosen['action']]:return blocked(selection['reason'])
            action=chosen['action']
        else:
            logits=scores.masked_fill(~torch.from_numpy(mask),-torch.inf)
            action=int(logits.argmax())
        if not mask[action]: raise AssertionError('Illegal partial action escaped mask')
        import taverngym
        return dict(status='ready',action=action,name=taverngym.action_name(action),agent='partial_bc_v1',
                    legality_source=source,confirmed_legal_actions=int(mask.sum()),input=summary,
                    reason='Student BC z czesciowej historii; wybor wylacznie z potwierdzonych akcji')
