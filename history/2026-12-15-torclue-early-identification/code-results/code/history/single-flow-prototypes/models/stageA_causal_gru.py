#!/usr/bin/env python3
"""Stage A causal GRU baseline for Paper#3 RQ1."""
from __future__ import annotations
import argparse,csv,gzip,hashlib,json,math,random
from collections import defaultdict
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence
from torch.utils.data import DataLoader,Dataset
BUDGETS=(16,32,64,128,256)
def stable_bucket(s,seed): return int(hashlib.sha256(f'{seed}:{s}'.encode()).hexdigest()[:8],16)%100
def parse_args():
 p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--events-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,default=42);p.add_argument('--epochs',type=int,default=8);p.add_argument('--batch-size',type=int,default=256);p.add_argument('--hidden',type=int,default=64);p.add_argument('--lr',type=float,default=1e-3);p.add_argument('--device',default='cuda');return p.parse_args()
def load_manifest(path):
 out={}
 with path.open(encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f):out[r['candidate_id']]=r
 return out
def filter_direction(events_dir,metadata,direction):
 seq=defaultdict(list)
 for p in sorted(events_dir.glob('events_*.jsonl.gz')):
  with gzip.open(p,'rt',encoding='utf-8') as f:
   for line in f:
    if not line.strip():continue
    e=json.loads(line);cid=e.get('candidate_id','')
    if cid not in metadata or e.get('direction')!=direction:continue
    seq[cid].append(e)
 out={}
 for cid,events in seq.items():
  events.sort(key=lambda e:int(e.get('event_index',0)));prev=None;rows=[]
  for e in events:
   ts=float(e.get('capture_timestamp',0.0));iat=0.0 if prev is None else max(0.0,ts-prev);prev=ts
   rows.append([math.log1p(float(e.get('frame_length',0) or 0)),math.log1p(float(e.get('payload_length',0) or 0)),math.log1p(iat*1000.0),float(e.get('fin_seen',0) or 0),float(e.get('rst_seen',0) or 0)])
  if rows:out[cid]=np.asarray(rows,dtype=np.float32)
 return out
class PrefixDataset(Dataset):
 def __init__(self,items,budgets,seed):self.items=items;self.budgets=budgets;self.seed=seed
 def __len__(self):return len(self.items)
 def __getitem__(self,i):
  cid,seq,label=self.items[i];rng=random.Random(self.seed+i+len(seq));choices=[b for b in self.budgets if b<=len(seq)] or [len(seq)];n=rng.choice(choices);return seq[:n],label
def collate(batch):
 seqs,labels=zip(*batch);lengths=torch.tensor([len(x) for x in seqs],dtype=torch.long);mx=max(lengths).item();x=torch.zeros(len(seqs),mx,5,dtype=torch.float32)
 for i,s in enumerate(seqs):x[i,:len(s)]=torch.from_numpy(s)
 return x,lengths,torch.tensor(labels,dtype=torch.float32)
class CausalGRU(nn.Module):
 def __init__(self,hidden):super().__init__();self.gru=nn.GRU(5,hidden,batch_first=True);self.head=nn.Linear(hidden,1)
 def forward(self,x,lengths):
  packed=pack_padded_sequence(x,lengths.cpu(),batch_first=True,enforce_sorted=False);_,h=self.gru(packed);return self.head(h[-1]).squeeze(-1)
def score(model,seqs,device):
 model.eval();out=[]
 with torch.no_grad():
  for i in range(0,len(seqs),512):
   batch=seqs[i:i+512];lengths=torch.tensor([len(x) for x in batch],dtype=torch.long);mx=max(lengths).item();x=torch.zeros(len(batch),mx,5,device=device)
   for j,s in enumerate(batch):x[j,:len(s)]=torch.from_numpy(s).to(device)
   out.extend(torch.sigmoid(model(x,lengths.to(device))).cpu().numpy().tolist())
 return np.asarray(out)
def threshold(ys,scores,target=.01):
 neg=np.sort(scores[ys==0]);
 if len(neg)==0:return float('nan')
 allowed=int(math.floor(target*len(neg)));return float(neg[max(0,len(neg)-allowed-1)])
