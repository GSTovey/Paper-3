"""Read-only verification of the scheduled histogram baseline on RR.
Run at the remote Paper 3 root. Reports aggregates only, no fitting or tuning.
"""
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import pickle
import numpy as np
import pandas as pd
from scipy.special import expit

root = Path("data/results/main-experiments")
early = root/"paper3-torclue-complementary-evidence-20261204T072942Z"/"echo"
frozen = root/"paper3-torclue-refinement-20261207T030304Z"
files = {
    frozen/"w4m.pkl": "6ba2a9832f243f0a7e02f93e5c354d727f7c41ce37e2e2c91d4297fa1f50417a",
    frozen/"frozen-models/echo-linear.json": "986c09055c86b119684dcbff1079dfe673c424150a40f2b1e8087a8b064fb8d4",
    early/"source-workpoints.csv": "6d42abe106b1f00bdccfc83fbecf9922f425457ee1db221e953d7324c6341f19",
    early/"decisions.csv.gz": "24631acb59fe8f13c4d8f6bc14ec2a6937fcef09bce3cbbc777f3efc973b3e27"
}
for path,digest in files.items():
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest, path

Event = namedtuple("Event","time frame direction payload connection")
class Packet(tuple):
    def __new__(cls,*fields):
        return tuple.__new__(cls, fields)

class Archive(pickle.Unpickler):
    def find_class(self, module, name):
        return {("pathlib","PosixPath"):Path, ("paper3_w4m_structure_events","Event"):Event,
                ("paper3_a1_stage_data","Packet"):Packet}[module,name]

heads = {(r["fold"],r["budget_ms"]):(np.asarray(r["coef"]), r["intercept"])
         for r in json.loads((frozen/"frozen-models/echo-linear.json").read_text())}
points = pd.read_csv(early/"source-workpoints.csv",float_precision="round_trip")
clocks=sorted(points.budget_ms.unique().tolist())
edges={}
for fold, group in points.groupby("fold"):
    bins, = set(group.size_bins)
    edges[fold]=np.array(json.loads(bins))
assert len(heads)==35 and len(edges)==5
truth=pd.read_csv(early/"decisions.csv.gz",float_precision="round_trip")
idx=truth[truth.budget_ms.eq(2000)&truth.profile.eq('as-frozen')].reset_index(drop=True)
assert len(idx)==idx.attempt.nunique()==994
X=np.full((994,7,40), np.nan)
lookup=dict(zip(idx.attempt, idx.index))
with (frozen/"w4m.pkl").open("rb") as f:
    for _ in range(994):
        r=Archive(f).load()
        i=lookup[r["identity"]["attempt"]]
        fold=idx.fold.iat[i]
        assert r["identity"]["fold"]==fold
        span, ev=r["windows"]["E"]
        for j, ms in enumerate(clocks):
            prefix=[e for e in ev if e.time < ms*10**6]
            if span<ms*10**6 or not prefix:
                continue
            features=[]
            for direction in [1,0]:
                a=[e for e in prefix if e.direction==direction]
                t=np.array([e.time/1e9 for e in a])
                s=np.clip([r["wire"][e.frame] for e in a],60,1499)
                features.extend([np.histogram(t,10,(0,ms/1000))[0],np.histogram(s,bins=edges[fold])[0]])
            X[i,j]=np.stack(features,axis=1).ravel()
            assert X[i,j].sum()==2*len(prefix)

def score(test,model):
    result=np.full((994,len(test)),np.nan)
    for fold,ix in idx.groupby("fold").indices.items():
        for k,(a,b) in enumerate(zip(test,model)):
            w,bias=heads[fold,b]
            result[ix,k]=expit(X[ix,clocks.index(a)]@w+bias)
    return result
probs=score(clocks,clocks)
def decide(n,profile):
    sub=points[(points.budget_ms==clocks[n])&(points.profile==profile)].set_index("fold")
    beta=idx.fold.map(sub.confidence).to_numpy()
    cut=idx.fold.map(sub.terminal).to_numpy()
    y=np.full(len(idx),np.nan)
    when=y.copy()
    for j in range(n):
        p=probs[:,j]
        conf=np.maximum(p,1-p)
        usable=np.isnan(y)&(conf>beta if profile=='as-frozen' else conf>=beta)
        y[usable]=p[usable]>.5
        when[usable]=clocks[j]*1e6
    p=probs[:,n]
    sel=np.isnan(y)&np.isfinite(p)
    y[sel]=p[sel]>=cut[sel]
    when[sel]=clocks[n]*1e6
    return y,when
