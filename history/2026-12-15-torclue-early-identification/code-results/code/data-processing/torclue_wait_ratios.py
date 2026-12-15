"""Reconstruct disjoint observations only for the frozen W4m and W2 cohorts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
from paper3_torclue_early_replay import (
    samples, bind, initiator, time_ns, replay, KEYS, stats, ratio_bin, file_digest, records, MS, LIMIT)
from paper3_torclue_behavior_units import organize, pairs


def fraction(c):
    u,d,n,m = c
    return u*m/(u*m+d*n) if n and m else None

BUDGETS = (1000, 1500, 2000, 3000, 4000, 5000, 10000)


def extract(events, ref):
    _, runs = organize(events)
    candidates = [(a[0][1].close, key, a) for key, r in runs.items()
                  for d in (0, 1) if (a := pairs(r, d))]
    tau, e, re, chosen, index = None, None, None, None, None
    members = set()
    if candidates:
        _, chosen, blocks = min(candidates, key=lambda x: x[0])
        if len(blocks) >= 2:
            index = blocks[1][1].close
            tau = events[index].time
            parts = [b.members+c.members for b, c in blocks[:2]]
            indices = parts[0] + parts[1]
            members = set(indices)
            assert sorted(members) == indices and indices[-1] < index
            unit = ref["unit"]
            assert unit["ready_ns"] == tau
            assert sha256(",".join(str(events[i].frame) for i in indices).encode()).hexdigest() == unit["event_sha256"]
            assert stats([events[i] for i in indices]) == unit["counts"]
            codes = [ratio_bin(stats([events[i] for i in part])) for part in parts]
            assert codes == unit["state"]
            e = min(fraction(stats([events[i] for i in part])) for part in parts)
            re = fraction(stats([v for i, v in enumerate(events[:index+1])
                                  if v.connection == chosen and i not in members]))
    assert (tau is None) == (ref["unit"] is None)
    out = []
    for ms in BUDGETS:
        t = ms*MS
        visible = [v for v in events if v.time < t]
        prefix = ref["fixed"][str(ms)]
        assert stats(visible) == prefix["counts"]
        p = fraction(prefix["counts"]) if ref["horizon_ns"] >= t else None
        r = None
        if tau is not None and tau < t:
            rest = [v for i,v in enumerate(visible) if v.connection == chosen and i not in members]
            same = [v for v in visible if v.connection == chosen]
            assert len(same) == len(rest)+len(members)
            assert stats(same) == [a+b for a,b in zip(stats(rest), ref["unit"]["counts"])]
            r = fraction(stats(rest))
        out.append([p, r])
    return dict(tau=tau, exchange=e, at_confirmation=re, snapshots=out)


def run(early, dest, name):
    folder = early / ("replay-"+name)
    receipt = json.loads((folder/"receipt.json").read_text())
    path = folder/"early.jsonl.gz"
    digest = file_digest(path)
    assert receipt["status"] == "complete" and receipt["files_sha256"][path.name] == digest
    rows = {r["attempt"]: r for r in records(path) if r["anchor_valid"]}
    assert len(rows) == {"W4m":994,"W2":472}[name]
    args = argparse.Namespace(workload=name, **{k:Path(receipt["argv"][k])
                             for k in ("prior","root","short","w1","a1","c1")})
    items, _, _ = samples(args)
    def compute(item):
        declared, archive, old, _, register, folds = item
        r = rows[old["attempt"]]
        _, meta, outer, _, identity = bind(args.root, name, declared, register, folds, archive)
        assert all(r[k] == identity[k] for k in KEYS)
        assert initiator(outer[0][0], outer[0][1])
        origin = outer[0][0].time
        stop = min(time_ns(meta["phases"][k]) for k in ("teardown_started", "captures_stopped"))
        assert stop-origin == r["horizon_ns"]
        events = replay(outer, [p.time for p,_,_ in outer], origin, min(stop, origin+LIMIT+1))
        return {k:r[k] for k in ("attempt","site","pair","condition","carrier","fold","sha256","source_allowed")} | extract(events,r)
    with ThreadPoolExecutor(max_workers=8) as pool:
        result = list(pool.map(compute,[i for i in items if i[2]["attempt"] in rows]))
    assert len(result)==len(rows)==len({x["attempt"] for x in result})
    old = json.loads((Path(sys.argv[3])/(name+".json")).read_text())
    prev = {x['attempt']:x for x in old['rows']}
    def original(v):
        return None if v is None else min(7,int(v*8))
    for x in result:
        y = prev[x['attempt']]
        assert all(x[k]==y[k] for k in ('pair','sha256','carrier','site','fold','condition','source_allowed','tau'))
        assert original(x['exchange'])==y['exchange'] and original(x['at_confirmation'])==y['at_confirmation']
        assert [[original(p),original(r)] for p,r in x['snapshots']]==y['snapshots']
    with (dest/(name+".json")).open("x") as out:
        json.dump(dict(source_sha256=digest,budgets=BUDGETS,rows=result),out)
    print(name,len(result),digest,flush=True)


if __name__=="__main__":
    for cohort in ("W4m","W2"):
        run(Path(sys.argv[1]),Path(sys.argv[2]),cohort)
