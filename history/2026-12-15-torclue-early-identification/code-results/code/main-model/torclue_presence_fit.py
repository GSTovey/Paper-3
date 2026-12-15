"""Offline cross-validation on capture observations. Model inputs exclude proxy status and identity."""
import csv, gzip, hashlib, itertools, json, sys, datetime
from pathlib import Path
import numpy as np
import sklearn
from sklearn.tree import DecisionTreeClassifier
import torclue_wait_fit as fixed

M=fixed.MS
labels=['Ordinary','Pure Proxy','Direct Tor','ToP']
variants=['uniform','adaptive','calibrated','per_budget']
qs=[.25,.35,.45,.5,.55,.65,.75,.85,.9,.95,.99,1.]
hs=[0,.01,.025,.05,.1,.2,.4,1.]
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()


def arrays(rows,strict):
    n=len(rows)
    p,r=np.array([x['points'] for x in rows],float).transpose(2,0,1)
    tau=np.asarray([x['tau'] for x in rows],float)[:,None]
    savings=np.maximum(0,1-np.nan_to_num(tau,nan=np.inf)/(M*1e6))
    e,a=[np.array([x[key] for x in rows],float)[:,None]+np.zeros_like(p) for key in ('e','a')]
    if strict:
        short=np.array([x['horizon'] for x in rows])[:,None]<M*1e6
        p[short]=np.nan
        r[short]=np.nan
    e[savings==0]=a[savings==0]=np.nan
    return [p,e,r,a],savings


def quantize(features,train,y,cols,adaptive):
    encoded=[]
    edges=[]
    for f in features:
        b=np.arange(1,8)/8
        if adaptive:
            obs=f[train][:,cols]
            values=obs.flatten()
            target=np.repeat(y[train],len(cols))
            ok=np.isfinite(values)
            if ok.sum()>=16:
                model=DecisionTreeClassifier(max_leaf_nodes=8,min_samples_leaf=max(5,int(.01*sum(ok))),
                                             random_state=13,class_weight='balanced')
                model.fit(values[ok,None],target[ok])
                b=np.sort(model.tree_.threshold[model.tree_.children_left>=0])
        edges.append(b.tolist())
        encoded.append(np.where(np.isfinite(f),np.searchsorted(b,f,side='right'),-1))
    p,e,r,a=encoded
    joint=np.where((p>=0)&(e>=0)&(r>=0),e*8+r,-1)
    early=np.where((e>=0)&(a>=0),2*(e*8+a)+(savings>.5),-1)
    return p,joint,early,edges


def terminal(states,idx,y,cols,alpha):
    tables=[]
    for v,bins in zip(states[:2],[8,64]):
        # The shared implementation divides counts by seven. Rescale pseudo-counts
        # for one-deadline fits so each fitting visit has weight one.
        tables.append(fixed.table(v[idx][:,cols],y[idx],bins,alpha*len(cols)/len(M)))
    return tables


def score(st,idx,cols,tables):
    p,j=st[0][idx][:,cols],st[1][idx][:,cols]
    a,b=tables
    v=b[j]
    return np.where(p<0,np.nan,np.where(np.isfinite(v),v,np.nan_to_num(a[p],nan=.5)))


def fit_predict(features,y,folds,fold,cols,adaptive):
    tr=np.where((folds!=fold)&(folds!=(fold+1)%5))[0]
    cal=np.where(folds==(fold+1)%5)[0]
    test=np.where(folds==fold)[0]
    st=quantize(features,tr,y,cols,adaptive)
    inner=[]
    for j in sorted(set(folds[tr])):
        i=tr[folds[tr]!=j]
        inner.append((i,tr[folds[tr]==j],quantize(features,i,y,cols,adaptive)))
    exits=st[2][:,cols]
    keep=exits[tr]>=0
    keys=exits[tr][keep]
    def group(x):return np.bincount(keys,weights=x[keep]/len(cols),minlength=128)
    count=group(np.ones(keep.shape))
    best=None
    base=None
    for alpha in [.5,.05,2.]:
        oof=np.full((len(y),len(cols)),np.nan)
        for i,val,ist in inner:
            oof[val]=score(ist,val,cols,terminal(ist,i,y,cols,alpha))
        tables=terminal(st,tr,y,cols,alpha)
        cal_score=score(st,cal,cols,tables)
        for q in qs:
            end=np.where(np.isfinite(cal_score),cal_score>q,-1)
            pos=y[tr,None]==1
            cut=oof[tr]>q
            gain=group(np.where(pos&~cut,1.,np.where(~pos&(oof[tr]<=q),-1.,0.)))
            time=group(pos*cut*savings[tr][:,cols])
            for beta,shrink in itertools.product([.1,0,.25,.5],[10,1,30]):
                gate=np.r_[(gain+beta*time)/(count+shrink),-np.inf]
                early=gate[exits[cal]]>np.array(hs)[:,None,None]
                d=np.where(early,1,end)
                value=((d==y[cal,None])+.1*early*(y[cal,None]==1)*savings[cal][:,cols]).mean((1,2))
                fp=((d==1)&(y[cal,None]==0)).sum((1,2))
                for h,v,err in zip(hs,value,fp):
                    candidate=((round(float(v),12),-int(err),h,q),alpha,beta,shrink,tables,gate)
                    if best is None or candidate[0]>best[0]:best=candidate
                    if (alpha,q,beta,shrink,h)==(.5,.5,.1,10,0.):base=candidate
    for is_base,choice in [(True,base),(False,best)]:
        (v,_,h,q),alpha,beta,shrink,tables,gate=choice
        t=score(st,test,cols,tables)
        early=gate[exits[test]]>h
        p=np.where(early,1,np.where(np.isfinite(t),t>q,-1))
        yield is_base,test,p,early,dict(fold=fold,cal_utility=v,h=h,q=q,smoothing=alpha,beta=beta,shrink=shrink,
              fit_n=len(tr),cal_n=len(cal),test_n=len(test),edges=json.dumps(st[3])),tables,gate