for j, ms in enumerate(clocks):
    for profile in points.profile.unique():
        t=truth[(truth.budget_ms==ms)&(truth.profile==profile)].set_index("attempt").loc[idx.attempt]
        pred,when=decide(j,profile)
        assert np.array_equal(t.prediction.to_numpy(),pred,equal_nan=True)
        assert np.array_equal(t.tau_ns.to_numpy(),when,equal_nan=True)
def rates(y):
    tp=int(sum((y==1)&idx.label.eq(1)))
    fp=int(sum((y==1)&idx.label.eq(0)))
    tn=int(sum((y==0)&idx.label.eq(0)))
    return dict(tp=tp,fp=fp,tn=tn,unresolved=int(sum(np.isnan(y))),recall=tp/497,
                fpr=fp/497,coverage=(tp+tn)/994)
def terminal(p):
    return rates(np.where(np.isnan(p),np.nan,p>.5))
y,when=decide(clocks.index(2000),'as-frozen')
summary=dict(created_utc=datetime.now(timezone.utc).isoformat(),status='read-only replay, RR site holdout, post hoc diagnostics',
    source_sha256={str(k):v for k,v in files.items()},folds=len(edges),heads=len(heads),
    uniform_fold_count=sum(int(np.array_equal(x,np.arange(0,1501,150))) for x in edges.values()),
    identical_time_and_label_rows=len(truth),two_second_policy=rates(y),
    two_second_exits={str(t):{k:int(sum((when==t*1e6)&idx.label.eq(l))) for l,k in enumerate(('pure','top'))}
                      for t in [1000,1500,2000]},
    terminal_only_at_2s_by_training_ms={str(ms):terminal(score([2000],[ms])[:,0]) for ms in clocks},
    per_class={})
for l,key in enumerate(('pure','top')):
    use=idx.label.eq(l).to_numpy()
    count=X[use,clocks.index(2000)].sum(1)/2
    summary["per_class"][key]=dict(n=len(count),available=int(np.isfinite(count).sum()),
        median_events=float(np.nanmedian(count)))
# Paired sensitivity check. Rescale both histograms to the pair mean total at
# each check while preserving each visit's proportions. No labels in the transform.
common=np.isfinite(X[:,:3,0]).all(axis=1)
ok=idx[common].groupby('pair').size()
both=idx.pair.isin(ok[ok==2].index)
left,right=[idx[both & idx.label.eq(k)].sort_values('pair').index.to_numpy() for k in [0,1]]
assert np.array_equal(idx.pair.iloc[left].values,idx.pair.iloc[right].values)
def equal_total(js):
    global X,probs
    old=X.copy()
    orig=probs
    for j in js:
        mass=X[:,j].sum(axis=1)/2
        avg=(mass[left]+mass[right])/2
        for indices in (left,right):
            X[indices,j]*=(avg/mass[indices])[:,None]
    probs=score(clocks,clocks)
    new_pred,_=decide(2,'as-frozen')
    result=dict(pair_count=len(left),policy_accuracy=float((new_pred[both]==idx.label[both]).mean()),
                terminal_accuracy=float(((probs[both,2]>.5)==idx.label[both]).mean()))
    X,probs=old,orig
    return result
summary['paired_unmodified']=equal_total([])
summary['paired_equal_event_totals']=equal_total([0,1,2])
summary['training_seed']=13
summary['early_checkpoints_ms']=clocks
summary['optimizer_trials_per_fold']=200
summary['two_second_policy']['before_deadline']=int((when<2e9).sum())
summary['two_second_policy']['unresolved_pure']=int((np.isnan(when)&idx.label.eq(0)).sum())
summary['two_second_policy']['unresolved_top']=int((np.isnan(when)&idx.label.eq(1)).sum())
summary['code_revision']='3d2de27445bf15342761f2a2fc58d353635b3e92'
print(json.dumps(summary,indent=2,allow_nan=False))