"""Join the new predictions to archived decisions. No baseline model code."""
from datetime import datetime,timezone
from pathlib import Path
import hashlib
import json
import sys
import numpy as np
import pandas as pd
from torclue_wait_fit import data, study_data, Batch, split, signature, MS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metrics(y,p,t,ms):
    pos,neg=y==1,y==0
    correct=p==y
    tp=correct & pos
    assert pos.sum()==neg.sum()
    assert np.all((t[p>=0]>=0)&(t[p>=0]<=ms*1e6))
    return dict(n=len(p),tp=int(tp.sum()),fp=int(((p==1)&neg).sum()),
                pending=int((p<0).sum()),tpr=correct[pos].mean(),fpr=(p[neg]==1).mean(),
                coverage=correct.mean(),p50_s=np.median(t[tp])/1e9 if tp.any() else None,
                early_tp=int((tp & (t<ms*1e6)).sum()),early_fp=int(((p==1)&neg&(t<ms*1e6)).sum()),
                utility=correct.mean()+.05*np.where(tp,1-t/(ms*1e6),0)[pos].mean())


def contrast(y,p,t,b,u,w):
    correct=p==y
    ref=b==y
    delta=correct.astype(float)-ref
    dist=w@delta
    both=correct & ref & (y==1)
    saved=(u[both]-t[both])/1e9
    return dict(delta_coverage=delta.mean(),lo=np.quantile(dist,.025),hi=np.quantile(dist,.975),
                gain_tp=int(((p==1)&(b!=1)&(y==1)).sum()),lost_tp=int(((b==1)&(p!=1)&(y==1)).sum()),
                added_fp=int(((p==1)&(b!=1)&(y==0)).sum()),removed_fp=int(((b==1)&(p!=1)&(y==0)).sum()),
                both=int(both.sum()),earlier=int((saved>0).sum()),later=int((saved<0).sum()),
                saved_s=np.median(saved) if len(saved) else None)


