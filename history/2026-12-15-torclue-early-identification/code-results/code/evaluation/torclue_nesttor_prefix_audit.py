"""Read-only diagnostics on the archived RR held-out visit predictions.
Run from the remote Paper 3 root in the original sklearn 1.3.2 environment.
Only prints aggregate results. Does not fit any classifier.
"""
from pathlib import Path
from datetime import datetime, timezone
import gzip
import hashlib
import json
import pickle

import numpy as np
import pandas as pd
import sklearn
from scipy.special import logit
from sklearn.metrics import roc_auc_score

base = Path("data/results/main-experiments")
run = base / 'paper3-torclue-complementary-evidence-20261204T072942Z'
models = base / 'paper3-torclue-refinement-20261207T030304Z/frozen-models'
early = base / 'paper3-torclue-early-identification-20261204T032358Z/replay-W4m/early.jsonl.gz'
meta = Path('code/evaluation/comparative-baselines/nesttor/model_closed_PAST-Extended-HGB.json')
hashes = {
    meta: 'e33f1726e2f8c0d6d661b9b1365c5b0eb602fe6e8fd90920b9d5022f28bcb4c4',
    models/'nesttor.pkl': 'e03a84d951682b097b57d40b83ef4236c3c52baf8edb2809033dc79a101f95ba',
    early: '354ea4a4bae89aff6cc0d5150304286369d91acaac1b3757417f7a4304b0ef28',
    run/'external/decisions.csv.gz': 'b614332b80d9fe67b8873b99263097a97033255c0f44163448a4418eacb22fe9',
    run/'external/source-workpoints.csv': 'd4b9cdd2650a037a201e384cbc53d2851234d7fd971e6cd08ded3035d40a6262',
    run/'native-views/past.npy': 'b5a4be55c587447013c438ac0ff74f3a0456c4a4cbf07802150550792e4e7512',
    run/'native-views/roster.csv': 'f37159f0dc2cb7459e3203212a5e627fa583af9c1018b37e1bbc6c6f52955759',
}
assert sklearn.__version__ == "1.3.2"
for path, value in hashes.items():
    assert hashlib.sha256(path.read_bytes()).hexdigest() == value, path
bank = pickle.loads((models/'nesttor.pkl').read_bytes())
features = json.loads(meta.read_text())['features']
assert len(features)==99 and len(bank)==35
past = pd.DataFrame(np.load(run/'native-views/past.npy', allow_pickle=False),columns=features)
views = pd.concat([pd.read_csv(run/'native-views/roster.csv'),past],axis=1)
with gzip.open(early,'rt') as stream:
    records = [json.loads(line) for line in stream]
ids = pd.DataFrame([dict(sample_id='W4m/'+r['attempt']+'/E', region=r['region'], sha=r['sha256'],
                         source_ok=r['source_allowed'],budget_ms=int(k),events=sum(x['counts'][2:]),
                         nbytes=sum(x['counts'][:2])) for r in records if r['anchor_valid']
                    for k,x in r['fixed'].items()])
select = "study=='site' and method=='NestTor-PAST-HGB' and profile=='as-frozen'"
work = pd.read_csv(run/'external/source-workpoints.csv',float_precision='round_trip').query(select)
out = pd.read_csv(run/'external/decisions.csv.gz',float_precision='round_trip').query(select)
v = out.merge(ids,on=['sample_id','budget_ms'],validate='1:1').merge(
    views,on=['sample_id','budget_ms'],how='left',validate='1:1')
assert len(v)==994*7 and v.prediction.isna().equals(v.packet_count.isna())
assert v.sha.nunique()==994 and v.site.nunique()==100 and v.pair.nunique()==497
for field in ['sha','site','pair']:
    assert v.groupby(field).fold.nunique().max()==1
assert v.groupby(['pair','budget_ms'])[['site','region','carrier']].nunique().max().max()==1
v['conns'] = v.events / v.packet_count
assert np.allclose(v.conns.dropna(), v.conns.dropna().round())
assert np.allclose((v.total_payload_bytes*v.conns).dropna(),v.loc[v.conns.notna(),'nbytes'])
v['conns'] = v.conns.round()
cuts = {(r.fold,r.budget_ms):r.threshold for r in work.itertuples()}
def sig(ids):
    return hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest()

