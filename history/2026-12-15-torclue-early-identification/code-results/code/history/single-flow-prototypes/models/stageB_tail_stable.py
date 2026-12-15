#!/usr/bin/env python3
"""Stage B B0-B3 tail-stable evidence learning for Paper#3."""
from __future__ import annotations
import argparse,csv,gzip,hashlib,json,math,random
from collections import defaultdict
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence

BUDGETS=(16,32,64,128,256)
CORE=('ss','trojan','vless','vmess')
EDGE=('anytls','hysteria2')

def stable_bucket(s,seed):return int(hashlib.sha256(f'{seed}:{s}'.encode()).hexdigest()[:8],16)%100

def parse_args():
 p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--events-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--epochs',type=int,default=8);p.add_argument('--steps-per-epoch',type=int,default=200);p.add_argument('--hidden',type=int,default=64);p.add_argument('--batch-per-class-env',type=int,default=8);p.add_argument('--lr',type=float,default=1e-3);p.add_argument('--lambda-tail',type=float,default=0.1);p.add_argument('--margin',type=float,default=0.2);p.add_argument('--seed',type=int,default=42);p.add_argument('--device',default='cuda');return p.parse_args()

def load_manifest(path):
 out={}
 with path.open(encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f):out[r['candidate_id']]=r
 return out

def load_sequences(events_dir,metadata,direction):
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
   ts=float(e.get('capture_timestamp',0.0));iat=0 if prev is None else max(0,ts-prev);prev=ts
   rows.append([math.log1p(float(e.get('frame_length',0) or 0)),math.log1p(float(e.get('payload_length',0) or 0)),math.log1p(iat*1000),float(e.get('fin_seen',0) or 0),float(e.get('rst_seen',0) or 0)])
  if rows:out[cid]=np.asarray(rows,dtype=np.float32)
 return out

class GRUModel(nn.Module):
 def __init__(self,hidden,mean_pool=False):super().__init__();self.gru=nn.GRU(5,hidden,batch_first=True);self.head=nn.Linear(hidden,1);self.mean_pool=mean_pool
 def forward(self,x,lengths):
  packed=pack_padded_sequence(x,lengths.cpu(),batch_first=True,enforce_sorted=False);out,h=self.gru(packed)
  if not self.mean_pool:return self.head(h[-1]).squeeze(-1)
  padded,_=torch.nn.utils.rnn.pad_packed_sequence(out,batch_first=True);mask=(torch.arange(padded.size(1),device=padded.device)[None,:]<lengths[:,None].to(padded.device)).float();state=(padded*mask[:,:,None]).sum(1)/mask.sum(1,keepdim=True).clamp_min(1);return self.head(state).squeeze(-1)

def batch_features(seqs,ids,budget,device):
 values=[seqs[cid] if budget=='full' else seqs[cid][:min(int(budget),len(seqs[cid]))] for cid in ids];lengths=torch.tensor([len(x) for x in values],dtype=torch.long);mx=max(lengths).item();x=torch.zeros(len(values),mx,5,device=device)
 for i,v in enumerate(values):x[i,:len(v)]=torch.from_numpy(v).to(device)
 covered=torch.tensor([True if budget=='full' else len(seqs[cid])>=int(budget) for cid in ids],dtype=torch.bool,device=device);return x,lengths.to(device),covered

def tail_loss(logits,ids,metadata,covered,mode,margin):
 groups=defaultdict(lambda:{0:[],1:[]})
 for i,cid in enumerate(ids):
  if not bool(covered[i]):continue
  groups[metadata[cid]['wrapper']][int(metadata[cid]['condition']=='top')].append(logits[i])
 vals=[]
 for g in groups.values():
  if len(g[0])<8 or len(g[1])<8:continue
  qneg=torch.quantile(torch.stack(g[0]),0.99);qpos=torch.quantile(torch.stack(g[1]),0.10);vals.append(torch.relu(qneg-qpos+margin))
 if not vals:return logits.sum()*0.0,0
 return ((torch.stack(vals).max() if mode=='worst' else torch.stack(vals).mean()),len(vals))

