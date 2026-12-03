#!/usr/bin/env python3
"""Aggregate per-flow RQ1 prediction records by wrapper/site/server/window."""
from __future__ import annotations
import argparse,csv,gzip,json
from collections import defaultdict
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--predictions',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
 groups=defaultdict(lambda:{'n':0,'fp':0,'fn':0,'tp':0,'tn':0,'quality_invalid':0,'scores':[]})
 with gzip.open(a.predictions,'rt',encoding='utf-8') as f:
  for line in f:
   if not line.strip():continue
   r=json.loads(line); key=(r.get('protocol',''),r.get('direction',''),str(r.get('budget','')),r.get('method',''),r.get('test_wrapper',''),r.get('site',''),r.get('server_id',''),r.get('condition',''))
   g=groups[key];g['n']+=1;label=int(r.get('label',0));pred=int(r.get('prediction',0));g['fp']+=int(label==0 and pred==1);g['fn']+=int(label==1 and pred==0);g['tp']+=int(label==1 and pred==1);g['tn']+=int(label==0 and pred==0);g['quality_invalid']+=int(r.get('coverage_status')=='quality_invalid');g['scores'].append(float(r.get('score',0)))
 fields=['protocol','direction','budget','method','test_wrapper','site','server_id','condition','n','fp','fn','tp','tn','empirical_fpr','recall','quality_invalid','mean_score','max_score']
 rows=[]
 for k,g in groups.items():
  fpr=g['fp']/max(g['fp']+g['tn'],1);rec=g['tp']/max(g['tp']+g['fn'],1)
  rows.append(dict(zip(fields,[*k,g['n'],g['fp'],g['fn'],g['tp'],g['tn'],fpr,rec,g['quality_invalid'],sum(g['scores'])/len(g['scores']),max(g['scores'])])))
 rows.sort(key=lambda r:(-r['fp'],-r['fn']))
 with (a.output/'prediction_group_summary.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 top=[r for r in rows if r['fp'] or r['fn']][:500]
 with (a.output/'prediction_error_clusters.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(top)
 summary={'prediction_groups':len(rows),'error_cluster_rows':len(top),'total_records':sum(r['n'] for r in rows),'total_fp':sum(r['fp'] for r in rows),'total_fn':sum(r['fn'] for r in rows),'total_quality_invalid':sum(r['quality_invalid'] for r in rows)}
 (a.output/'prediction_diagnostic_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
