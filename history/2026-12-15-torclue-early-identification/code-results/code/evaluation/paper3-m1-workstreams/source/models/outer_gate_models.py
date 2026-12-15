"""Matched GRU baselines for a bounded client-only observability study."""
import math
import torch
from torch import nn
from torch.nn import functional as F
class OuterGRU(nn.Module):
 def __init__(self,kind,hidden=32):
  super().__init__();self.kind=kind;self.hidden=hidden
  self.gru=nn.GRU(5,hidden,batch_first=True)
  self.head=nn.Linear(hidden,16 if kind=='generative_gru' else 1)
 def forward(self,x):
  h,_=self.gru(x)
  if self.kind=='generative_gru':
   past=torch.cat([torch.zeros_like(h[:,:1]),h[:,:-1]],1)
   pars=self.head(past).reshape(*past.shape[:2],2,8)
   mu=pars[...,:3];ls=pars[...,3:6].clamp(-3,3);fl=pars[...,6:]
   logp=(-0.5*((x[:,:,None,:3]-mu)/ls.exp())**2-ls-0.5*math.log(2*math.pi)).sum(-1)
   flags=x[:,:,None,3:].expand(-1,-1,2,-1)
   logp=logp-F.binary_cross_entropy_with_logits(fl,flags,reduction='none').sum(-1)
   return (logp[:,:,1]-logp[:,:,0]).cumsum(1),logp
  if self.kind=='tandem_order1_gru':
   b,t,d=x.shape
   single=self.head(self.gru(x.reshape(b*t,1,d))[0][:,0]).reshape(b,t)
   if t==1:return single,(single,None)
   windows=torch.stack([x[:,:-1],x[:,1:]],2).reshape(b*(t-1),2,d)
   pairs=self.head(self.gru(windows)[0][:,1]).reshape(b,t-1)
   evidence=torch.cat([single[:,:1],(pairs-single[:,:-1]).cumsum(1)+single[:,:1]],1)
   return evidence,(single,pairs)
  return self.head(h).squeeze(-1),None
 def step(self,event,state=None):
  """One event, fixed-size state; event is a (batch,5) tensor."""
  if state is None:
   state={'hidden':event.new_zeros(1,len(event),self.hidden),'evidence':event.new_zeros(len(event)),'previous':None,'single':None}
  if self.kind=='generative_gru':
   pars=self.head(state['hidden'][0]).reshape(len(event),2,8)
   mu=pars[...,:3];ls=pars[...,3:6].clamp(-3,3)
   lp=(-.5*((event[:,None,:3]-mu)/ls.exp())**2-ls-.5*math.log(2*math.pi)).sum(-1)
   lp-=F.binary_cross_entropy_with_logits(pars[...,6:],event[:,None,3:].expand(-1,2,-1),reduction='none').sum(-1)
   score=state['evidence']+lp[:,1]-lp[:,0]
   _,hidden=self.gru(event[:,None],state['hidden'])
   state=dict(hidden=hidden,evidence=score,previous=None,single=None)
  elif self.kind=='tandem_order1_gru':
   sh,_=self.gru(event[:,None]);single=self.head(sh[:,0]).squeeze(-1)
   if state['previous'] is None:score=single
   else:
    ph,_=self.gru(torch.stack([state['previous'],event],1))
    pair=self.head(ph[:,1]).squeeze(-1)
    score=state['evidence']+pair-state['single']
   state=dict(hidden=state['hidden'],evidence=score,previous=event,single=single)
  else:
   h,hidden=self.gru(event[:,None],state['hidden']);score=self.head(h[:,0]).squeeze(-1)
   state=dict(hidden=hidden,evidence=score,previous=None,single=None)
  return score,state

def objective(model,x,lengths,labels,weights):
 scores,aux=model(x);t=x.shape[1];mask=torch.arange(t)[None,:]<lengths[:,None]
 def avg(v):return (v*mask).sum(1)/lengths
 if model.kind=='generative_gru':
  selected=aux.gather(2,labels.long()[:,None,None].expand(-1,t,1)).squeeze(-1)
  loss=avg(-selected)
 elif model.kind=='tandem_order1_gru':
  single,pairs=aux
  loss=avg(F.binary_cross_entropy_with_logits(single,labels[:,None].expand_as(single),reduction='none'))
  if pairs is not None:
   pmask=mask[:,1:];pl=F.binary_cross_entropy_with_logits(pairs,labels[:,None].expand_as(pairs),reduction='none')
   loss=loss+(pl*pmask).sum(1)/(lengths-1).clamp_min(1)
  loss=loss+avg((torch.sigmoid(scores)-labels[:,None]).abs())
 else:loss=avg(F.binary_cross_entropy_with_logits(scores,labels[:,None].expand_as(scores),reduction='none'))
 return (loss*weights).sum()/weights.sum()
