#!/usr/bin/env python3
"""Mechanism diagnostics for Paper#3 formal RQ1 baseline metrics."""
from __future__ import annotations
import argparse,csv,json
from collections import defaultdict,Counter
from pathlib import Path
import numpy as np

def args():
 p=argparse.ArgumentParser();p.add_argument('--metrics',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--output',type=Path,required=True);return p.parse_args()
def f(r,k):
 try:return float(r.get(k,''))
 except:return float('nan')
def main():
 a=args();a.output.mkdir(parents=True,exist_ok=True);rows=list(csv.DictReader(a.metrics.open(encoding='utf-8')));man=list(csv.DictReader(a.manifest.open(encoding='utf-8-sig',newline='')))
 groups=defaultdict(list)
 for r in rows:groups[(r['protocol'],r['direction'],r['budget'],r['method'])].append(r)
 summary=[]
 for k,rs in sorted(groups.items()):
  summary.append({'protocol':k[0],'direction':k[1],'budget':k[2],'method':k[3],'rows':len(rs),'fpr_min':min(f(r,'empirical_fpr') for r in rs),'fpr_max':max(f(r,'empirical_fpr') for r in rs),'recall_min':min(f(r,'recall') for r in rs),'recall_max':max(f(r,'recall') for r in rs),'fp_total':sum(int(float(r.get('fp_count',0))) for r in rs),'negative_total':sum(int(float(r.get('negative_count',0))) for r in rs),'quality_invalid_test_rows':sum(int(float(r.get('quality_invalid_test_rows',0))) for r in rs)})
 with (a.output/'group_summary.csv').open('w',newline='',encoding='utf-8') as h:
  fields=sorted({k for r in summary for k in r});w=csv.DictWriter(h,fieldnames=fields);w.writeheader();w.writerows(summary)
 by=defaultdict(dict)
 for r in rows:by[(r['protocol'],r['direction'],r['budget'],r.get('test_wrapper',''))][r['method']]=r
 deltas=[]
 for k,v in by.items():
  if not {'absolute','causal_prefix','pairwise','quality_separated'}<=set(v):continue
  base=v['absolute']
  for m in ('causal_prefix','pairwise','quality_separated'):
   deltas.append({'protocol':k[0],'direction':k[1],'budget':k[2],'test_wrapper':k[3],'method':m,'delta_fpr':f(v[m],'empirical_fpr')-f(base,'empirical_fpr'),'delta_recall':f(v[m],'recall')-f(base,'recall'),'base_fpr':f(base,'empirical_fpr'),'base_recall':f(base,'recall'),'method_fpr':f(v[m],'empirical_fpr'),'method_recall':f(v[m],'recall')})
 with (a.output/'method_deltas.csv').open('w',newline='',encoding='utf-8') as h:
  fields=sorted({k for r in deltas for k in r});w=csv.DictWriter(h,fieldnames=fields);w.writeheader();w.writerows(deltas)
 traj=defaultdict(list)
 for r in rows:traj[(r['protocol'],r['direction'],r['method'],r['budget'])].append(r)
 traj_rows=[];order={str(x):i for i,x in enumerate((16,32,64,128,256,'full'))}
 for k,rs in sorted(traj.items(),key=lambda kv:(kv[0][0],kv[0][1],kv[0][2],order[kv[0][3]])):
  traj_rows.append({'protocol':k[0],'direction':k[1],'method':k[2],'budget':k[3],'mean_fpr':float(np.nanmean([f(r,'empirical_fpr') for r in rs])),'mean_recall':float(np.nanmean([f(r,'recall') for r in rs])),'mean_coverage':float(np.nanmean([1-f(r,'quality_invalid_test_rows')/max(float(r.get('confirmation_rows',1)),1) for r in rs])),'n':len(rs)})
 with (a.output/'prefix_trajectory.csv').open('w',newline='',encoding='utf-8') as h:
  fields=sorted({k for r in traj_rows for k in r});w=csv.DictWriter(h,fieldnames=fields);w.writeheader();w.writerows(traj_rows)
 mcounts=Counter((r['wrapper'],r['transport'],r['condition'],r['pair_key_status']) for r in man)
 summary_json={'metric_rows':len(rows),'manifest_rows':len(man),'protocols':sorted({r['protocol'] for r in rows}),'methods':sorted({r['method'] for r in rows}),'group_summary_rows':len(summary),'method_delta_rows':len(deltas),'manifest_group_counts':{'|'.join(k):v for k,v in mcounts.items()}}
 (a.output/'diagnostic_summary.json').write_text(json.dumps(summary_json,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(summary_json,ensure_ascii=False))
if __name__=='__main__':main()
