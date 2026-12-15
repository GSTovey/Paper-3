#!/usr/bin/env python3
"""Serial, resumable paired capture. PCAP bytes are written only on Linux.

Every attempt is retained. Eligibility is a metadata decision, never deletion.
The request workload is one HTTPS document, not a rendered browser session.
"""
import argparse
import concurrent.futures
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import signal
import socket
import subprocess as sp
import sys
import threading
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl')
VPS = '216.128.147.81'
WRAPPERS = ['ss', 'trojan', 'vless', 'vmess', 'anytls', 'hysteria2']
PORTS = dict(zip(WRAPPERS, range(10080, 10086)))
SSH = ['ssh', '-i', str(ROOT/'configs/ssh/paper3_capture'), '-o', 'BatchMode=yes',
       '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=10',
       '-o', 'ServerAliveCountMax=3', 'root@'+VPS]

OFFLOAD_SCRIPT = r'''
import subprocess as s,sys,json,re
iface=sys.argv[1];mode=sys.argv[2]
names={'tso':'tcp-segmentation-offload','gso':'generic-segmentation-offload','gro':'generic-receive-offload','lro':'large-receive-offload'}
for name in ['tx-udp-segmentation','rx-gro-hw','rx-gro-list','rx-udp-gro-forwarding']:names[name]=name
def read():
 text=s.check_output(['ethtool','-k',iface],text=True)
 flags={}
 for short,long in names.items():
  m=re.search(r'^'+long+r': (on|off)(.*)$',text,re.M)
  if m:flags[short]={'value':m[1],'fixed':'[fixed]' in m[2]}
 return {'flags':flags,'text':text}
before=read()
if mode!='inspect':
 targets={k:'off' for k,v in before['flags'].items() if v['value']=='on' and not v['fixed']} if mode=='disable' else json.loads(sys.argv[3])
 if targets:s.run(['ethtool','-K',iface]+[x for k,v in targets.items() for x in (k,v)],check=True,capture_output=True)
after=read()
if mode=='disable' and any(v['value']=='on' for v in after['flags'].values()):raise RuntimeError('physical offload remains active')
print(json.dumps({'interface':iface,'before':before,'after':after}))
'''

class PhysicalOffloads:
    def __init__(self,out):self.out=out;self.saved=[]
    def call(self,remote_host,interface,mode,values=None):
        args=[interface,mode,json.dumps(values or {})]
        if remote_host:return json.loads(remote(OFFLOAD_SCRIPT,*args))
        return json.loads(sp.check_output([sys.executable,'-c',OFFLOAD_SCRIPT,*args],text=True))
    def disable(self):
        for host,interface in [(False,'ens21f0'),(True,'enp1s0')]:
            before=self.call(host,interface,'inspect')
            self.saved.append((host,interface,before['before']['flags']))
            journal(self.out/'metadata/offloads.jsonl',{'epoch':time.time(),'event':'before','vps':host,**before})
            after=self.call(host,interface,'disable')
            journal(self.out/'metadata/offloads.jsonl',{'epoch':time.time(),'event':'disabled','vps':host,**after})
    def restore(self):
        for host,interface,flags in reversed(self.saved):
            try:
                result=self.call(host,interface,'restore',{k:v['value'] for k,v in flags.items() if not v['fixed']})
                journal(self.out/'metadata/offloads.jsonl',{'epoch':time.time(),'event':'restored','vps':host,**result})
            except Exception as e:
                journal(self.out/'metadata/offloads.jsonl',{'epoch':time.time(),'event':'restore_error','vps':host,'error':str(e)})

# stdin remains open for STOP. EOF on a broken SSH session also stops tcpdump.
# The remote process never opens a PCAP file. Its only binary sink is stdout.
REMOTE_CAPTURE = r'''
import subprocess as s,sys,signal,threading,time,json
p=s.Popen(['tcpdump','-i','enp1s0','-s','0','-B','4096','-U','-n','-w','-',sys.argv[1]],stdout=sys.stdout.buffer,stderr=sys.stderr)
def stop(*unused):
 if p.poll() is None:
  p.send_signal(signal.SIGINT)
  try:p.wait(timeout=15)
  except s.TimeoutExpired:p.terminate();p.wait(timeout=5)
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
def watch():
 try:sys.stdin.readline()
 finally:stop()
threading.Thread(target=watch,daemon=True).start()
while p.poll() is None:
 if sys.argv[2]=='egress':
  r=s.run(['ss','-Hntp'],capture_output=True,text=True,timeout=5)
  rows=[x for x in r.stdout.splitlines() if 'sing-box' in x]
  sys.stderr.write('SOCKETS '+json.dumps({'epoch':time.time(),'rows':rows})+'\n');sys.stderr.flush()
 time.sleep(.5)
sys.exit(p.returncode or 0)
'''

