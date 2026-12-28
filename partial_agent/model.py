import torch
from torch import nn
from .observation import TOKENS,VOCAB,DENSE,HISTORY


class PartialPolicy(nn.Module):
    def __init__(self):
        super().__init__()
        self.embedding=nn.Embedding(VOCAB,8)
        self.encoder=nn.Sequential(nn.Linear(TOKENS*8+DENSE,128),nn.ReLU())
        self.memory=nn.GRU(128,64,batch_first=True)
        self.actor=nn.Linear(64,245)

    def forward(self,ids,dense,lengths):
        embeddings=self.embedding(ids).flatten(2)
        encoded=self.encoder(torch.cat([embeddings,dense],dim=-1))
        sequence,_=self.memory(encoded)
        last=sequence[torch.arange(len(lengths),device=lengths.device),lengths-1]
        return self.actor(last)
