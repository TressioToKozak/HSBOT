"""Inference only, strict checkpoint loading, no optimizer or training."""
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .adapter import PartialObservation,from_simulator


class Policy(nn.Module):
    def __init__(self, metadata):
        super().__init__()
        self.embedding=nn.Embedding(metadata['card_vocab'],metadata['embed_size'])
        size=metadata['num_features']+metadata['num_cards']*metadata['embed_size']
        self.network=nn.Sequential(nn.Linear(size,256),nn.ReLU(),nn.Linear(256,128),
                                   nn.ReLU(),nn.Linear(128,metadata['num_actions']))
        self.value=nn.Sequential(nn.Linear(size,128),nn.ReLU(),nn.Linear(128,1))

    def forward(self, features, cards):
        return self.network(torch.cat((features,self.embedding(cards).flatten(1)),dim=1))


class Recommender:
    def __init__(self, checkpoint, metadata):
        # Legacy local teacher contains numpy normalization arrays. Never download or
        # accept untrusted checkpoints here: this compatibility load uses pickle.
        self.metadata=torch.load(Path(metadata),map_location='cpu',weights_only=False)
        weights=torch.load(Path(checkpoint),map_location='cpu',weights_only=True)
        self.model=Policy(self.metadata)
        self.model.load_state_dict(weights['model'],strict=True)
        self.model.eval()
        torch.set_num_threads(1)
        self.mean=np.asarray(self.metadata['feature_mean'],dtype=np.float32)
        self.std=np.asarray(self.metadata['feature_std'],dtype=np.float32)
        if (self.mean.shape != (self.metadata['num_features'],) or self.std.shape != self.mean.shape
                or not np.isfinite(self.mean).all() or not np.isfinite(self.std).all() or (self.std<=0).any()):
            raise ValueError('Nieprawidlowa normalizacja checkpointu')
        self.path=str(Path(checkpoint).resolve())

    def recommend(self, observation):
        if not observation.complete:
            return dict(status='blocked',action=None,reason=observation.summary()['reason'])
        m=self.metadata
        if (observation.features.shape != (m['num_features'],) or observation.cards.shape != (m['num_cards'],)
                or observation.legal_mask.shape != (m['num_actions'],)
                or observation.legal_mask.dtype != np.bool_
                or observation.cards.dtype.kind not in 'iu'
                or (observation.cards>=m['card_vocab']).any()):
            return dict(status='blocked',action=None,reason='Niezgodna obserwacja, indeksy kart lub maska')
        # Same normalization as training, applied only after rejecting unknown values.
        features=np.clip((np.clip(observation.features,-10,10)-self.mean)/self.std,-5,5)
        with torch.inference_mode():
            logits=self.model(torch.from_numpy(features).unsqueeze(0),
                              torch.from_numpy(observation.cards).long().unsqueeze(0))[0]
            if not torch.isfinite(logits).all(): raise ValueError('Nieskonczone logity')
            logits=logits.masked_fill(~torch.from_numpy(observation.legal_mask),-torch.inf)
            action=int(logits.argmax())
        import taverngym
        return dict(status='ready',action=action,name=taverngym.action_name(action),
                    reason='Argmax PPO z przekazanej pelnej obserwacji i maski')

    def simulator_smoke(self):
        """Separate compatibility test; never use a simulated state for a screenshot."""
        import taverngym
        m=self.metadata
        if (taverngym.OBS_FLOATS,taverngym.OBS_CARDS,taverngym.N_ACTIONS) != (m['num_features'],m['num_cards'],m['num_actions']):
            raise ValueError('Model nie pasuje do zainstalowanego symulatora')
        game=taverngym.Game(seed=98641)
        observation=from_simulator(game,0)
        result=self.recommend(observation)
        if not observation.legal_mask[result['action']]: raise AssertionError('Nielegalna rekomendacja')
        return dict(source='simulator_only',checkpoint=self.path,result=result)