def main():
 a=parse_args();random.seed(a.seed);np.random.seed(a.seed);torch.manual_seed(a.seed);torch.cuda.manual_seed_all(a.seed)
 a.output.mkdir(parents=True,exist_ok=True);(a.output/'checkpoints').mkdir(exist_ok=True);device=torch.device(a.device if a.device=='cpu' or torch.cuda.is_available() else 'cpu')
 metadata=load_manifest(a.manifest);metrics=[];pred_path=a.output/'stageA_predictions.jsonl.gz';pred=gzip.open(pred_path,'wt',encoding='utf-8')
 wrappers=sorted({r['wrapper'] for r in metadata.values()})
 for direction in ('up','down'):
  seq=filter_direction(a.events_dir,metadata,direction)
  for test_wrapper in wrappers:
   test_ids=[cid for cid,r in metadata.items() if r['wrapper']==test_wrapper and cid in seq];source_ids=[cid for cid,r in metadata.items() if r['wrapper']!=test_wrapper and cid in seq]
   train_ids=[cid for cid in source_ids if stable_bucket(cid,a.seed)<60];cal_ids=[cid for cid in source_ids if 60<=stable_bucket(cid,a.seed)<80]
   if not train_ids or not cal_ids or not test_ids:continue
   train_items=[(cid,seq[cid],int(metadata[cid]['condition']=='top')) for cid in train_ids]
   model=CausalGRU(a.hidden).to(device);opt=torch.optim.AdamW(model.parameters(),lr=a.lr,weight_decay=1e-4);pos=sum(y for _,_,y in train_items);neg=len(train_items)-pos;pw=torch.tensor([neg/max(pos,1)],device=device);loss_fn=nn.BCEWithLogitsLoss(pos_weight=pw);loader=DataLoader(PrefixDataset(train_items,BUDGETS,a.seed),batch_size=a.batch_size,shuffle=True,collate_fn=collate)
   model.train()
   for epoch in range(a.epochs):
    for x,lengths,y in loader:
     x=x.to(device);y=y.to(device);opt.zero_grad();loss=loss_fn(model(x,lengths.to(device)),y);loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),5.0);opt.step()
   torch.save({'state_dict':model.state_dict(),'hidden':a.hidden,'direction':direction,'test_wrapper':test_wrapper,'seed':a.seed},a.output/'checkpoints'/f'{direction}_{test_wrapper}.pt')
   for budget in list(BUDGETS)+['full']:
    pref=lambda cid:seq[cid] if budget=='full' else seq[cid][:min(int(budget),len(seq[cid]))]
    cal_seq=[pref(cid) for cid in cal_ids];test_seq=[pref(cid) for cid in test_ids];cal_scores=score(model,cal_seq,device);test_scores=score(model,test_seq,device);ys_cal=np.asarray([int(metadata[cid]['condition']=='top') for cid in cal_ids]);ys=np.asarray([int(metadata[cid]['condition']=='top') for cid in test_ids]);thr=threshold(ys_cal,cal_scores);accepted=test_scores>=thr;tp=int(np.sum(accepted&(ys==1)));fp=int(np.sum(accepted&(ys==0)));p=int(np.sum(ys==1));n=int(np.sum(ys==0));covered=int(sum(len(seq[cid])>=int(budget) for cid in test_ids)) if budget!='full' else len(test_ids)
    metrics.append({'direction':direction,'test_wrapper':test_wrapper,'budget':budget,'train_flows':len(train_ids),'calibration_flows':len(cal_ids),'test_flows':len(test_ids),'covered_flows':covered,'coverage':covered/max(len(test_ids),1),'unresolved_rate':1-covered/max(len(test_ids),1),'tp':tp,'positive':p,'fp':fp,'negative':n,'empirical_fpr':fp/max(n,1),'recall':tp/max(p,1),'threshold':thr,'loss':'bce_prefix_sampled','device':str(device)})
    for cid,s,sc,y in zip(test_ids,test_seq,test_scores,ys):pred.write(json.dumps({'candidate_id':cid,'direction':direction,'test_wrapper':test_wrapper,'budget':budget,'label':int(y),'score':float(sc),'threshold':float(thr),'prediction':int(sc>=thr),'coverage_status':'covered' if budget=='full' or len(seq[cid])>=int(budget) else 'unresolved_short','sequence_events':len(seq[cid])},separators=(',',':'))+'\n')
 pred.close()
 with (a.output/'stageA_metrics.csv').open('w',newline='',encoding='utf-8') as f:
  fields=sorted({k for r in metrics for k in r});w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(metrics)
 summary={'result_status':'stageA_causal_gru_baseline','device':str(device),'wrappers':wrappers,'directions':['up','down'],'budgets':list(BUDGETS)+['full'],'epochs':a.epochs,'hidden':a.hidden,'flow_weighting':'one_sampled_prefix_per_flow_per_epoch','metric_rows':len(metrics),'prediction_output':str(pred_path),'sequence_flow_count':len(metadata)}
 (a.output/'stageA_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
