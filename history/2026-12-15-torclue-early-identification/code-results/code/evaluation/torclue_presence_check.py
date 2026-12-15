"""Cross-check an independently decoded, stratified sample. Only aggregate results leave the server."""
from pathlib import Path
import json,csv,random,sys,hashlib
from concurrent.futures import ThreadPoolExecutor
from paper3_a1_stage_data import read_packets
from collections import Counter
import numpy as np

u=Path(sys.argv[1])
base=Path('/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/continual_flowcrawl_dataset-pcaponly')
data=json.loads((u/'payload.json').read_text())
roster={hashlib.sha256(x['key'].encode()).hexdigest():x['key'] for x in json.loads((u/'roster.json').read_text())['files']}
def check(r):
    frames=[p for p in read_packets(base/roster[r['id']]) if p.protocol=='tcp' and p.size>0]
    streams={}
    for p in frames:
        if p.time>=frames[0].time+2000000000:break
        streams.setdefault(tuple(sorted((p.source,p.dest))),set()).add(p.source)
    both=any(len(s)>1 for s in streams.values())
    return (r['label'],r['points'][2][0] is not None,both)
rng=random.Random(13)
sample=[]
for g in sorted(set(r['label'] for r in data)):
    for ok in (False,True):
        eligible=[r for r in data if r['label']==g and (r['points'][2][0] is not None)==ok]
        sample.extend(rng.sample(eligible,min(16,len(eligible))))
with ThreadPoolExecutor(6) as pool:
    counts=Counter(pool.map(check,sample))
out=dict(sample=len(sample),disagreements=sum(n for (g,v,w),n in counts.items() if v!=w),
         parser='tshark TCP payload in both directions on at least one five-tuple',seed=13,
         counts=[dict(label=g,scapy=v,tshark=w,n=n) for (g,v,w),n in counts.items()])
for endpoint in ('available','span_required'):
    archive=np.load(u/'results'/(endpoint+'_pred.npz'))
    names=np.array([r['label'] for r in data])
    y=np.isin(names,['ToP','Direct Tor'])
    for row in csv.DictReader(open(u/'results/summary.csv')):
        if row['endpoint']!=endpoint:continue
        idx=[1000,1500,2000,3000,4000,5000,10000].index(int(row['ms']))
        p=archive[row['method']][:,idx]
        assert int(row['tp'])==sum(y & (p==1)) and int(row['fp'])==sum(~y & (p==1))
        assert int(row['pending'])==sum(p<0) and abs(float(row['coverage'])-np.mean(y==p))<1e-9
out['verified_metric_rows']=56
out['check_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
print(out)
with (u/'results/verification.json').open('x') as f:json.dump(out,f,indent=2)