def sample_batch(ids_by_env,seqs,metadata,source_wrappers,budget,k,rng,device):
 ids=[];env=[]
 for w in source_wrappers:
  for label in (0,1):
   groups=defaultdict(list)
   for cid in ids_by_env[(w,label)]:groups[(metadata[cid].get('site',''),metadata[cid].get('server_id',''),metadata[cid].get('condition',''))].append(cid)
   keys=list(groups);rng.shuffle(keys)
   chosen=[]
   for key in keys:
    chosen.append(rng.choice(groups[key]))
    if len(chosen)>=k:break
   while len(chosen)<k:chosen.append(rng.choice(ids_by_env[(w,label)]))
   ids.extend(chosen);env.extend([w]*k)
 return ids

def threshold(ys,scores,target=.01):
 neg=np.sort(scores[ys==0]);
 if len(neg)==0:return float('nan')
 return float(neg[max(0,len(neg)-int(math.floor(target*len(neg)))-1)])

def eval_model(model,seqs,ids,metadata,budget,device,thr):
 model.eval();scores=[];labels=[];covered=0
 with torch.no_grad():
  for start in range(0,len(ids),512):
   part=ids[start:start+512];x,lens,cov=batch_features(seqs,part,budget,device);scores.extend(torch.sigmoid(model(x,lens)).cpu().numpy().tolist());labels.extend([int(metadata[c]['condition']=='top') for c in part]);covered+=int(cov.sum())
 s=np.asarray(scores);y=np.asarray(labels);acc=s>=thr;tp=int(np.sum(acc&(y==1)));fp=int(np.sum(acc&(y==0)));p=int(np.sum(y==1));n=int(np.sum(y==0));return {'tp':tp,'positive':p,'fp':fp,'negative':n,'empirical_fpr':fp/max(n,1),'recall':tp/max(p,1),'covered_flows':covered,'coverage':covered/max(len(ids),1),'unresolved_rate':1-covered/max(len(ids),1)}

