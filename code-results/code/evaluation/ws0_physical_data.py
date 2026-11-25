#!/usr/bin/env python3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
import argparse, csv, gzip, json, subprocess
BASE=Path("/mnt/data/zcx"); PAPER=BASE/"paper3"
OUT=PAPER/"data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input"
CORE=BASE/"Tor_crawl/data/recapture-v2/d1-formal-20261104"
REGIONS=BASE/"Tor_crawl/data/recapture-v3/regions"
SEALED={"confirmation","confirm_S0","confirm_S1"}
EVAL={"W2","W3","W4","W5","C4","steady"}

def read_jsonl(p):
    p=Path(p)
    if not p.exists(): return []
    with p.open(encoding="utf-8",errors="replace") as f:
        return [json.loads(x) for x in f if x.strip()]

def write_jsonl(p, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    with Path(p).open("w",encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r,ensure_ascii=False,separators=(",",":"))+"\n")

def result_for(raw):
    p=Path(raw)/"result.json"
    if not p.exists(): return {}
    try: return json.loads(p.read_text(encoding="utf-8",errors="replace"))
    except Exception: return {}

def core_tasks():
    elig=read_jsonl(PAPER/"data/results/diagnostics/paper3-final-eligible-manifest-20261106/final_eligible_manifest.jsonl")
    part=json.loads((PAPER/"data/results/diagnostics/paper3-final-model-input-full-20261106/site_partition.json").read_text())
    out=[]
    for r in elig:
        aid=r["attempt_id"]; raw=CORE/"raw"/aid; rr=result_for(raw); site=r.get("domain","")
        sp=part.get(site,"train"); sealed=sp in SEALED
        out.append(dict(source_dataset="d1-formal-20261104",source_type="core",
            campaign_id="d1-formal-20261104",region="chicago",proxy_ip="216.128.147.81",
            task_id=r.get("task_id",aid),attempt_id=aid,pair_id=r.get("pair_id",r.get("task_id",aid)),
            repeat=r.get("repeat",1),domain=site,registered_domain=site,site_partition=sp,
            wrapper=r.get("wrapper"),carrier_id=r.get("wrapper"),arm_id=None,
            condition=r.get("condition"),workload_type="W1",session_mode="fresh",
            permitted_use="sealed" if sealed else "development",
            eligible=None if sealed else True,pcap_retained=None if sealed else True,
            raw_directory=str(raw),sealed=sealed,site_fold=None,
            effective_url=(rr.get('http') or {}).get('url'),
            phases=rr.get("phases",{}),capture_snaplen=rr.get("capture_snaplen")))
    return out