HTTP_WORKER = r'''
import requests,json,sys,time
t=time.monotonic();result={}
try:
 s=requests.Session();s.trust_env=False
 s.proxies={'http':'socks5h://127.0.0.1:'+sys.argv[1],'https':'socks5h://127.0.0.1:'+sys.argv[1]}
 h={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36','Accept':'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8','Accept-Language':'en-US,en;q=0.9','Connection':'close'}
 with s.get(sys.argv[2],headers=h,timeout=(20,30),allow_redirects=True,stream=True) as r:
  n=0;body=bytearray();cap=2097152
  for b in r.iter_content(16384):
   n+=len(b)
   if sys.argv[3]=='probe':body.extend(b)
   if n>=cap:break
  result={'status':r.status_code,'body_bytes':n,'body_capped':n>=cap,'url':r.url,'redirects':[{'status':x.status_code,'url':x.url} for x in r.history],'application_ok':200<=r.status_code<400}
  if sys.argv[3]=='probe':result['tor_check']=json.loads(body)
except Exception as e:result['error']=type(e).__name__+': '+str(e)[:500]
result['duration_seconds']=round(time.monotonic()-t,3)
print(json.dumps(result),flush=True)
'''

def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def write_new(path, value):
    with Path(path).open('x') as f:
        json.dump(value,f,ensure_ascii=False,indent=2); f.write('\n')

def journal(path, value):
    with Path(path).open('a') as f:
        f.write(json.dumps(value,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())

def remote(code, *args, timeout=30):
    return sp.run(SSH+[shlex.join(['python3','-c',code,*map(str,args)])],capture_output=True,timeout=timeout,check=True).stdout

def wait_until(check, timeout, message):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if check(): return
        time.sleep(.2)
    raise RuntimeError(message)

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.2):return True
    except OSError:return False

class Capture:
    def __init__(self, directory, name, bpf, interface=None):
        self.path=directory/(name+'.pcap');self.log=directory/(name+'.capture.log')
        self.lf=self.log.open('xb');self.output=None;self.is_remote=interface is None
        if self.is_remote:
            self.output=self.path.open('xb')
            cmd=SSH+[shlex.join(['python3','-u','-c',REMOTE_CAPTURE,bpf,'egress' if name=='vps_egress' else 'ingress'])]
            self.p=sp.Popen(cmd,stdin=sp.PIPE,stdout=self.output,stderr=self.lf)
        else:
            cmd=['tcpdump','-i',interface,'-s','0','-B','4096','-U','-n','-w',str(self.path),bpf]
            self.p=sp.Popen(cmd,stdout=sp.DEVNULL,stderr=self.lf)
        self.closed=False;self.clean=False

    def ready(self):
        if self.p.poll() is not None:raise RuntimeError('capture exited: '+self.log.read_text()[-500:])
        return 'listening on' in self.log.read_text(errors='replace')

    def stop(self):
        if self.closed:return
        try:
            if self.p.poll() is None:
                if self.is_remote:
                    self.p.stdin.write(b'STOP\n');self.p.stdin.flush();self.p.stdin.close()
                else:self.p.send_signal(signal.SIGINT)
            self.p.wait(timeout=25)
            self.clean=self.p.returncode==0
        except (OSError,sp.TimeoutExpired):
            self.p.terminate()
            try:self.p.wait(timeout=5)
            except sp.TimeoutExpired:self.p.kill();self.p.wait()
        finally:
            self.lf.close()
            if self.output:self.output.close()
            self.closed=True

    def status(self):
        text=self.log.read_text(errors='replace')
        dropped=re.findall(r'(\d+) packets dropped by kernel',text)
        return {'stream_closed_cleanly':self.clean,'kernel_drops':int(dropped[-1]) if dropped else None}

def stop_process(p):
    if p is None or p.poll() is not None:return
    p.send_signal(signal.SIGINT)
    try:p.wait(timeout=8)
    except sp.TimeoutExpired:
        p.terminate()
        try:p.wait(timeout=4)
        except sp.TimeoutExpired:p.kill();p.wait()

