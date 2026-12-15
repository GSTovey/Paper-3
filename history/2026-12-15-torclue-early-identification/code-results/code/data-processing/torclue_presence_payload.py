"""Offline feature preparation on the approved Current training captures only."""
import ctypes as ct
import hashlib
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from collections import Counter,defaultdict
import sys
from scapy.utils import PcapReader
from scapy.layers.l2 import Ether
from scapy.layers.inet import IP,TCP
from scapy.layers.inet6 import IPv6
from paper3_a1_stage_data import Packet,window_payload
from paper3_torclue_behavior_units import organize,pairs,stats
from torclue_wait_fit import MS

psl=ct.CDLL("libpsl.so.5")
psl.psl_builtin.restype=ct.c_void_p
psl.psl_registrable_domain.argtypes=[ct.c_void_p,ct.c_char_p]
psl.psl_registrable_domain.restype=ct.c_char_p
ROOT=Path("/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/continual_flowcrawl_dataset-pcaponly")


def group(domain):
    key=domain.lower().strip('.').encode('idna')
    return hashlib.sha256(psl.psl_registrable_domain(psl.psl_builtin(),key) or key).hexdigest()


def ratio(events):
    u,d,n,m=stats(events)
    return (u*m)/(u*m+d*n) if n and m else None


def observe(path):
    # No class, endpoint list, carrier, recording name or server metadata used by the rule.
    streams={}
    generation={}
    syn=False
    frames=[]
    last=anchor=None
    with PcapReader(str(path)) as reader:
        for i,pkt in enumerate(reader):
            ts=int(pkt.time*1000000000)
            last=max(ts,last or ts)
            if anchor is not None and ts>anchor+10**10:
                break
            ip=pkt.getlayer(IP) or pkt.getlayer(IPv6)
            if ip is None or not isinstance(ip.payload,TCP):
                continue
            tcp=ip.payload
            src,dst=(ip.src,int(tcp.sport)),(ip.dst,int(tcp.dport))
            key=tuple(sorted((src,dst)))
            flags=int(tcp.flags)
            if flags&2 and not flags&16:
                syn=True
                if generation.get(key)!=int(tcp.seq):
                    generation[key]=int(tcp.seq)
                    streams.pop(key,None)
            size=len(bytes(tcp.payload))
            if isinstance(ip,IP): size=int(ip.len)-4*(int(ip.ihl)+int(tcp.dataofs))
            else: size=int(ip.plen)-4*int(tcp.dataofs)
            assert size>=0
            if size<=0: continue
            if anchor is None: anchor=ts
            streams.setdefault(key,src)
            frame=Packet(ts,i,"tcp","",src,dst,size,int(tcp.seq),int(tcp.ack),flags,"",False)
            frames.append((frame,int(src!=streams[key]),(key,generation.get(key))))
    if anchor is None:
        return dict(syn=syn,horizon=0,tau=None,e=None,a=None,points=[[None,None] for _ in MS])
    horizon=last-anchor
    frames.sort(key=lambda r:(r[0].time,r[0].frame))
    events=window_payload(frames,anchor,anchor+10**10)
    _,runs=organize(events)
    options=[(units[0][1].close,conn,units) for conn,r in runs.items()
             for direct in (0,1) if (units:=pairs(r,direct))]
    tau=e=a=None
    rest=[]
    if options:
        _,conn,units=min(options,key=lambda v:v[0])
        if len(units)>=2:
            j=units[1][1].close
            tau=events[j].time
            blocks=[u.members+v.members for u,v in units[:2]]
            members=set(blocks[0]+blocks[1])
            assert max(members)<j and len(members)==sum(map(len,blocks))
            e=min(ratio([events[i] for i in part]) for part in blocks)
            rest=[(i,v) for i,v in enumerate(events) if v.connection==conn and i not in members]
            a=ratio([v for i,v in rest if i<=j])
    points=[]
    for ms in MS:
        t=int(ms)*1000000
        p=ratio([x for x in events if x.time<t]) if events else None
        r=ratio([x for i,x in rest if x.time<t]) if tau is not None and tau<t else None
        points.append([p,r])
    return dict(syn=syn,horizon=horizon,tau=tau,e=e,a=a,points=points)


def extract(row):
    file=ROOT/row['key']
    assert file.resolve().is_relative_to(ROOT) and hashlib.sha256(file.read_bytes()).hexdigest()==row['digest']
    assert file.stat().st_size>=24
    return observe(file) | dict(id=hashlib.sha256(row['key'].encode()).hexdigest(),
      digest=row['digest'],empty=file.stat().st_size==24,domain=group(row['site']),label=row['label'])


if __name__=='__main__':
    folder=Path(sys.argv[1])
    roster=json.loads((folder/'roster.json').read_text())
    rows=roster["files"]
    groups=defaultdict(set)
    for row in rows: groups[row["stack"],row["site"]].add(row["label"])
    rows=[x for x in rows if len(groups[x['stack'],x['site']])==4]
    assert len(rows)==4*len({(x['stack'],x['site']) for x in rows})
    print('complete groups',len(rows)//4,'raw',len(roster['files']),flush=True)
    with ProcessPoolExecutor(max_workers=8) as pool:
        result=[]
        for j,r in enumerate(pool.map(extract,rows,chunksize=8)):
            result.append(r)
            if j%500==0:print(j,flush=True)
    sites=sorted({x['domain'] for x in result},key=lambda s:hashlib.sha256(('seed13:'+s).encode()).digest())
    split={s:i%5 for i,s in enumerate(sites)}
    assert len({x['digest'] for x in result if not x['empty']})==sum(not x['empty'] for x in result)
    for r in result:r['fold']=split[r['domain']]
    with (folder/'payload.json').open('x') as f:json.dump(result,f)
    print('done',len(sites),Counter((x['label'],x['syn']) for x in result),flush=True)