def regional_tasks():
    out=[]
    import sys
    collector=BASE/'Tor_crawl/code'
    if str(collector) not in sys.path:sys.path.append(str(collector))
    import paper3_w2_supplement as shared_w2
    shared_enabled=shared_w2.enabled()
    shared_rows=shared_w2.development_records() if shared_enabled else {}
    for mp in sorted(REGIONS.glob("*/**/metadata/attempts.jsonl")):
        job=mp.parent.parent.name; region=mp.parents[2].name
        for a in read_jsonl(mp):
            sp=a.get("site_partition","")
            sealed=(sp in SEALED or a.get("permitted_use")=="sealed_heldout_workload"
                    or job.startswith("c6-"))
            if job=="c5-workload-pilot" or a.get("permitted_use")=="pilot_only":
                continue
            if sealed:
                out.append(dict(source_dataset=f"recapture-v3/{region}/{job}",source_type="regional",
                    campaign_id=a.get("campaign_id",job),region=a.get("region",region),
                    task_id=a.get("task_id"),attempt_id=a.get("attempt_id"),pair_id=a.get("pair_id"),
                    repeat=a.get("repeat"),domain=a.get("domain"),
                    registered_domain=a.get("registered_domain",a.get("domain")),
                    site_partition=sp,wrapper=a.get("wrapper"),carrier_id=a.get("carrier_id",a.get("wrapper")),
                    effective_url=(a.get('http') or {}).get('url'),
                    arm_id=a.get("arm_id"),condition=a.get("condition"),workload_type=a.get("workload_type"),
                    session_mode=a.get("session_mode"),permitted_use="sealed",eligible=None,
                    pcap_retained=None,raw_directory=a.get("raw_directory"),sealed=True,site_fold=None))
                continue
            shared_input=(shared_enabled and a.get('workload_type')=='W2'
                          and job in ['c2-workload-stress','c5-workload-train',shared_w2.JOB])
            if shared_input and a.get('attempt_id') not in shared_rows:continue
            raw=Path(a.get("raw_directory",""))
            if not raw.exists(): raw=mp.parent.parent/"raw"/a.get("attempt_id","")
            rr=result_for(raw); m=dict(a); m.update(rr)
            if shared_input:m.update(shared_rows[a['attempt_id']])
            if not (m.get("eligible") is True or m.get("status")=="eligible_task"): continue
            if m.get("pcap_retained") is False: continue
            wt=m.get("workload_type"); use=m.get("permitted_use") or ("evaluation_only" if wt in EVAL or m.get("session_mode")=="steady" else "development")
            amendment=m.get("amendment_id")
            variant=m.get("workload_variant","default")
            if (job=="c2-workload-stress" and wt in {"W2","W4"}) or job=="w2-development-fill":
                use="dev_train"; amendment="A1"
                if wt=="W4":variant="ny_fixed"
            out.append(dict(source_dataset=f"recapture-v3/{region}/{job}",source_type="regional",
                campaign_id=m.get("campaign_id",job),region=m.get("region",region),
                proxy_ip=m.get("proxy_ip"),task_id=m.get("task_id"),attempt_id=m.get("attempt_id"),
                pair_id=m.get("pair_id"),repeat=m.get("repeat"),domain=m.get("domain"),
                registered_domain=m.get("registered_domain",m.get("domain")),
                site_partition=m.get("site_partition"),wrapper=m.get("wrapper"),
                carrier_id=m.get("carrier_id",m.get("wrapper")),arm_id=m.get("arm_id"),
                condition=m.get("condition"),workload_type=wt,session_mode=m.get("session_mode"),
                permitted_use=use,workload_variant=variant,amendment_id=amendment,
                destination_id=m.get("destination_id"),destination_class=m.get("destination_class"),
                shared_w2_slot=m.get("shared_w2_slot"),shared_w2_generation=m.get("shared_w2_generation"),
                source_domain=m.get("source_domain"),source_task_id=m.get("source_task_id"),
                eligible=True,pcap_retained=True,raw_directory=str(raw),sealed=False,
                site_fold=None,phases=m.get("phases",{}),capture_snaplen=m.get("capture_snaplen"),
                http_visits=(m.get("http") or {}).get("visits",[])))
            out[-1]['effective_url']=(m.get('http') or {}).get('url')
    return out

FIELDS=["frame.number","frame.time_epoch","frame.len","ip.src","ip.dst","ipv6.src","ipv6.dst",
        "tcp.srcport","tcp.dstport","udp.srcport","udp.dstport","tcp.stream","udp.stream",
        "tcp.flags.syn","tcp.flags.ack","tcp.flags.fin","tcp.flags.reset","tcp.len","udp.length",
        "tls.handshake.type","quic.header_form"]