class TorEvents:
    def __init__(self, directory, cookie):
        self.file=(directory/'tor-control.jsonl').open('x');self.sock=socket.create_connection(('127.0.0.1',29051),timeout=3)
        self.sock.settimeout(None);self.reader=self.sock.makefile('rb')
        self.sock.sendall(('AUTHENTICATE '+cookie.read_bytes().hex()+'\r\n').encode())
        if not self.reader.readline().startswith(b'250'):raise RuntimeError('Tor control authentication failed')
        self.sock.sendall(b'SETEVENTS STREAM CIRC ORCONN STATUS_CLIENT\r\nGETINFO circuit-status orconn-status stream-status\r\n')
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()

    def loop(self):
        try:
            for line in self.reader:
                self.file.write(json.dumps({'epoch':time.time(),'line':line.decode(errors='replace').rstrip()})+'\n');self.file.flush()
        except (OSError,ValueError):pass

    def snapshot(self):
        self.sock.sendall(b'GETINFO circuit-status orconn-status stream-status\r\n')
        # Preserve consensus identities/IPs of observed first hops for later
        # matching against VPS sockets; do not infer a guard from flow size.
        self.file.flush()
        text=Path(self.file.name).read_text()
        for fp in sorted(set(re.findall(r'\bBUILT \$([A-F0-9]{40})',text))):
            self.sock.sendall(('GETINFO ns/id/'+fp+'\r\n').encode())

    def close(self):
        try:self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        self.sock.close();self.thread.join(timeout=3);self.reader.close();self.file.close()

def analyze_pcap(path):
    fields=['frame.time_epoch','ip.src','ipv6.src','ip.dst','ipv6.dst','tcp.stream','tcp.srcport','tcp.dstport','tcp.flags','tcp.seq_raw','tcp.ack_raw','tcp.len','udp.srcport','udp.dstport','udp.length','quic.header_form','frame.len','udp.payload']
    cmd=['tshark','-n','-r',str(path),'-d','udp.port==10085,quic','-T','fields','-E','occurrence=f']
    for f in fields:cmd+=['-e',f]
    result=sp.run(cmd,capture_output=True,text=True,timeout=90)
    flows={};signatures=set();packets=0;ssh_packets=0;max_frame_length=0
    def integer(x):return int(x,0) if x else 0
    for line in result.stdout.splitlines():
        a=line.split('\t');a+=['']*(len(fields)-len(a));packets+=1
        ts,src,_,dst,_,stream,sport,dport,flags,seq,ack,length,us,ud,ul,ql,frame_len,udp_payload=a
        max_frame_length=max(max_frame_length,integer(frame_len))
        src=src or a[2];dst=dst or a[4]
        tcp=bool(sport);sport=integer(sport if tcp else us);dport=integer(dport if tcp else ud)
        if not sport:continue
        if sport==22 or dport==22:ssh_packets+=1
        key='tcp:'+stream if tcp else 'udp:'+str(sorted([(src,sport),(dst,dport)]))
        f=flows.setdefault(key,{'transport':'tcp' if tcp else 'udp','endpoint_a':[src,sport],'endpoint_b':[dst,dport],'packets':[0,0],'payload':[0,0],'syn_seq':None,'synack_seq':None,'handshake':False,'quic_long_headers':0,'first_epoch':float(ts)})
        side=0 if f['endpoint_a']==[src,sport] else 1
        f['packets'][side]+=1;f['last_epoch']=float(ts)
        n=integer(length) if tcp else max(0,integer(ul)-8);f['payload'][side]+=n
        if tcp:
            flag=integer(flags);sq=integer(seq);ak=integer(ack)
            if side==0 and flag&2 and not flag&16:f['syn_seq']=sq
            if side==1 and flag&18==18 and f['syn_seq'] is not None and ak==(f['syn_seq']+1)&0xffffffff:f['synack_seq']=sq
            if side==0 and flag&16 and not flag&2 and f['synack_seq'] is not None and ak==(f['synack_seq']+1)&0xffffffff:f['handshake']=True
            signatures.add(('tcp',sq,ak,n,flag))
        else:
            f['quic_long_headers']+=int(ql=='1')
            if udp_payload:signatures.add(('udp',hashlib.sha256(bytes.fromhex(udp_payload.replace(':',''))).hexdigest()))
    for f in flows.values():
        f['bidirectional_payload']=all(x>0 for x in f['payload'])
        f['transport_observed']=f['bidirectional_payload'] and (f['handshake'] if f['transport']=='tcp' else f['quic_long_headers']>0)
    evidence={'packets':packets,'ssh_packets':ssh_packets,'max_frame_length':max_frame_length,'parse_ok':result.returncode==0,'parse_error':result.stderr[-600:] if result.returncode else '', 'flows':list(flows.values()),'sha256':digest(path),'bytes':path.stat().st_size}
    return evidence,signatures

