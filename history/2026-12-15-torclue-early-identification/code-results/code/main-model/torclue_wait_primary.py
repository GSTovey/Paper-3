"""Additional fixed-architecture source tuning for 2s. Do not pool with seven-deadline selection."""
from torclue_wait_fit import (data, study_data, Batch, split, crossfit, terminal, predict_terminal,
                              gain_components, gain_score, signature, ALPHA, BETA, SHRINK, MS, Q2, H2)
from pathlib import Path
import csv
import itertools
import gzip
import sys
import numpy as np


def search(a,b):
    k=list(MS).index(2000)
    early=b.early[:,k]
    y=b.y
    saving=b.saving[:,k]
    best={}
    hgrid=np.array(sorted(set(H2+[.001,.003,.02,.04,.06,.08,.12,.175,.25,.35,.6,.8])))
    n=0
    for alpha in ALPHA:
        model=terminal(a,alpha)
        scores=predict_terminal(model,b)[:,k]
        oof=crossfit(a,alpha)
        for q in sorted(set(Q2+[.1,.15,.25,.35,.475,.525,.575,.625,.675,.725,.775,.825,.875,.96,.98,.995,.999])):
            gains=gain_components(a,oof,q)
            final=np.where(np.isfinite(scores),scores>q,-1)
            for beta,shrink in itertools.product(BETA,SHRINK):
                g=gain_score(gains,beta,shrink)
                exits=g[early]>hgrid[:,None]
                preds=np.where(exits,1,final)
                tpr=(preds[:,y==1]==1).mean(1)
                fpr=(preds[:,y==0]==1).mean(1)
                cov=(tpr+(preds[:,y==0]==0).mean(1))/2
                bonus=(exits[:,y==1]*saving[y==1]).mean(1)
                value=cov+.05*bonus
                n+=len(value)
                for cap in [1.,.05,.01]:
                    valid=np.flatnonzero(fpr<=cap)
                    if not len(valid):
                        continue
                    # Among ties use lower FPR and then the stricter gate.
                    j=max(valid,key=lambda i:(round(float(value[i]),12),-fpr[i],hgrid[i]))
                    rank=(round(float(value[j]),12),-fpr[j],hgrid[j],q)
                    if cap not in best or rank>best[cap][0]:
                        best[cap]=(rank,(alpha,shrink,beta,q,hgrid[j]),model,g)
    return best,n


def main(path):
    out=path/'primary'
    out.mkdir(exist_ok=False)
    configs=[]
    with gzip.open(out/'decisions.csv.gz','wt') as f:
        w=csv.writer(f)
        w.writerow('study fold attempt profile ms label decision tau_ns early'.split())
        for study,source,target in study_data(data(path)):
            for fold in range(5):
                a,b,z=split(None,source,target,fold)
                best,n=search(Batch(a),Batch(b))
                c=Batch(z)
                for cap,(rank,config,model,g) in best.items():
                    profile={1.:'primary',.05:'primary_5',.01:'primary_1'}[cap]
                    alpha,shrink,beta,q,h=config
                    configs.append(dict(study=study,fold=fold,profile=profile,alpha=alpha,shrink=shrink,
                        beta=beta,q=q,h=h,cal_utility=rank[0],cal_fpr=-rank[1],settings=n,
                        fit_hash=signature(a),cal_hash=signature(b),test_hash=signature(z)))
                    np.savez(out/f'{study}_{fold}_{profile}.npz',prefix=model[0],joint=model[1],gain=g)
                    score=predict_terminal(model,c)[:,2]
                    exited=g[c.early[:,2]]>h
                    pred=np.where(exited,1,np.where(np.isfinite(score),score>q,-1))
                    for i,x in enumerate(z):
                        w.writerow([study,fold,x['attempt'],profile,2000,c.y[i],pred[i],
                                    int(c.tau[i,0]) if exited[i] else (2000000000 if pred[i]>=0 else ''),int(exited[i])])
                print(study,fold,n,flush=True)
    with (out/'selected.csv').open('x') as f:
        w=csv.DictWriter(f,fieldnames=configs[0])
        w.writeheader()
        w.writerows(configs)
    print('complete',len(configs))


if __name__=='__main__':
    main(Path(sys.argv[1]))
