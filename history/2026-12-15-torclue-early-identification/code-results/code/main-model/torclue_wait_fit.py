"""Fixed TorClue waiting-value design, offline source-only parameter search."""
from pathlib import Path
import csv
import hashlib
import itertools
import json
import sys
import numpy as np

MS = np.array([1000,1500,2000,3000,4000,5000,10000])
Q = (.5,.6,.7,.8,.9,.95,.99,1.)
H = (0.,.025,.05,.1,.2,.4,1.)
Q2 = sorted(set(Q+(.2,.3,.4,.45,.55,.65,.75,.85,.925,.975)))
H2 = sorted(set(H+(.005,.01,.015,.035,.075,.15,.3,.5,.7,.9)))
BETA = (.1,0.,.25,.05,.5)
ALPHA = (.5,.01,.1,1.,2.)
SHRINK = (10.,0.,1.,3.,30.)
SPEC = dict(method_id='torclue_wait_20261215',thresholds=Q2,early=H2,beta=BETA,
            smoothing=ALPHA,shrink=SHRINK,assessment_beta=.1,budgets_ms=MS.tolist(),
            criterion='mean balanced correct + 0.05 * mean normalized early correct ToP saving',
            selection='calibration fold only, ties lower average FPR then larger h and q, then grid order')


def data(folder):
    obs = []
    for cohort in ('W4m','W2'):
        f = json.loads((folder/(cohort+'.json')).read_text())
        assert f['budgets']==MS.tolist()
        for r in f['rows']:
            obs.append(r | dict(workload=cohort))
    return obs


class Batch:
    def __init__(self, obs):
        self.obs = obs
        self.y = np.array([int(x['condition']=='top') for x in obs])
        self.fold = np.array([x['fold'] for x in obs])
        self.size = len(obs)
        self.tau = np.array([x['tau'] if x['tau'] is not None else np.inf for x in obs])[:,None]
        self.saving = np.maximum(0.,1.-self.tau/(MS*1e6))
        self.p = np.full((self.size,7),-1,int)
        self.joint = self.p.copy()
        self.early = self.p.copy()
        for i,x in enumerate(obs):
            for k,(p,r) in enumerate(x['snapshots']):
                if p is not None:
                    self.p[i,k]=p
                    if r is not None:
                        self.joint[i,k]=8*x['exchange']+r
                if self.saving[i,k]>0 and x['at_confirmation'] is not None:
                    self.early[i,k]=2*(8*x['exchange']+x['at_confirmation'])+int(self.saving[i,k]>.5)
        assert np.all((self.joint<0)|(self.early>=0))


def table(states, y, bins, alpha):
    # A visit has weight one across deadlines before balancing the classes.
    totals = []
    for label in (0,1):
        selected=states[y==label]
        counts=np.bincount(selected[selected>=0],minlength=bins)
        totals.append(counts*(len(y)/(2*len(selected)*len(MS))))
    c0,c1=totals
    f0=(c0+alpha)/(c0.sum()+alpha*bins)
    f1=(c1+alpha)/(c1.sum()+alpha*bins)
    score=f1/(f0+f1)
    score[c0+c1==0]=np.nan
    return np.r_[score,np.nan]


def terminal(train, alpha):
    return table(train.p,train.y,8,alpha),table(train.joint,train.y,64,alpha)


def predict_terminal(model, batch):
    p,j=model
    joint=j[batch.joint]
    pref=np.where(batch.p<0,np.nan,np.nan_to_num(p[batch.p],nan=.5))
    return np.where(np.isfinite(joint),joint,pref)


def crossfit(train,alpha):
    scores=np.empty_like(train.saving)
    assert len(set(train.fold))==3
    for fold in sorted(set(train.fold)):
        inner=Batch([x for x in train.obs if x['fold']!=fold])
        test=Batch([x for x in train.obs if x['fold']==fold])
        scores[train.fold==fold]=predict_terminal(terminal(inner,alpha),test)
    return scores


def gain_components(train, oof, q):
    ok=train.early>=0
    state=train.early[ok]
    weight=train.size/(2*np.bincount(train.y)[train.y]*len(MS))
    def group(values):
        return np.bincount(state,weights=(values*weight[:,None])[ok],minlength=128)
    wait_positive=oof>q
    positive=train.y[:,None]==1
    changes=np.where(positive & ~wait_positive,1.,np.where(~positive & (oof<=q),-1.,0.))
    saved=positive*wait_positive*train.saving
    return group(changes), group(saved), group(np.ones_like(oof))


def gain_score(g,beta,shrink):
    num,saved,support=g
    return np.r_[np.divide(num+beta*saved,support+shrink,
                           out=np.zeros_like(num),where=support>0),-np.inf]