def site_list(n, override=None):
    if override:return [{'rank':i+1,'domain':d} for i,d in enumerate(override.split(','))]
    sites=[];seen=set()
    for line in (ROOT/'code/Tor-Crawl/docker/configs/top1000.txt').read_text().splitlines():
        if not line.strip():continue
        p=line.strip().split(',',1);domain=p[-1].strip().lower()
        if domain and domain not in seen:
            seen.add(domain);sites.append({'rank':int(p[0]) if len(p)==2 else len(sites)+1,'domain':domain})
        if len(sites)==n:return sites
    raise RuntimeError('not enough unique sites')

def make_schedule(sites,wrappers,repeats,seed):
    rng=random.Random(seed);tasks=[]
    for repeat in range(1,repeats+1):
        pairs=[(s,w) for s in sites for w in wrappers];rng.shuffle(pairs)
        for s,w in pairs:
            conditions=['pure','top'];rng.shuffle(conditions)
            pair=f'r{repeat:02d}-s{s["rank"]:04d}-{w}'
            for condition in conditions:
                tasks.append(dict(s,wrapper=w,condition=condition,repeat=repeat,pair_id=pair,task_id=pair+'-'+condition,ordinal=len(tasks)+1))
    return tasks

def server_state():
    code="""import json,hashlib,pathlib,os,subprocess,time
p=pathlib.Path('/etc/paper3/sing-box.json');c=json.loads(p.read_text());s=pathlib.Path('/var/log/sing-box-paper3.log').stat()
print(json.dumps({'epoch':time.time(),'nat_client':os.environ['SSH_CONNECTION'].split()[0],'config_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'route':c.get('route'),'log_inode':s.st_ino,'log_offset':s.st_size,'load':os.getloadavg(),'memory':pathlib.Path('/proc/meminfo').read_text(),'service_active':subprocess.run(['systemctl','is-active','paper3-sing-box'],capture_output=True,text=True).stdout.strip(),'clock_sync':subprocess.run(['timedatectl','show','-p','NTPSynchronized'],capture_output=True,text=True).stdout.strip()}))"""
    return json.loads(remote(code))