def predict(g, ms, x):
    scores = np.empty(len(g))
    pred = np.empty(len(g),bool)
    for fold,ix in g.groupby("fold").indices.items():
        model = bank[fold,ms]
        scores[ix] = logit(np.clip(model.predict_proba(x[ix])[:,1],1e-7,1-1e-7))
        pred[ix] = scores[ix]>=cuts[fold,ms]
    return scores,pred

def rates(g, scores,pred):
    y=g.label.to_numpy()
    tp,fp=int(pred[y==1].sum()), int(pred[y==0].sum())
    tn=int(sum(y==0))-fp
    auc, pairs=0,0
    for ix in g.groupby('fold').indices.values():
        w=int(sum(y[ix]))*int(sum(1-y[ix]))
        auc+=w*roc_auc_score(y[ix],scores[ix])
        pairs+=w
    return dict(tp=tp,fp=fp,tn=tn,unresolved=994-len(g),recall=tp/497,fpr=fp/497,
                coverage=(tp+tn)/994,fold_auc=auc/pairs)

for r in work.itertuples():
    g=v[v.budget_ms==r.budget_ms]
    fit=g[g.source_ok & ~g.fold.isin([r.fold,(r.fold+1)%5]) & g.packet_count.notna()]
    cal=g[g.source_ok & g.fold.eq((r.fold+1)%5)]
    test=g[g.fold.eq(r.fold)]
    assert sig(fit.sample_id)==r.fit_hash and sig(cal.sample_id)==r.cal_hash
    for f in ('site','sha','pair'):
        assert set(test[f]).isdisjoint(set(fit[f])|set(cal[f]))
assert len(work)==35
def calibration_cut(scores, labels):
    # Match the project's source_workpoint: minimum calibration BER, then finite cut closest to 0.
    levels=np.unique(scores)
    cuts=np.unique(np.r_[0.,levels[0],levels[:-1]+np.diff(levels)/2,np.nextafter(levels[-1],np.inf)])
    pos=scores[labels==1]
    neg=scores[labels==0]
    ber=((pos[:,None]<cuts).mean(0)+(neg[:,None]>=cuts).mean(0))/2
    return min(cuts[np.isclose(ber,ber.min(),rtol=0,atol=1e-12)],key=lambda x:(abs(x),x))

cross = {}
recalibrated = {}

error = 0
for test_ms,full in v.groupby('budget_ms'):
    g=full.dropna(subset=['packet_count']).reset_index(drop=True)
    cross[str(test_ms)]={}
    for source_ms in sorted(v.budget_ms.unique()):
        if test_ms!=2000 and source_ms!=test_ms:
            continue
        scores,pred = predict(g,source_ms,g[features].to_numpy())
        if test_ms==source_ms:
            error=max(error,float(np.max(np.abs(scores-g.score))))
            assert error<1e-7 and np.array_equal(g.prediction,pred)
        cross[str(test_ms)][str(source_ms)]=rates(g,scores,pred)
        if test_ms==2000:
            newpred=pred.copy()
            for fold,ix in g.groupby("fold").indices.items():
                cal=g[g.source_ok & g.fold.eq((fold+1)%5)]
                estimate=bank[fold,source_ms]
                value=logit(np.clip(estimate.predict_proba(cal[features].to_numpy())[:,1],1e-7,1-1e-7))
                cut=calibration_cut(value,cal.label.to_numpy())
                if source_ms==test_ms:
                    assert abs(cut-cuts[fold,source_ms])<1e-7
                newpred[ix]=scores[ix]>=cut
            recalibrated[str(source_ms)]=rates(g,scores,newpred)

