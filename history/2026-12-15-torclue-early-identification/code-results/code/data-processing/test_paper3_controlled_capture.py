"""Small Linux validation fixtures; all fixtures are preserved, never deleted."""
import importlib.util
import json
from pathlib import Path
import socket
import struct
import sys

spec=importlib.util.spec_from_file_location('capture',Path(__file__).with_name('paper3_controlled_capture.py'))
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)

def packet(src,dst,sport,dport,seq,ack,flags,payload=b''):
    tcp=struct.pack('!HHIIBBHHH',sport,dport,seq,ack,80,flags,65535,0,0)+payload
    ip=struct.pack('!BBHHHBBH4s4s',69,0,20+len(tcp),1,0,64,6,0,socket.inet_aton(src),socket.inet_aton(dst))
    return b'\x00'*12+b'\x08\x00'+ip+tcp

def pcap(path,packets):
    with path.open('xb') as f:
        f.write(struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65535,1))
        for i,p in enumerate(packets):f.write(struct.pack('<IIII',100+i,0,len(p),len(p))+p)

def main():
    root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=False)
    sites=[{'rank':i,'domain':f's{i}.example'} for i in range(1,201)]
    tasks=c.make_schedule(sites,c.WRAPPERS,5,42)
    assert len(tasks)==12000 and len({t['task_id'] for t in tasks})==12000
    assert tasks==c.make_schedule(sites,c.WRAPPERS,5,42)
    first=[]
    for a,b in zip(tasks[::2],tasks[1::2]):
        assert a['pair_id']==b['pair_id'] and {a['condition'],b['condition']}=={'pure','top'}
        first.append(a['condition'])
    assert .45<first.count('pure')/len(first)<.55
    a='192.0.2.1';b='216.128.147.81'
    good=[packet(a,b,40000,10080,100,0,2),packet(b,a,10080,40000,200,101,18),packet(a,b,40000,10080,101,201,16),packet(a,b,40000,10080,101,201,24,b'abc'),packet(b,a,10080,40000,201,104,24,b'def')]
    pcap(root/'complete.pcap',good)
    e,_=c.analyze_pcap(root/'complete.pcap');assert e['parse_ok'] and any(x['transport_observed'] for x in e['flows'])
    pcap(root/'missing_syn.pcap',good[1:])
    e,_=c.analyze_pcap(root/'missing_syn.pcap');assert not any(x['transport_observed'] for x in e['flows'])
    # Evidence from distinct connections must never be combined into a handshake.
    mixed=[good[0],packet(b,a,10080,40001,200,101,18),packet(a,b,40001,10080,101,201,24,b'abc'),packet(b,a,10080,40001,201,104,24,b'def')]
    pcap(root/'mixed_connections.pcap',mixed)
    e,_=c.analyze_pcap(root/'mixed_connections.pcap');assert not any(x['transport_observed'] for x in e['flows'])
    pcap(root/'ssh.pcap',[packet(a,b,40000,22,100,0,2)])
    e,_=c.analyze_pcap(root/'ssh.pcap');assert e['ssh_packets']==1
    with (root/'truncated.pcap').open('xb') as f:f.write((root/'complete.pcap').read_bytes()[:-5])
    e,_=c.analyze_pcap(root/'truncated.pcap');assert not e['parse_ok']
    report={'checks_passed':['schedule_count_unique_deterministic','paired_adjacency_and_balanced_order','complete_handshake_accepted','missing_syn_rejected','cross_connection_handshake_rejected','ssh_contamination_detected','truncated_capture_rejected'],'planned_attempts':len(tasks),'pair_pure_first':first.count('pure'),'pair_top_first':first.count('top')}
    c.write_new(root/'verification.json',report);print(json.dumps(report))

if __name__=='__main__':main()