def stability(seed,device):
 rng=np.random.default_rng(seed);out={}
 for bs in (64,128,256):
  vals=[]
  for _ in range(200):
   q=[]
   for _g in range(3):
    neg=torch.tensor(rng.normal(size=bs//6).astype('float32'),device=device);pos=torch.tensor(rng.normal(size=bs//6).astype('float32'),device=device);q.append(torch.relu(torch.quantile(neg,.99)-torch.quantile(pos,.10)+.2).item())
   vals.append(max(q))
  out[str(bs)]={'mean':float(np.mean(vals)),'std':float(np.std(vals)),'min':float(np.min(vals)),'max':float(np.max(vals)),'nan':int(np.isnan(vals).sum())}
 return out

def main():
 a=parse_args();random.seed(a.seed);np.random.seed(a.seed);torch.manual_seed(a.seed);torch.cuda.manual_seed_all(a.seed);device=torch.device(a.device if a.device=='cpu' or torch.cuda.is_available() else 'cpu');a.output.mkdir(parents=True,exist_ok=True)
 (a.output/'stability' if False else a.output).mkdir(exist_ok=True)
 (a.output/'tail_stability.json').write_text(json.dumps(stability(a.seed,device),indent=2)+'\n')
 metadata=load_manifest(a.manifest);all_rows=[]
 for m in ('B0','B1','B2','B3'):(a.output/m).mkdir(parents=True,exist_ok=True)
 pred_handles={m:gzip.open(a.output/m/'predictions.jsonl.gz','wt',encoding='utf-8') for m in ('B0','B1','B2','B3')}
 for direction in ('up','down'):
  seq=load_sequences(a.events_dir,metadata,direction)
  for target in CORE+EDGE:
   source_wrappers=list(CORE) if target in EDGE else [w for w in CORE if w!=target]
   train_ids=[cid for cid,r in metadata.items() if r['wrapper'] in source_wrappers and cid in seq and stable_bucket(cid,a.seed)<60]
   cal_ids=[cid for cid,r in metadata.items() if r['wrapper'] in source_wrappers and cid in seq and 60<=stable_bucket(cid,a.seed)<80]
   test_ids=[cid for cid,r in metadata.items() if r['wrapper']==target and cid in seq]
   if not train_ids or not cal_ids or not test_ids:continue
   ids_by=defaultdict(list)
   for cid in train_ids:ids_by[(metadata[cid]['wrapper'],int(metadata[cid]['condition']=='top'))].append(cid)
   for method in ('B0','B1','B2','B3'):
    model=GRUModel(a.hidden,mean_pool=(method=='B3')).to(device);opt=torch.optim.AdamW(model.parameters(),lr=a.lr,weight_decay=1e-4);pos=sum(int(metadata[c]['condition']=='top') for c in train_ids);neg=len(train_ids)-pos;loss_fn=nn.BCEWithLogitsLoss(pos_weight=torch.tensor([neg/max(pos,1)],device=device));rng=random.Random(a.seed+hash((direction,target,method))%100000);steps=max(a.steps_per_epoch,math.ceil(len(train_ids)/max(a.batch_per_class_env*2*len(source_wrappers),1)))
    model.train()
    for epoch in range(a.epochs):
     for _ in range(steps):
      budget=rng.choice(BUDGETS);batch_ids=sample_batch(ids_by,seq,metadata,source_wrappers,budget,a.batch_per_class_env,rng,device);x,lens,cov=batch_features(seq,batch_ids,budget,device);logits=model(x,lens);y=torch.tensor([int(metadata[c]['condition']=='top') for c in batch_ids],dtype=torch.float32,device=device);bce=loss_fn(logits,y);tl,envs=tail_loss(logits,batch_ids,metadata,cov,'worst' if method in ('B1','B3') else 'mean',a.margin);loss=bce + (a.lambda_tail*tl if method in ('B1','B2','B3') else 0);opt.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),5);opt.step()
    torch.save({'state_dict':model.state_dict(),'method':method,'direction':direction,'target':target,'hidden':a.hidden,'seed':a.seed},a.output/method/f'{direction}_{target}.pt')
    for budget in list(BUDGETS)+['full']:
     # source calibration scores/labels
     cal_scores=[];cal_y=[]
     model.eval()
     with torch.no_grad():
      for st in range(0,len(cal_ids),512):
       part=cal_ids[st:st+512];b='full' if budget=='full' else int(budget);x,lens,_=batch_features(seq,part,b,device);cal_scores.extend(model(x,lens).sigmoid().cpu().numpy().tolist());cal_y.extend([int(metadata[c]['condition']=='top') for c in part])
     thr=threshold(np.asarray(cal_y),np.asarray(cal_scores));metric=eval_model(model,seq,test_ids,metadata,'full' if budget=='full' else int(budget),device,thr);metric.update({'method':method,'direction':direction,'target_wrapper':target,'budget':budget,'source_wrappers':','.join(source_wrappers),'threshold':thr,'lambda_tail':a.lambda_tail,'margin':a.margin,'device':str(device)})
     all_rows.append(metric)
     # Per-flow test prediction for full and fixed budgets.
     if budget in (16,64,256,'full'):
      model.eval()
      with torch.no_grad():
       for st in range(0,len(test_ids),512):
        part=test_ids[st:st+512];b='full' if budget=='full' else int(budget);x,lens,cov=batch_features(seq,part,b,device);sc=model(x,lens).sigmoid().cpu().numpy();
        for cid,s,c in zip(part,sc,cov.cpu().numpy()):pred_handles[method].write(json.dumps({'candidate_id':cid,'direction':direction,'target_wrapper':target,'budget':budget,'label':int(metadata[cid]['condition']=='top'),'score':float(s),'threshold':thr,'prediction':int(s>=thr),'covered':int(c)},separators=(',',':'))+'\n')
 for h in pred_handles.values():h.close()
 fields=sorted({k for r in all_rows for k in r})
 with (a.output/'stageB_metrics.csv').open('w',newline='',encoding='utf-8') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(all_rows)
 summary={'result_status':'stageB_tail_stable_dev_seed42','device':str(device),'methods':['B0','B1','B2','B3'],'core_wrappers':list(CORE),'edge_wrappers':list(EDGE),'directions':['up','down'],'budgets':list(BUDGETS)+['full'],'epochs':a.epochs,'steps_per_epoch':a.steps_per_epoch,'lambda_tail':a.lambda_tail,'margin':a.margin,'metric_rows':len(all_rows),'prediction_outputs':[str(a.output/m/'predictions.jsonl.gz') for m in ('B0','B1','B2','B3')]}
 (a.output/'stageB_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