g = v[(v.budget_ms==2000) & v.prediction.notna()].reset_index(drop=True)
assert len(g)==990
names = {
    'counts':[k for k in features if 'count' in k],
    'volume':[k for k in features if any(w in k for w in ('bytes','payload_','frame_len')) and 'count' not in k and 'per_ms' not in k],
    'timing_rate':[k for k in features if any(w in k for w in ('duration','iat','per_ms'))],
    'direction':[k for k in features if k.endswith('_ratio') or 'switch_rate' in k],
    'burst_size':[k for k in features if 'burst_packets' in k]
}
assert sorted(sum(names.values(),[]))==sorted(features)
x = g[features].to_numpy()
y = g.label.to_numpy()
valid=g.groupby('pair').label.transform('size').eq(2)
left,right=[g[valid & g.label.eq(k)].sort_values('pair').index.to_numpy() for k in [0,1]]
assert np.array_equal(g.pair.iloc[left].values,g.pair.iloc[right].values)
assert len(left)==493
rng = np.random.default_rng(13)
# Paired permutations exchange a feature block within each matched pair with
# probability 1/2. The four unmatched ToP observations are excluded from paired metrics.
masks=rng.random((50,len(left)))<.5
outcomes={}
subgroups = {
    'burst_bytes':[k for k in names['volume'] if k.startswith('burst_bytes_')],
    'frame_lengths':[k for k in names['volume'] if k.startswith('frame_len_')],
    'payload_volume':[k for k in names['volume'] if 'payload_bytes' in k],
    'payload_lengths':[k for k in names['volume'] if 'payload_' in k and 'bytes' not in k]
}
assert sorted(sum(subgroups.values(),[]))==sorted(names['volume'])
for name, columns in {**names,**subgroups}.items():
    cols=[features.index(k) for k in columns]
    variants=[]
    for mask in masks:
        altered=x.copy()
        i,j=left[mask],right[mask]
        altered[np.ix_(i,cols)]=x[np.ix_(j,cols)]
        altered[np.ix_(j,cols)]=x[np.ix_(i,cols)]
        variants.append(altered)
    predictions=np.zeros((len(masks),len(g)),bool)
    variant_array=np.stack(variants)
    for fold,ix in g.groupby('fold').indices.items():
        prob=bank[fold,2000].predict_proba(variant_array[:,ix,:].reshape(-1,len(features)))[:,1]
        predictions[:,ix]=(logit(np.clip(prob,1e-7,1-1e-7))>=cuts[fold,2000]).reshape(len(masks),len(ix))
    coverage=(predictions[:,valid]==y[valid]).mean(axis=1)
    outcomes[name]=dict(n_features=len(columns),mean_accuracy=coverage.mean(),sd=coverage.std(),
                        mean_drop=(g.prediction[valid]==y[valid]).mean()-coverage.mean())

cnt=g[names['counts']].to_numpy()
fractional=np.any(~np.isclose(cnt,cnt.round()),axis=1)
def diagnostics(h):
    return dict(n=len(h),one_connection=int(sum(h.conns==1)),multiconnection=int(sum(h.conns>1)),
                fractional_counts=int(fractional[h.index].sum()),positive_predictions=int(h.prediction.sum()),
                median_events=float(h.events.median()),median_duration_ms=float(h.duration_ms.median()))
summary={'status':'post_hoc_diagnostic_no_training','created_utc':datetime.now(timezone.utc).isoformat(),
        'hashes':{str(k):s for k,s in hashes.items()},'matched_source_and_calibration_splits':len(work),
        'estimator_random_state':42,'sklearn':sklearn.__version__, 'max_abs_score_deviation':error,
        'test_ms_then_source_ms':cross,'rr_2s_by_class':{str(k):diagnostics(h) for k,h in g.groupby('label')},
        'rr_2s_marginal_auc':{k:roc_auc_score(y,g[k]*sign) for k,sign in [('conns',1),('events',1),('down_up_ratio',-1),('burst_bytes_max',-1),('duration_ms',1)]},
        'rr_2s_pair_count':len(left),'pair_accuracy':float((g.prediction[valid]==y[valid]).mean()),
        'permutation_seed':13,'repetitions':len(masks),'source_calibrated_2s':recalibrated,'feature_groups':names,'volume_subgroups':subgroups,'paired_permutation':outcomes}
summary['technique']='RR site holdout; 5 folds; same held-out visits; HGB models by training budget; original source BER thresholds or 2s source validation only'
summary['score_rows_verified']=int(v.score.notna().sum())
summary['regions']={region:dict(n=len(h), errors=int(sum(h.label!=h.prediction)), conn_auc=roc_auc_score(h.label,h.conns),
                            burst_bytes_max_auc=roc_auc_score(h.label,-h.burst_bytes_max),
                            down_up_ratio_auc=roc_auc_score(h.label,-h.down_up_ratio)) for region,h in g.groupby('region')}
summary['one_connection_pairs']=int(sum((g.loc[left,'conns'].to_numpy()==1)&(g.loc[right,'conns'].to_numpy()==1)))
summary['multiple_connection_fractional_count_coverage']=int(sum(fractional & (g.conns>1)))
print(json.dumps(summary,ensure_ascii=False,indent=2,default=lambda v:v.item(),allow_nan=False))