def prepare(out,args):
    for d in ['metadata','raw','configs','logs']: (out/d).mkdir(parents=True,exist_ok=True)
    state=server_state()
    if state['service_active']!='active' or state['route']!={'final':'direct'}:raise RuntimeError('VPS service/route differs from direct wrapper route')
    manifest=out/'metadata/manifest.json'
    if manifest.exists():
        m=json.loads(manifest.read_text())
        expected={'wrappers':args.wrappers.split(','),'sites':args.sites,'repeats':args.repeats,'seed':args.seed,'domains':args.domains,'probe':args.probe,'request_timeout':args.request_timeout}
        if m['parameters']!=expected or m['vps_config_sha256']!=state['config_sha256']:raise RuntimeError('resume configuration/VPS mismatch; preserve this run')
        current_hash=digest(__file__)
        if m['collector_sha256']!=current_hash:
            updates=out/'metadata/collector-updates.jsonl'
            prior=updates.read_text() if updates.exists() else ''
            marker=json.dumps({'epoch':time.time(),'old_collector_sha256':m['collector_sha256'],'new_collector_sha256':current_hash,'reason':'future failed-attempt PCAPs are discarded after validation; existing records are untouched','policy':'retain PCAP only when eligible_task; retain metadata and diagnostic logs for every attempt'},ensure_ascii=False)
            if current_hash not in prior:
                journal(updates,json.loads(marker))
        for w,h in m['client_config_sha256'].items():
            if digest(out/'configs'/(w+'.json'))!=h:raise RuntimeError('client configuration drift')
        return m,json.loads((out/'metadata/schedule.json').read_text())
    cert=remote("from pathlib import Path;import sys;sys.stdout.buffer.write(Path('/etc/paper3/certs/server.crt').read_bytes())")
    certpath=out/'configs/vps-server.crt'
    if certpath.exists():
        if certpath.read_bytes()!=cert:raise RuntimeError('existing certificate mismatch')
    else:
        with certpath.open('xb') as f:f.write(cert)
    configs={}
    for w in args.wrappers.split(','):
        # Both conditions use this exact same authenticated wrapper configuration.
        c=json.loads((ROOT/f'configs/client/{w}-pure.json').read_text())
        for ob in c.get('outbounds',[]):
            if 'tls' in ob:ob['tls']['insecure']=False;ob['tls']['certificate_path']=str(certpath)
        c['log']={'level':'info','timestamp':True}
        path=out/'configs'/(w+'.json')
        if path.exists():
            if json.loads(path.read_text())!=c:raise RuntimeError('existing configuration mismatch')
        else:write_new(path,c)
        path.chmod(0o600)
        sp.run(['/usr/local/bin/sing-box','check','-c',str(path)],check=True,capture_output=True)
        configs[w]=digest(path)
    sites=site_list(args.sites,args.domains);tasks=make_schedule(sites,args.wrappers.split(','),args.repeats,args.seed)
    schedule=out/'metadata/schedule.json'
    if schedule.exists():
        if json.loads(schedule.read_text())!=tasks:raise RuntimeError('existing schedule mismatch')
    else:write_new(schedule,tasks)
    # The repository belongs to das; this explicit invocation also works under
    # systemd root, where sudo's SUDO_UID environment is absent.
    repo=str(ROOT/'code/Tor-Crawl')
    commit=sp.check_output(['git','-c','safe.directory='+repo,'-C',repo,'rev-parse','HEAD'],text=True).strip()
    m={'created_epoch':time.time(),'collector_sha256':digest(__file__),'parameters':{'wrappers':args.wrappers.split(','),'sites':args.sites,'repeats':args.repeats,'seed':args.seed,'domains':args.domains,'probe':args.probe,'request_timeout':args.request_timeout},'planned_attempts':len(tasks),'client_config_sha256':configs,'vps_config_sha256':state['config_sha256'],'vps_certificate_sha256':digest(certpath),'site_list_sha256':digest(ROOT/'code/Tor-Crawl/docker/configs/top1000.txt'),'repository_commit':commit,'client_clock_sync':sp.check_output(['timedatectl','show','-p','NTPSynchronized'],text=True).strip(),'server_initial_state':state,'workload':'single HTTPS document; redirects; 2MiB body cap; no browser subresources; identical headers and limits','capture_semantics':'full fresh wrapper lifetime; Tor bootstrap/request/teardown phase timestamps; raw PCAP retained for every attempt','eligibility':'HTTP application success plus capture/transport evidence; task labels, flow attribution retained separately','concurrency':1,'cache_scope':'Tor state shared across attempts within this run; process and sockets restarted per attempt; no claim of independent circuits'}
    write_new(manifest,m)
    return m,tasks