def parse_pcap(path):
    cmd=["tshark","-n","-r",str(path),"-Y","tcp or udp"]
    for p in [10080,10081,10082,10083,10084,10110,10111,10112,10202,10204]:
        cmd += ["-d",f"tcp.port=={p},tls"]
    for p in [10085,10113,10114,10115,10200,10201]:
        cmd += ["-d",f"udp.port=={p},quic"]
    cmd += ["-T","fields","-E","separator=\t","-E","quote=n","-E","occurrence=f"]
    for f in FIELDS: cmd += ["-e",f]
    try: text=subprocess.run(cmd,check=True,text=True,capture_output=True,timeout=300).stdout
    except Exception as e: return {},[],str(e)
    flows={}; packets=[]
    for line in text.splitlines():
        v=line.split("\t")+[""]*len(FIELDS)
        try: ts=float(v[1]); fl=int(v[2] or 0)
        except Exception: continue
        src=v[3] or v[5]; dst=v[4] or v[6]
        if v[7] and v[8]:
            tr="tcp"; sp=int(v[7]); dp=int(v[8]); sid=v[11] or f"{src}:{sp}-{dst}:{dp}"
            payload=int(v[17] or 0); syn=v[13]=="1"; ack=v[14]=="1"; fin=v[15]=="1"; rst=v[16]=="1"
        elif v[9] and v[10]:
            tr="udp"; sp=int(v[9]); dp=int(v[10]); sid=v[12] or f"{src}:{sp}-{dst}:{dp}"
            payload=max(0,int(v[18] or 0)-8) if v[18] else 0
            syn=ack=fin=rst=False
        else: continue
        key=f"{tr}:{sid}"
        f=flows.setdefault(key,dict(flow_id=key,outer_connection_id=key,transport=tr,
            first_epoch=ts,last_epoch=ts,packet_count=0,bytes=0,payload_bytes=0,
            endpoint_a=[src,sp],endpoint_b=[dst,dp],tls_client_hello=False,quic_long_headers=False))
        f["packet_count"]+=1; f["bytes"]+=fl; f["payload_bytes"]+=payload
        f["first_epoch"]=min(f["first_epoch"],ts); f["last_epoch"]=max(f["last_epoch"],ts)
        if v[19] in ("1","01"): f["tls_client_hello"]=True
        if v[20] in ("1","true","True"): f["quic_long_headers"]=True
        packets.append((ts,key,src,sp,dst,dp,fl,payload,syn,ack,fin,rst))
    return flows,packets,None