def write(path,rows):
    with path.open('x') as f:
        wr=csv.DictWriter(f,fieldnames=rows[0])
        wr.writeheader()
        wr.writerows(rows)


def main(folder,out):
    global savings
    out.mkdir(exist_ok=False)
    rows=json.loads((folder/'payload.json').read_text())
    syn={x['id']:x for x in json.loads((folder/'observations.json').read_text())}
    assert len(rows)==len(syn)==5756
    assert all((r['fold'],r['label'],r['digest'])==(syn[r['id']]['fold'],syn[r['id']]['label'],syn[r['id']]['digest']) for r in rows)
    folds=np.array([r['fold'] for r in rows])
    domains=np.array([r['domain'] for r in rows])
    names=np.array([r['label'] for r in rows])
    y=np.isin(names,labels[2:]).astype(int)
    assert len(set(domains))==475 and all(len(set(folds[domains==d]))==1 for d in set(domains))
    for j in range(5):
        assert len(set(np.sum((names==g)&(folds==j)) for g in labels))==1
    rng=np.random.default_rng(13)
    sites,ix=np.unique(domains,return_inverse=True)
    w=rng.multinomial(len(sites),np.ones(len(sites))/len(sites),size=2000)
    denom=w@np.bincount(ix)
    summary=[];details=[];cfg=[];contrasts=[]
    for strict in [False,True]:
        endpoint='available' if not strict else 'span_required'
        features,savings=arrays(rows,strict)
        scores={k:np.full(savings.shape,-2,int) for k in variants}
        early={k:np.zeros_like(savings,dtype=bool) for k in variants}
        for fold in range(5):
            for cols,adaptive in [(list(range(7)),False),(list(range(7)),True)]+[([k],True) for k in range(7)]:
                for base,test,p,e,setting,tables,gate in fit_predict(features,y,folds,fold,cols,adaptive):
                    if not adaptive and not base or len(cols)==1 and base:continue
                    method='uniform' if not adaptive else 'per_budget' if len(cols)==1 else 'adaptive' if base else 'calibrated'
                    scores[method][np.ix_(test,cols)]=p
                    early[method][np.ix_(test,cols)]=e
                    tag=str(M[cols[0]]) if len(cols)==1 else 'shared'
                    cfg.append(dict(endpoint=endpoint,method=method,budget=tag,**setting))
                    np.savez(out/f'{endpoint}_{method}_{tag}_{fold}.npz',prefix=tables[0],joint=tables[1],gain=gate)
            print(endpoint,fold,flush=True)
        np.savez(out/(endpoint+'_pred.npz'),**scores,**{'exit_'+k:v for k,v in early.items()})
        for name,pred in scores.items():
            assert (pred>=-1).all()
            for j,ms in enumerate(M):
                p=pred[:,j]
                assert np.all((p!=-1)==(np.isfinite(features[0][:,j]) | early[name][:,j]))
                correct=(p==y)
                tp=(p==1)&(y==1)
                fp=(p==1)&(y==0)
                saving=savings[:,j]*early[name][:,j]
                header=dict(endpoint=endpoint,method=name,ms=ms)
                summary.append(header|dict(n=len(y),tp=tp.sum(),fp=fp.sum(),pending=(p<0).sum(),
                    recall=tp.sum()/y.sum(),fpr=fp.sum()/(1-y).sum(),coverage=correct.mean(),
                    p50_s=np.median(ms*(1-saving[tp])/1000) if tp.any() else None,
                    early_tp=(tp&early[name][:,j]).sum(),early_fp=(fp&early[name][:,j]).sum()))
                for g in labels:
                    mask=names==g
                    details.append(header|dict(group=g,n=mask.sum(),positive=(p[mask]==1).sum(),negative=(p[mask]==0).sum(),
                       pending=(p[mask]<0).sum(),syn=sum(syn[x['id']]['syn'] for x in rows if x['label']==g),
                       empty=sum(x['empty'] for x in rows if x['label']==g),
                       span=sum(x['horizon']>=ms*1e6 for x in rows if x['label']==g),
                       both=sum(x['points'][j][0] is not None for x in rows if x['label']==g),
                       exchange=sum(x['points'][j][1] is not None for x in rows if x['label']==g)))
                for ref in ['uniform','calibrated']:
                    if ref==name:continue
                    delta=correct.astype(int)-(scores[ref][:,j]==y)
                    lo,hi=np.quantile((w@np.bincount(ix,weights=delta))/denom,[.025,.975])
                    contrasts.append(header|dict(reference=ref,delta=delta.mean(),lo=lo,hi=hi))
    for file,content in [('summary',summary),('groups',details),('config',cfg),('contrasts',contrasts)]:
        write(out/(file+'.csv'),content)
    files=[folder/f for f in ['roster.json','observations.json','payload.json']]+list((folder/'source').glob('*.py'))+list(out.glob('*.csv'))
    receipt=dict(run_id=folder.name,status='development_capture_only',method_id='torclue_wait_20261215',
        protocol='torclue_presence_blind_capture',root=str(folder),completed=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        inputs=json.loads((folder/'roster.json').read_text())['sha256'],files={str(f.relative_to(folder)):sha(f) for f in files},
        classifier=str(fixed.__file__),classifier_sha256=sha(Path(fixed.__file__)),domains=len(sites),observations=len(rows),
        seed=13,numpy=np.__version__,sklearn=sklearn.__version__,bootstrap=2000,models=len(cfg))
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2))


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