def attempt(out,task,manifest,args,retry_index):
    ident=task['task_id']+f'-a{retry_index:02d}';d=out/'raw'/ident;d.mkdir(exist_ok=False)
    r=dict(task,attempt_id=ident,collector_sha256=digest(__file__),start_epoch=time.time(),phases={},errors=[],raw_directory=str(d))
    journal(out/'metadata/events.jsonl',dict(r,event='started'))
    w=task['wrapper'];port=PORTS[w];local=port+11000
    captures={};client=tor=events=None;logs=[];state=None
    try:
        if listening(local) or listening(29050) or listening(29051):raise RuntimeError('task ports occupied; refusing parallel use')
        state=server_state();r['server_start_state']=state
        if state['config_sha256']!=manifest['vps_config_sha256']:raise RuntimeError('VPS configuration changed')
        if state['load'][0]>2:raise RuntimeError('VPS load exceeds capture limit')
        proto='udp' if w=='hysteria2' else 'tcp'
        filters={'client_outer':f'host {VPS} and {proto} port {port}', 'pre':f'tcp port {local}', 'vps_ingress':f'host {state["nat_client"]} and {proto} port {port}', 'vps_egress':'(tcp or udp) and not (port 22 or port 53 or portrange 10080-10085)'}
        r['capture_filters']=filters
        for name,bpf in filters.items():
            captures[name]=Capture(d,name,bpf,{'client_outer':'ens21f0','pre':'lo'}.get(name))
        for cap in captures.values():wait_until(cap.ready,20,'tcpdump readiness timeout')
        r['phases']['captures_ready']=time.time()
        lf=(d/'client.log').open('xb');logs.append(lf)
        client=sp.Popen(['/usr/local/bin/sing-box','run','-c',str(out/'configs'/(w+'.json'))],stdout=lf,stderr=sp.STDOUT)
        wait_until(lambda:client.poll() is not None or listening(local),10,'wrapper listener timeout')
        if client.poll() is not None:raise RuntimeError('wrapper process exited')
        request_port=local
        if task['condition']=='top':
            datadir=ROOT/'runtime'/out.name/'tor-cache';datadir.mkdir(parents=True,exist_ok=True);datadir.chmod(0o700)
            torrc=d/'torrc'
            torrc.write_text(f'ClientOnly 1\nSocksPort 127.0.0.1:29050\nSocks5Proxy 127.0.0.1:{local}\nControlPort 127.0.0.1:29051\nCookieAuthentication 1\nDataDirectory {datadir}\nAvoidDiskWrites 1\nLog notice stdout\n')
            lf=(d/'tor.log').open('xb');logs.append(lf)
            r['phases']['tor_started']=time.time();tor=sp.Popen(['tor','-f',str(torrc)],stdout=lf,stderr=sp.STDOUT)
            cookie=datadir/'control_auth_cookie'
            wait_until(lambda:tor.poll() is not None or (cookie.exists() and listening(29051)),20,'Tor control timeout')
            if tor.poll() is not None:raise RuntimeError('Tor exited before control ready')
            events=TorEvents(d,cookie)
            wait_until(lambda:tor.poll() is not None or 'Bootstrapped 100%' in (d/'tor.log').read_text(errors='replace'),120,'Tor bootstrap incomplete')
            if tor.poll() is not None:raise RuntimeError('Tor exited during bootstrap')
            r['phases']['tor_bootstrapped']=time.time();request_port=29050
        r['phases']['request_started']=time.time()
        url='https://check.torproject.org/api/ip' if args.probe else 'https://'+task['domain']
        try:
            p=sp.run([sys.executable,'-c',HTTP_WORKER,str(request_port),url,'probe' if args.probe else 'visit'],capture_output=True,text=True,timeout=args.request_timeout)
            r['http']=json.loads(p.stdout);r['http']['worker_returncode']=p.returncode
        except sp.TimeoutExpired:r['http']={'error':'overall_request_timeout','application_ok':False}
        r['phases']['request_finished']=time.time()
        if events:events.snapshot()
        time.sleep(2)
    except Exception as e:r['errors'].append(type(e).__name__+': '+str(e)[:600])
    finally:
        r['phases']['teardown_started']=time.time()
        stop_process(tor)
        if events:events.close()
        stop_process(client);time.sleep(.5)
        for cap in captures.values():cap.stop()
        for f in logs:f.close()
        r['phases']['captures_stopped']=time.time()
    if state:
        try:
            log=remote("from pathlib import Path;import sys;p=Path('/var/log/sing-box-paper3.log');s=p.stat();assert s.st_ino==int(sys.argv[1]) and s.st_size>=int(sys.argv[2]);f=p.open('rb');f.seek(int(sys.argv[2]));sys.stdout.buffer.write(f.read())",state['log_inode'],state['log_offset'])
            (d/'vps-connections.log').write_bytes(log)
        except Exception as e:r['errors'].append('server_log_unavailable: '+str(e)[:200])
    r['views']={};signatures={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures={name:pool.submit(analyze_pcap,c.path) for name,c in captures.items() if c.path.exists()}
        for name,future in futures.items():
            try:
                evidence,sigs=future.result();evidence.update(captures[name].status());r['views'][name]=evidence;signatures[name]=sigs
            except Exception as e:r['errors'].append('pcap_analysis '+name+': '+str(e)[:200])
    r['outer_packet_signature_overlap']=len(signatures.get('client_outer',set())&signatures.get('vps_ingress',set()))
    checks={}
    for name in ['client_outer','pre','vps_ingress','vps_egress']:
        v=r['views'].get(name,{})
        checks[name]=bool(v.get('parse_ok') and v.get('stream_closed_cleanly') and v.get('kernel_drops')==0 and v.get('ssh_packets')==0 and any(f['transport_observed'] for f in v.get('flows',[])))
        if name!='pre':checks[name+'_frame_size']=0<v.get('max_frame_length',0)<=1518
    checks['cross_view_overlap']=r['outer_packet_signature_overlap']>=3
    checks['server_connection_log']=(d/'vps-connections.log').exists() and 'outbound connection to' in (d/'vps-connections.log').read_text(errors='replace')
    if task['condition']=='top':checks['tor_bootstrap']='tor_bootstrapped' in r['phases']
    if args.probe:checks['route_probe']=r.get('http',{}).get('tor_check',{}).get('IsTor')==(task['condition']=='top')
    r['quality_checks']=checks;r['capture_transport_ok']=all(checks.values()) and not r['errors']
    r['eligible']=r['capture_transport_ok'] and r.get('http',{}).get('application_ok',False)
    r['status']='eligible_task' if r['eligible'] else ('http_unsuccessful' if r['capture_transport_ok'] else 'capture_or_transport_failed')
    r['label_scope']='task; individual egress flows require socket/log attribution; failed task PCAPs are discarded'
    # The user requested that failed traffic not enter the dataset. Captures
    # are needed temporarily for validation, then discarded for this and all
    # subsequent failed attempts. Existing failed PCAPs remain untouched.
    r['pcap_retained']=bool(r['eligible'])
    r['discarded_pcap_paths']=[]
    if not r['pcap_retained']:
        for cap in captures.values():
            if cap.path.exists():
                r['discarded_pcap_paths'].append(str(cap.path))
                try:cap.path.unlink()
                except Exception as e:r['errors'].append('pcap_discard_failed '+cap.path.name+': '+str(e)[:200])
        journal(out/'metadata/events.jsonl',{'event':'pcap_discarded','attempt_id':ident,'status':r['status'],'paths':r['discarded_pcap_paths'],'epoch':time.time()})
    r['pcap_count']=len(list(d.glob('*.pcap')))
    r['end_epoch']=time.time();write_new(d/'result.json',r)
    journal(out/'metadata/attempts.jsonl',r)
    print(json.dumps({k:r[k] for k in ['attempt_id','ordinal','status','eligible','errors','quality_checks']}),flush=True)
    return r

def make_recovery_schedule(sites,wrappers,round_id,start_ordinal,seed,pairs=1000):
    rng=random.Random(seed+round_id*100003)
    tasks=[]
    for idx in range(pairs):
        site=rng.choice(sites);wrapper=rng.choice(wrappers)
        conditions=['pure','top'];rng.shuffle(conditions)
        pair_id=f'recovery-r{round_id:03d}-p{idx:05d}-s{site["rank"]:04d}-{wrapper}'
        for condition in conditions:
            ordinal=start_ordinal+len(tasks)+1
            tasks.append(dict(site,wrapper=wrapper,condition=condition,repeat=round_id,pair_id=pair_id,task_id=pair_id+'-'+condition,ordinal=ordinal,recovery_round=round_id))
    return tasks

def load_recovery_schedule(out):
    p=out/'metadata/recovery_schedule.jsonl'
    if not p.exists():return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]