def extract(row):
    if row["sealed"]: return None
    p=Path(row["raw_directory"])/"client_outer.pcap"
    if not p.exists(): return {"attempt_id":row["attempt_id"],"status":"missing_pcap"}
    flows,packets,err=parse_pcap(p)
    if err: return {"attempt_id":row["attempt_id"],"status":"parse_error","error":err}
    local="192.168.34.15"; warm=(row.get("phases") or {}).get("warmup_closed",0) or 0
    outflows=[]; events=[]
    for key,f in flows.items():
        ps=sorted([x for x in packets if x[1]==key], key=lambda x:x[0])
        if not ps: continue
        dirs=["up" if x[2]==local else "down" if x[4]==local else "unknown" for x in ps]
        first_syn=next(("up" if x[2]==local else "down" if x[4]==local else "unknown" for x in ps if x[8] and not x[9]),None)
        valid=bool(dirs and dirs[0]=="up" and (f["transport"]=="udp" or first_syn=="up"))
        f["physical_direction"]=dirs[0]; f["first_syn_direction"]=first_syn; f["direction_valid"]=valid
        fam=("tcp_tls_visible" if f["transport"]=="tcp" and f["tls_client_hello"] else
             "udp_quic_visible" if f["transport"]=="udp" and f["quic_long_headers"] else
             "tcp_opaque" if f["transport"]=="tcp" else "udp_opaque")
        role="warmup" if warm and f["first_epoch"]<warm else "target_lifetime"
        cid=f"{row['attempt_id']}__{key}"
        f.update(candidate_id=cid,attempt_id=row["attempt_id"],task_id=row["task_id"],
            pair_id=row.get("pair_id"),region=row.get("region"),site=row.get("domain"),
            registered_domain=row.get("registered_domain"),wrapper=row.get("wrapper"),
            carrier_id=row.get("carrier_id"),arm_id=row.get("arm_id"),condition=row.get("condition"),
            workload_type=row.get("workload_type"),session_mode=row.get("session_mode"),
            site_partition=row.get("site_partition"),site_fold=row.get("site_fold"),
            permitted_use=row.get("permitted_use"),connection_role=role,observable_family=fam,
            mapping_status="resolved" if valid else "invalid_direction",
            source_dataset=row["source_dataset"],direction_valid=valid,
            phases=row.get("phases",{}),capture_snaplen=row.get("capture_snaplen"))
        outflows.append(f)
        for i,x in enumerate(ps):
            ts,_,src,sp,dst,dp,fl,pay,syn,ack,fin,rst=x
            direction="up" if src==local else "down" if dst==local else "unknown"
            events.append(dict(candidate_id=cid,outer_connection_id=key,attempt_id=row["attempt_id"],
                task_id=row["task_id"],event_index=i,capture_timestamp=ts,direction=direction,
                frame_length=fl,payload_length=pay,transport=f["transport"],fin_seen=int(fin),
                rst_seen=int(rst),tcp_syn=int(syn),tcp_ack=int(ack),connection_role=role,
                observable_family=fam,tls_client_hello=f["tls_client_hello"],
                quic_long_headers=f["quic_long_headers"],site_fold=row.get("site_fold"),
                registered_domain=row.get("registered_domain"),
                request_started=(row.get("phases") or {}).get("request_started"),
                request_finished=(row.get("phases") or {}).get("request_finished")))
    return {"attempt_id":row["attempt_id"],"flows":outflows,"events":events}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--workers",type=int,default=16); ap.add_argument("--limit",type=int)
    args=ap.parse_args(); OUT.mkdir(parents=True,exist_ok=True)
    tasks=core_tasks()+regional_tasks()
    import sys
    collector=BASE/'Tor_crawl/code'
    if str(collector) not in sys.path:sys.path.append(str(collector))
    import paper3_w2_supplement as shared_w2
    tasks=[shared_w2.canonical_task_metadata(row) for row in tasks]
    domains=sorted({r["registered_domain"] for r in tasks if not r["sealed"]})
    fold_registry=BASE/'Tor_crawl/data/recapture-v3/c5-workload-train/registry/development_sites.json'
    frozen={site['registered_domain']:site['site_fold'] for site in json.loads(fold_registry.read_text())['sites']} if fold_registry.exists() else {}
    previous={row['registered_domain']:row['site_fold'] for row in read_jsonl(OUT/'task_manifest.jsonl')
              if not row.get('sealed') and isinstance(row.get('site_fold'),int)}
    folds={domain:frozen.get(domain,previous.get(domain,index%5)) for index,domain in enumerate(domains)}
    for r in tasks: r["site_fold"]=None if r["sealed"] else folds.get(r.get("registered_domain"))
    write_jsonl(OUT/"task_manifest.jsonl",tasks)
    active=[r for r in tasks if not r["sealed"]]
    if args.limit: active=active[:args.limit]
    results=[]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        fs=[pool.submit(extract,r) for r in active]
        for n,f in enumerate(as_completed(fs),1):
            results.append(f.result())
            if n%500==0: print(f"processed {n}/{len(active)}",flush=True)
    evdir=OUT/"events"; evdir.mkdir(exist_ok=True); flows=[]
    for x in results:
        if x.get("status") is not None: continue
        ep=evdir/f"{x['attempt_id']}.jsonl.gz"
        with gzip.open(ep,"wt",encoding="utf-8") as g:
            for e in x["events"]: g.write(json.dumps(e,separators=(",",":"))+"\n")
        for f in x["flows"]:
            f["event_path"]=str(ep); f["events_path"]=str(ep); flows.append(f)
    write_jsonl(OUT/"flow_manifest.jsonl",flows)
    summary=dict(status="complete",tasks=len(tasks),sealed_tasks=sum(bool(r["sealed"]) for r in tasks),
        active_tasks=len(active),flows=len(flows),events_files=len(list(evdir.glob("*.jsonl.gz"))),
        frozen_rules=dict(first_syn_or_udp_up=True,observable_family="per_connection",
            anytls_target_only=True,physical_direction="up=client_to_vps",
            beta=.01,pi_grid=[.001,.01,.05],confirmations_sealed=True))
    (OUT/"ws0_summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))
if __name__=="__main__": main()