def select(train,cal):
    best={}
    y=cal.y
    # Vectorize over stopping thresholds while retaining all visit denominators.
    levels=np.array(H2)[:,None,None]
    logs=[]
    for alpha in ALPHA:
        oof=crossfit(train,alpha)
        model=terminal(train,alpha)
        score=predict_terminal(model,cal)
        for q in Q2:
            comp=gain_components(train,oof,q)
            final=np.where(np.isfinite(score),score>q,-1)
            for beta,shrink in itertools.product(BETA,SHRINK):
                gain=gain_score(comp,beta,shrink)
                exits=gain[cal.early][None,:,:]>levels
                pred=np.where(exits,1,final)
                fpr=(pred[:,y==0]==1).mean(axis=1)
                cov=.5*((pred[:,y==0]==0).mean(axis=1)+(pred[:,y==1]==1).mean(axis=1))
                bonus=(exits[:,y==1]*cal.saving[y==1]).mean(axis=1)
                value=cov+.05*bonus
                for j,h in enumerate(H2):
                    config=(alpha,shrink,beta,q,h)
                    rank=(round(float(value[j].mean()),12),-round(float(fpr[j].mean()),12),h,q)
                    peak=float(fpr[j].max())
                    logs.append((*config,rank[0],-rank[1],peak))
                    profiles=['tuned']
                    if peak<=.05: profiles+=['tuned_5']
                    if peak<=.01: profiles+=['tuned_1']
                    if alpha==.5 and shrink==10 and beta==.1 and q in Q and h in H:
                        profiles+=['thresholds']
                        if peak<=.05: profiles+=['registered_5']
                        if peak<=.01: profiles+=['registered_1']
                    if alpha==.5 and shrink==10 and q==.5 and h==0 and beta in (.1,0,.25):
                        profiles+=['default' if beta==.1 else 'sensitivity_'+str(beta)]
                    for key in profiles:
                        if key not in best or rank>best[key][0]:
                            best[key]=(rank,config,peak,model,gain)
    return best, logs


def split(rows,source,target,fold):
    fit=[x for x in source if x['source_allowed'] and x['fold'] not in (fold,(fold+1)%5)]
    cal=[x for x in source if x['source_allowed'] and x['fold']==(fold+1)%5]
    test=[x for x in target if x['fold']==fold]
    for key in ('site','pair','sha256','attempt'):
        groups=[{r[key] for r in a} for a in (fit,cal,test)]
        assert all(not a.intersection(b) for a,b in itertools.combinations(groups,2)),key
    assert all(len({x['condition'] for x in s})==2 for s in (fit,cal,test))
    return fit,cal,test


def signature(rows):
    return hashlib.sha256(json.dumps(sorted((x['attempt'],x['sha256'],x['fold']) for x in rows)).encode()).hexdigest()


def study_data(rows):
    rr=[r for r in rows if r['workload']=='W4m']
    shared=[r for r in rr if r['carrier']!='vless-reality']
    pl=[r for r in rows if r['workload']=='W2']
    assert (len(rr),len(shared),len(pl))==(994,794,472)
    return [('RR',rr,rr),('PL-RR',pl,shared),('RR-PL',shared,pl)]


def main(folder,out):
    import gzip
    out.mkdir(exist_ok=False)
    (out/'config.json').write_text(json.dumps(SPEC,indent=2))
    rows=data(folder)
    choices=[]
    with gzip.open(out/'search.csv.gz','wt') as trials, gzip.open(out/'decisions.csv.gz','wt') as preds:
        grid,wr=csv.writer(trials),csv.writer(preds)
        grid.writerow(['study','fold','alpha','shrink','beta','q','h','utility','mean_fpr','peak_fpr'])
        wr.writerow(['study','fold','attempt','profile','ms','label','decision','tau_ns','early'])
        for study,source,target in study_data(rows):
            for fold in range(5):
                fit,cal,test=split(rows,source,target,fold)
                best,log=select(Batch(fit),Batch(cal))
                assert len(log)==len(ALPHA)*len(BETA)*len(SHRINK)*len(Q2)*len(H2)
                grid.writerows((study,fold,*row) for row in log)
                print(study,fold,len(log),'selected on source',best['tuned'][1],flush=True)
                batch=Batch(test)
                for key,(rank,config,peak,model,gain) in best.items():
                    alpha,shrink,beta,q,h=config
                    if key.endswith(('_1','_5')):
                        assert peak<=int(key.split('_')[-1])*.01
                    choices.append(dict(study=study,fold=fold,profile=key,alpha=alpha,shrink=shrink,
                                        beta=beta,q=q,h=h,cal_utility=rank[0],cal_mean_fpr=-rank[1],
                                        cal_peak_fpr=peak,fit_n=len(fit),cal_n=len(cal),test_n=len(test),
                                        fit_hash=signature(fit),cal_hash=signature(cal),test_hash=signature(test)))
                    np.savez(out/f'{study}_{fold}_{key}.npz',prefix=model[0],joint=model[1],gain=gain)
                    scores=predict_terminal(model,batch)
                    exits=gain[batch.early]>h
                    prediction=np.where(exits,1,np.where(np.isnan(scores),-1,scores>q))
                    times=np.where(exits,batch.tau,MS*1_000_000)
                    assert not (exits & (times>=MS*1_000_000)).any()
                    for i,x in enumerate(test):
                        for k,ms in enumerate(MS):
                            y=int(prediction[i,k])
                            wr.writerow([study,fold,x['attempt'],key,ms,batch.y[i],y,
                                         int(times[i,k]) if y!=-1 else '',int(exits[i,k])])
    with (out/'selected.csv').open('x') as f:
        w=csv.DictWriter(f,fieldnames=choices[0])
        w.writeheader()
        w.writerows(choices)
    print('complete',len(choices),flush=True)


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