def formal_pcap_count(out,rows):
    total=0
    for row in rows:
        if not row.get('eligible'):continue
        total+=len(list((out/'raw'/row['attempt_id']).glob('*.pcap')))
    return total

def run_schedule(out,tasks,manifest,args):
    done=set();completed=[]
    attempts=out/'metadata/attempts.jsonl'
    if attempts.exists():
        for line in attempts.read_text().splitlines():
            r=json.loads(line);done.add(r['task_id']);completed.append(r)
    recovery=load_recovery_schedule(out);tasks=list(tasks)+recovery
    formal_count=formal_pcap_count(out,completed)
    journal(out/'metadata/events.jsonl',{'event':'runner_started','epoch':time.time(),'pid':os.getpid(),'planned_base':len(tasks)-len(recovery),'planned_recovery':len(recovery),'previously_completed':len(done),'formal_pcap_files':formal_count,'target_pcap_files':args.target_pcap_files})
    consecutive_failures=0;ran=0;recovery_round=(max((x.get('recovery_round',0) for x in recovery),default=0))
    index=0
    while formal_count<args.target_pcap_files and not (out/'STOP').exists():
        if index>=len(tasks):
            recovery_round+=1
            sites=[];seen=set()
            for item in tasks:
                key=(item['rank'],item['domain'])
                if key not in seen:seen.add(key);sites.append({'rank':item['rank'],'domain':item['domain']})
            new_tasks=make_recovery_schedule(sites,args.wrappers.split(','),recovery_round,len(tasks),args.seed,1000)
            with (out/'metadata/recovery_schedule.jsonl').open('a') as f:
                for item in new_tasks:f.write(json.dumps(item,ensure_ascii=False)+'\n')
                f.flush();os.fsync(f.fileno())
            tasks.extend(new_tasks)
            journal(out/'metadata/events.jsonl',{'event':'recovery_schedule_added','epoch':time.time(),'round':recovery_round,'tasks_added':len(new_tasks),'formal_pcap_files':formal_count,'target_pcap_files':args.target_pcap_files})
        task=tasks[index];index+=1
        if task['task_id'] in done:continue
        if shutil.disk_usage(ROOT).free<50*1024**3:raise RuntimeError('less than 50GiB free; stopped without deleting data')
        retry=1
        while (out/'raw'/(task['task_id']+f'-a{retry:02d}')).exists():retry+=1
        r=attempt(out,task,manifest,args,retry);completed.append(r);done.add(task['task_id']);ran+=1
        if r.get('eligible'):formal_count+=r.get('pcap_count',0)
        consecutive_failures=0 if r['capture_transport_ok'] else consecutive_failures+1
        if consecutive_failures>=args.max_consecutive_failures:raise RuntimeError(f'{args.max_consecutive_failures} consecutive capture/transport failures; preserved for diagnosis')
        if args.limit and ran>=args.limit:break
    summary={'epoch':time.time(),'planned_base':len(tasks)-len(recovery),'planned_recovery':len(recovery),'finished_attempts':len(done),'eligible_tasks':sum(x['eligible'] for x in completed),'formal_pcap_files':formal_count,'target_pcap_files':args.target_pcap_files,'target_reached':formal_count>=args.target_pcap_files,'all_planned_attempts_finished':len(done)==len(tasks)}
    journal(out/'metadata/events.jsonl',dict(summary,event='runner_finished'));print(json.dumps(summary),flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dataset',required=True);ap.add_argument('--wrappers',default=','.join(WRAPPERS));ap.add_argument('--sites',type=int,default=200);ap.add_argument('--repeats',type=int,default=5);ap.add_argument('--seed',type=int,default=42);ap.add_argument('--domains');ap.add_argument('--probe',action='store_true');ap.add_argument('--limit',type=int);ap.add_argument('--request-timeout',type=int,default=45);ap.add_argument('--target-pcap-files',type=int,default=12000);ap.add_argument('--max-consecutive-failures',type=int,default=10);args=ap.parse_args()
    if '/' in args.dataset or args.dataset in ('.','..'):raise ValueError('dataset must be a single directory name')
    if any(w not in WRAPPERS for w in args.wrappers.split(',')):raise ValueError('unknown wrapper')
    (ROOT/'runtime').mkdir(exist_ok=True);lock=(ROOT/'runtime/formal-capture.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    out=ROOT/'data/recapture-v2'/args.dataset;manifest,tasks=prepare(out,args)
    policy=out/'metadata/target_policy.json'
    if policy.exists():
        prior=json.loads(policy.read_text())
        if prior.get('target_pcap_files')!=args.target_pcap_files:raise RuntimeError('target PCAP policy mismatch')
    else:
        write_new(policy,{'created_epoch':time.time(),'target_pcap_files':args.target_pcap_files,'count_unit':'retained PCAP file','successful_task_pcaps':'each eligible task requires four observation-point PCAPs','failed_pcap_policy':'delete failed-attempt PCAPs after validation and retain metadata/deletion log','max_consecutive_failures':args.max_consecutive_failures})
    def terminate(signum,frame):raise KeyboardInterrupt('termination requested')
    signal.signal(signal.SIGTERM,terminate)
    offloads=PhysicalOffloads(out)
    try:
        offloads.disable();run_schedule(out,tasks,manifest,args)
    except BaseException as e:
        journal(out/'metadata/events.jsonl',{'event':'runner_stopped','epoch':time.time(),'reason':type(e).__name__+': '+str(e)})
        raise
    finally:offloads.restore()

if __name__=='__main__':main()