def main(d,c,out):
    rows=data(d)
    specs={'RR':('site','W4m-E','W4m'),'PL-RR':('workload','W2','W4m'),'RR-PL':('workload','W4m','W2')}
    roster={k:pd.DataFrame(z).assign(label=lambda t:(t.condition=='top').astype(int)).set_index('attempt')
            for k,_,z in study_data(rows)}
    arrays={}
    hashes={}
    names=['TorClue-basic','R1b-frozen','confidence-cascade','NestTor-PAST-HGB','ET-BERT-pooled','ECHO-dist-LR']
    for folder in ('internal','external','echo','echo-workloads-processes'):
        f=c/folder/('policy-decisions.csv.gz' if folder=='internal' else 'decisions.csv.gz')
        score=c/folder/'metrics.csv'
        hashes[str(f)]=sha(f)
        hashes[str(score)]=sha(score)
        table=pd.read_csv(score)
        df=pd.read_csv(f)
        df=df[df.method.isin(names)]
        for k,(study,src,dst) in specs.items():
            use=df[(df.study==study)&(df.source==src)&(df.target==dst)]
            for (name,prof,ms),g in use.groupby(['method','profile','budget_ms']):
                if prof not in ('as-frozen','source-FPR-5%','source-FPR-1%'): continue
                if not g.feasible.all(): continue
                a=roster[k]
                assert g.attempt.is_unique and set(g.attempt)==set(a.index)
                g=g.set_index('attempt').loc[a.index]
                for col in ('fold','site','pair','carrier','label'):
                    assert (g[col]==a[col]).all(),(col,k,name)
                p=g.prediction.fillna(-1).to_numpy(int)
                t=g.tau_ns.to_numpy(float)
                b=metrics(a.label.to_numpy(),p,t,ms)
                row=table[(table.study==study)&(table.source==src)&(table.target==dst)&
                          (table.method==name)&(table.profile==prof)&(table.budget_ms==ms)]
                assert len(row)==1 and np.isclose(b['coverage'],row.balanced_correct.iloc[0])
                assert np.isclose(b['tpr'],row.tpr_full.iloc[0]) and np.isclose(b['fpr'],row.fpr_full.iloc[0])
                arrays[k,ms,name,prof]=(p,t)
    output,paired,workpoints=[],[],[]
    weights={}
    for k,a in roster.items():
        sites,idx=np.unique(a.site,return_inverse=True)
        rng=np.random.default_rng(13)
        w=rng.multinomial(len(sites),np.ones(len(sites))/len(sites),size=2000)[:,idx]
        weights[k]=w/w.sum(1,keepdims=True)
        for ms in MS:
            for name in names:
                assert (k,ms,name,'as-frozen') in arrays
    for section in ('fit','primary'):
        path=d/section
        df=pd.read_csv(path/'decisions.csv.gz')
        cfg=pd.read_csv(path/'selected.csv',float_precision='round_trip')
        assert len(df)==(994+794+472)*(63 if section=='fit' else 3)
        assert not df.duplicated(['study','attempt','ms','profile']).any()
        assert len(cfg)==(135 if section=='fit' else 45)
        workpoints.append(cfg)
        for study,source,target in study_data(rows):
            for fold in range(5):
                a,b,z=split(rows,source,target,fold)
                batch=Batch(z)
                sel=cfg[(cfg.study==study)&(cfg.fold==fold)]
                for x in sel.itertuples():
                    assert (x.fit_hash,x.cal_hash,x.test_hash)==tuple(map(signature,(a,b,z)))
                    model=np.load(path/f'{study}_{fold}_{x.profile}.npz')
                    test=df[(df.study==study)&(df.fold==fold)&(df.profile==x.profile)]
                    for ms,g in test.groupby('ms'):
                        j=MS.tolist().index(ms)
                        g=g.set_index('attempt').loc[[r['attempt'] for r in z]]
                        p=model['prefix'][batch.p[:,j]]
                        v=model['joint'][batch.joint[:,j]]
                        end=np.where(np.isfinite(v),v,np.where(np.isfinite(p),p,.5))
                        exit_=model['gain'][batch.early[:,j]]>x.h
                        pred=np.where(exit_,1,np.where(batch.p[:,j]<0,-1,end>x.q))
                        assert np.array_equal(pred,g.decision) and np.array_equal(exit_,g.early)
                        assert np.allclose(np.where(exit_,batch.tau[:,0],np.where(pred<0,np.nan,ms*1e6)),g.tau_ns,equal_nan=True,rtol=0)
        for (k,profile,ms),g in df.groupby(['study','profile','ms']):
            a=roster[k]
            assert len(g)==len(a)
            g=g.set_index('attempt').loc[a.index]
            assert np.array_equal(a.label,g.label) and np.array_equal(a.fold,g.fold)
            y=a.label.to_numpy()
            p,t=g.decision.to_numpy(),g.tau_ns.to_numpy()
            rec=dict(study=k,profile=profile,ms=ms)
            output.append(rec|metrics(y,p,t,ms))
            cap='source-FPR-'+profile[-1]+'%' if profile.endswith(('_5','_1')) else 'as-frozen'
            if profile.startswith('sensitivity') or profile.startswith('registered') or profile=='thresholds':
                continue
            for name in names:
                if (k,ms,name,cap) not in arrays:continue
                b,u=arrays[k,ms,name,cap]
                paired.append(rec|dict(reference=name,ref_profile=cap)|contrast(y,p,t,b,u,weights[k]))
            if profile!='default':
                r=df if section=='fit' else pd.read_csv(d/'fit/decisions.csv.gz')
                h=r[(r.study==k)&(r.profile=='default')&(r.ms==ms)].set_index('attempt').loc[a.index]
                paired.append(rec|dict(reference='wait_default',ref_profile='default')|
                              contrast(y,p,t,h.decision.to_numpy(),h.tau_ns.to_numpy(),weights[k]))
    out.mkdir(exist_ok=False)
    pd.DataFrame(output).to_csv(out/'metrics.csv',index=False)
    pd.DataFrame(paired).to_csv(out/'paired.csv',index=False)
    pd.concat(workpoints).to_csv(out/'workpoints.csv',index=False)
    allfiles=[*sorted(d.glob('source/*py')),d/'W4m.json',d/'W2.json',d/'fit/config.json',
              d/'fit/search.csv.gz',d/'fit/decisions.csv.gz',d/'primary/decisions.csv.gz',*sorted(out.glob('*.csv'))]
    result=dict(status='complete_development',method_id='torclue_wait_20261215',run_id=d.name,root=str(d),
                finished_utc=datetime.now(timezone.utc).isoformat(),script_sha256={f.name:sha(f) for f in (d/'source').glob('*.py')},
                files={str(f.relative_to(d)):sha(f) for f in allfiles},archived_reference_sha256=hashes,
                seed=13,bootstrap_sites=2000,python=sys.version,numpy=np.__version__,pandas=pd.__version__,
                matched_archived_groups=len(arrays),audit='visit/fold/site/pair/carrier/label and aggregate rates',
                early_source_sha256={k:json.loads((d/(k+'.json')).read_text())['source_sha256'] for k in ('W4m','W2')},
                models_checked=sum(len(list((d/s).glob('*.npz'))) for s in ('fit','primary')))
    (out/'receipt.json').write_text(json.dumps(result,indent=2))
    print('verified',len(output),len(paired),len(arrays),flush=True)


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
