#!/usr/bin/env python3
"""Serial, resumable paired capture. PCAP bytes are written only on Linux.

Failed temporary PCAPs are discarded after validation. Diagnostic metadata is retained.
The request workload is one HTTPS document, not a rendered browser session.
"""
import argparse
import concurrent.futures
from contextlib import contextmanager, nullcontext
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
VPS = os.environ.get('PAPER3_PROXY_IP','216.128.147.81')
REGION = os.environ.get('PAPER3_REGION','chicago')
LOCAL_OFFSET = int(os.environ.get('PAPER3_LOCAL_OFFSET','11000'))
TOR_SOCKS = int(os.environ.get('PAPER3_TOR_SOCKS','29050'))
TOR_CONTROL = int(os.environ.get('PAPER3_TOR_CONTROL','29051'))
SERVER_CONFIG = os.environ.get('PAPER3_SERVER_CONFIG','/etc/paper3/sing-box-v3.json')
SERVER_LOG = os.environ.get('PAPER3_SERVER_LOG','/var/log/sing-box-paper3-v3.log')
SERVER_SERVICE = os.environ.get('PAPER3_SERVER_SERVICE','paper3-sing-box-v3')
CANCELLED = False
CAPTURE_SSH_PORT = int(os.environ.get('PAPER3_CAPTURE_SSH_PORT','22'))
CONTROL_SSH_PORT = int(os.environ.get('PAPER3_CONTROL_SSH_PORT',str(CAPTURE_SSH_PORT)))
DRAIN_BYTES_PER_SECOND_PER_VIEW = 128 * 1024
WRAPPERS = ['ss', 'trojan', 'vless', 'vmess', 'anytls', 'hysteria2']
PORTS = dict(zip(WRAPPERS, range(10080, 10086)))
PORTS.update(dict(zip(['anytls-pad-default','anytls-pad-off','anytls-pad-shift','hy2-base','hy2-salamander','hy2-cc-alt'], range(10110,10116))))
PORTS.update({'tuic':10200,'hysteria1':10201,'shadowtls3':10202,'vless-reality':10204})
SSH = ['ssh', '-i', str(ROOT/'configs/ssh/paper3_capture'), '-o', 'BatchMode=yes',
       '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=10',
       '-o', 'ServerAliveCountMax=3', '-o', 'StrictHostKeyChecking=accept-new', 'root@'+VPS]


def ssh_command(port):
    # Specify each port once, including when capture and control use different ports.
    return SSH[:-1] + ['-p',str(port),SSH[-1]]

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
def drain_buffer(chunks,output,bytes_per_second):
 for data in chunks:
  for offset in range(0,len(data),16384):
   block=data[offset:offset+16384]
   deadline=time.monotonic()+len(block)/bytes_per_second
   time.sleep(max(0,deadline-time.monotonic()))
   output.write(block);output.flush()
chunks=[];size=0;overflow=False;cancelled=False;drain=threading.Event()
p=s.Popen(['tcpdump','-i','enp1s0','-s',sys.argv[3],'-B','4096','-U','-n','-w','-',sys.argv[1]],stdout=s.PIPE,stderr=sys.stderr)
def collect():
 global size,overflow
 while True:
  data=p.stdout.read(65536)
  if not data:break
  if size+len(data)>64*1024**2:
   overflow=True
   sys.stderr.write('CAPTURE_MEMORY_LIMIT_EXCEEDED\n');sys.stderr.flush()
   if p.poll() is None:p.send_signal(signal.SIGINT)
   continue
  chunks.append(data);size+=len(data)
reader=threading.Thread(target=collect,daemon=True);reader.start()
def stop(*unused):
 if p.poll() is None:
  p.send_signal(signal.SIGINT)
  try:p.wait(timeout=15)
  except s.TimeoutExpired:p.terminate();p.wait(timeout=5)
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
def watch():
 global cancelled
 try:
  command=sys.stdin.readline()
  stop()
  if command and sys.stdin.readline().strip()=='DRAIN':drain.set()
  else:cancelled=True;drain.set()
 finally:stop()
threading.Thread(target=watch,daemon=True).start()
while p.poll() is None:
 if sys.argv[2]=='egress':
  r=s.run(['ss','-Hntp'],capture_output=True,text=True,timeout=5)
  rows=[x for x in r.stdout.splitlines() if 'sing-box' in x]
  sys.stderr.write('SOCKETS '+json.dumps({'epoch':time.time(),'rows':rows})+'\n');sys.stderr.flush()
 time.sleep(.5)
reader.join(timeout=10)
if not drain.wait(timeout=1800):sys.exit(1)
if overflow or cancelled:sys.exit(1)
drain_buffer(chunks,sys.stdout.buffer,int(sys.argv[4]))
sys.stdout.buffer.flush()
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
    path=Path(path)
    if path.exists():
        raise FileExistsError(str(path))
    staging=path.with_name(path.name+f'.pending-{os.getpid()}-{time.time_ns()}')
    with staging.open('x') as f:
        json.dump(value,f,ensure_ascii=False,indent=2)
        f.write('\n');f.flush();os.fsync(f.fileno())
    os.rename(staging,path)

def journal(path, value):
    with Path(path).open('a') as f:
        f.write(json.dumps(value,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())

def remote(code, *args, timeout=45):
    global CONTROL_SSH_PORT
    for attempt in range(3):
        port = CONTROL_SSH_PORT if attempt != 1 else (2222 if CONTROL_SSH_PORT==22 else 22)
        try:
            result = sp.run(ssh_command(port)+[shlex.join(['python3','-c',code,*map(str,args)])],
                            capture_output=True,timeout=timeout+15*attempt,check=True).stdout
            CONTROL_SSH_PORT = port
            return result
        except sp.CalledProcessError as error:
            if error.returncode!=255:
                raise
            failure='SSH '+(error.stderr or b'').decode(errors='replace')[-250:]
        except (sp.TimeoutExpired,OSError) as error:
            failure=type(error).__name__
        directory=ROOT/'data/recapture-v3/regions'/REGION/'metadata'
        directory.mkdir(parents=True,exist_ok=True)
        journal(directory/'control_read_retries.jsonl',{'epoch':time.time(),'attempt':attempt+1,'proxy_ip':VPS,'port':port,'failure':failure})
        if attempt<2:
            time.sleep(2**attempt)
    raise RuntimeError(f'SSH control read to {VPS} failed after three attempts: {failure}')

def wait_until(check, timeout, message):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if check(): return
        time.sleep(.2)
    raise RuntimeError(message)

@contextmanager
def network_io(exclusive=False):
    # Regional locks isolate each proxy's application and capture processes.
    # One rate-limited paired drain can overlap the other proxy regions.
    if not exclusive:
        yield
        return
    with (ROOT/'runtime/regional-network-io.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle,fcntl.LOCK_UN)

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.2):return True
    except OSError:return False

class Capture:
    def __init__(self, directory, name, bpf, interface=None, snaplen=0):
        self.path=directory/(name+'.pcap');self.log=directory/(name+'.capture.log')
        self.lf=self.log.open('xb');self.output=None;self.is_remote=interface is None
        if self.is_remote:
            self.output=self.path.open('xb')
            cmd=ssh_command(CAPTURE_SSH_PORT)+[shlex.join(['python3','-u','-c',REMOTE_CAPTURE,bpf,'egress' if name=='vps_egress' else 'ingress',str(snaplen),str(DRAIN_BYTES_PER_SECOND_PER_VIEW)])]
            self.p=sp.Popen(cmd,stdin=sp.PIPE,stdout=self.output,stderr=self.lf)
        else:
            cmd=['tcpdump','-i',interface,'-s',str(snaplen),'-B','4096','-U','-n','-w',str(self.path),bpf]
            self.p=sp.Popen(cmd,stdout=sp.DEVNULL,stderr=self.lf)
        self.closed=False;self.clean=False;self.drain_wait_seconds=0;self.drain_transfer_seconds=0
        self.stop_requested=False
        self.stop_request_error=False

    def ready(self):
        if self.p.poll() is not None:raise RuntimeError('capture exited: '+self.log.read_text()[-500:])
        return 'listening on' in self.log.read_text(errors='replace')

    def request_stop(self):
        """End packet collection before waiting for the shared transfer window."""
        if self.closed or self.stop_requested:
            return
        self.stop_requested=True
        if self.p.poll() is not None:
            return
        try:
            if self.is_remote:
                if CANCELLED:
                    self.p.stdin.close()
                else:
                    self.p.stdin.write(b'STOP\n')
                    self.p.stdin.flush()
            else:
                self.p.send_signal(signal.SIGINT)
        except OSError:
            self.stop_request_error=True
            if self.p.poll() is None:
                self.p.terminate()

    def stop(self, drain_lock_held=False):
        if self.closed:return
        try:
            self.request_stop()
            if self.p.poll() is None:
                if self.is_remote:
                    if CANCELLED:
                        self.p.wait(timeout=20)
                    else:
                        waiting=time.monotonic()
                        transfer_window=nullcontext() if drain_lock_held else network_io(exclusive=True)
                        with transfer_window:
                            if not drain_lock_held:
                                self.drain_wait_seconds=time.monotonic()-waiting
                            started=time.monotonic()
                            self.p.stdin.write(b'DRAIN\n');self.p.stdin.flush();self.p.stdin.close()
                            self.p.wait(timeout=600)
                            self.drain_transfer_seconds=time.monotonic()-started
            self.p.wait(timeout=600 if self.is_remote else 15)
            self.clean=self.p.returncode==0 and not self.stop_request_error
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
        return {'stream_closed_cleanly':self.clean,'kernel_drops':int(dropped[-1]) if dropped else None,
                'drain_wait_seconds':self.drain_wait_seconds,'drain_transfer_seconds':self.drain_transfer_seconds}


def stop_captures(captures):
    """Drain both remote views of a visit inside one exclusive link window."""
    captures=list(captures)
    for capture in captures:
        capture.request_stop()
    remote=[capture for capture in captures if capture.is_remote]
    if CANCELLED or not remote:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda capture:capture.stop(),captures))
        return
    waiting=time.monotonic()
    with network_io(exclusive=True):
        waited=time.monotonic()-waiting
        for capture in remote:
            capture.drain_wait_seconds=waited
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda capture:capture.stop(drain_lock_held=True),captures))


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
        self.file=(directory/'tor-control.jsonl').open('x');self.sock=socket.create_connection(('127.0.0.1',TOR_CONTROL),timeout=3)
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
    cmd=['tshark','-n','-r',str(path),'-d','udp.port==10085,quic','-d','udp.port==10113,quic','-d','udp.port==10115,quic','-d','udp.port==10200,quic','-d','udp.port==10201,quic','-T','fields','-E','occurrence=f']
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
        if sport in [22,2222] or dport in [22,2222]:ssh_packets+=1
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
            if udp_payload:signatures.add(('udp',integer(ul),hashlib.sha256(bytes.fromhex(udp_payload.replace(':',''))[:32]).hexdigest()))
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
p=pathlib.Path('/etc/paper3/sing-box-v3.json');c=json.loads(p.read_text());s=pathlib.Path('/var/log/sing-box-paper3-v3.log').stat()
def status(command):
 try:return subprocess.run(command,capture_output=True,text=True,timeout=5).stdout.strip()
 except subprocess.TimeoutExpired:return 'query_timeout'
print(json.dumps({'epoch':time.time(),'nat_client':os.environ['SSH_CONNECTION'].split()[0],'config_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'route':c.get('route'),'log_inode':s.st_ino,'log_offset':s.st_size,'load':os.getloadavg(),'memory':pathlib.Path('/proc/meminfo').read_text(),'service_active':status(['systemctl','is-active','paper3-sing-box-v3']),'clock_sync':status(['timedatectl','show','-p','NTPSynchronized'])}))"""
    code=code.replace('/etc/paper3/sing-box-v3.json',SERVER_CONFIG).replace('/var/log/sing-box-paper3-v3.log',SERVER_LOG).replace('paper3-sing-box-v3',SERVER_SERVICE)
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
    r=dict(task,attempt_id=ident,collector_sha256=digest(__file__),start_epoch=time.time(),phases={},errors=[],raw_directory=str(d),local_endpoint='192.168.34.15')
    journal(out/'metadata/events.jsonl',dict(r,event='started'))
    w=task['wrapper'];port=PORTS[w];local=port+LOCAL_OFFSET
    captures={};client=tor=events=None;logs=[];state=None
    try:
        if listening(local) or listening(TOR_SOCKS) or listening(TOR_CONTROL):raise RuntimeError('task ports occupied; refusing parallel use')
        state=server_state();r['server_start_state']=state
        if state['config_sha256']!=manifest['vps_config_sha256']:raise RuntimeError('VPS configuration changed')
        if state['load'][0]>2:raise RuntimeError('VPS load exceeds capture limit')
        proto='udp' if w.startswith('hy2-') or w in ['hysteria2','hysteria1','tuic'] else 'tcp'
        filters={'client_outer':f'host {VPS} and {proto} port {port}', 'pre':f'tcp port {local}', 'vps_ingress':f'host {state["nat_client"]} and {proto} port {port}', 'vps_egress':'(tcp or udp) and not (port 22 or port 2222 or port 53 or portrange 10080-10299)'}
        r['capture_filters']=filters
        r['capture_snaplen']={name:(256 if name!='pre' and task.get('workload_type') in ['W3','W5'] else 0) for name in filters}
        r['udp_signature_policy']='UDP original length and first 32 captured payload bytes, SHA-256'
        for name,bpf in filters.items():
            captures[name]=Capture(d,name,bpf,{'client_outer':'ens21f0','pre':'lo'}.get(name),snaplen=r['capture_snaplen'][name])
        for cap in captures.values():wait_until(cap.ready,20,'tcpdump readiness timeout')
        r['phases']['captures_ready']=time.time()
        lf=(d/'client.log').open('xb');logs.append(lf)
        client=sp.Popen(['/usr/local/bin/sing-box','run','-c',str(out/'configs'/(w+'.json'))],stdout=lf,stderr=sp.STDOUT)
        wait_until(lambda:client.poll() is not None or listening(local),10,'wrapper listener timeout')
        if client.poll() is not None:raise RuntimeError('wrapper process exited')
        request_port=local
        if w.startswith('anytls-pad-') or (w=='anytls' and task.get('campaign_id','').startswith(('c5-','c6-'))):
            run_warmup(local, port, client.pid, r)
        with network_io():
            if task['condition']=='top':
                datadir=ROOT/'runtime'/'regions'/REGION/out.name/'tor-cache';datadir.mkdir(parents=True,exist_ok=True);datadir.chmod(0o700)
                torrc=d/'torrc'
                torrc.write_text(f'ClientOnly 1\nSocksPort 127.0.0.1:{TOR_SOCKS}\nSocks5Proxy 127.0.0.1:{local}\nControlPort 127.0.0.1:{TOR_CONTROL}\nCookieAuthentication 1\nDataDirectory {datadir}\nAvoidDiskWrites 1\nLog notice stdout\n')
                lf=(d/'tor.log').open('xb');logs.append(lf)
                r['phases']['tor_started']=time.time();tor=sp.Popen(['tor','-f',str(torrc)],stdout=lf,stderr=sp.STDOUT)
                cookie=datadir/'control_auth_cookie'
                wait_until(lambda:tor.poll() is not None or (cookie.exists() and listening(TOR_CONTROL)),20,'Tor control timeout')
                if tor.poll() is not None:raise RuntimeError('Tor exited before control ready')
                events=TorEvents(d,cookie)
                wait_until(lambda:tor.poll() is not None or 'Bootstrapped 100%' in (d/'tor.log').read_text(errors='replace'),120,'Tor bootstrap incomplete')
                if tor.poll() is not None:raise RuntimeError('Tor exited during bootstrap')
                r['phases']['tor_bootstrapped']=time.time();request_port=TOR_SOCKS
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
        stop_captures(captures.values())
        for f in logs:f.close()
        r['phases']['captures_stopped']=time.time()
    if state:
        try:
            code="from pathlib import Path;import sys;p=Path("+repr(SERVER_LOG)+");s=p.stat();assert s.st_ino==int(sys.argv[1]) and s.st_size>=int(sys.argv[2]);f=p.open('rb');f.seek(int(sys.argv[2]));sys.stdout.buffer.write(f.read())"
            log=remote(code,state['log_inode'],state['log_offset'])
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
        checks[name]=bool(v.get('parse_ok') and v.get('stream_closed_cleanly') and v.get('kernel_drops')==0 and v.get('ssh_packets')==0 and any(f['transport_observed'] or (w=='hy2-salamander' and f['transport']=='udp' and f['bidirectional_payload']) for f in v.get('flows',[])))
        if name!='pre':checks[name+'_frame_size']=0<v.get('max_frame_length',0)<=1518
    checks['cross_view_overlap']=r['outer_packet_signature_overlap']>=3
    checks['server_connection_log']=(d/'vps-connections.log').exists() and 'outbound connection to' in (d/'vps-connections.log').read_text(errors='replace')
    if task['condition']=='top':checks['tor_bootstrap']='tor_bootstrapped' in r['phases']
    if args.probe:checks['route_probe']=r.get('http',{}).get('tor_check',{}).get('IsTor')==(task['condition']=='top')
    if (d/'client_outer.pcap').exists():
        try:
            r['outer_evidence']=inspect_outer(d/'client_outer.pcap', port, r)
            checks['direction']=r['outer_evidence']['direction_valid']
        except Exception as e:
            r['errors'].append('direction/extraction: '+str(e))
            checks['direction']=False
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
    r['region']=REGION
    r['proxy_ip']=VPS
    r['global_proxy_lane_count_at_capture']=3
    r['remote_capture_transport']={'buffer':'bounded RAM only','ssh_port':CAPTURE_SSH_PORT,'limit_mib_per_remote_capture':64,'vps_pcap_disk_writes':False,'drain':'one rate-limited paired drain, concurrent with other regions application traffic','bytes_per_second_per_view':DRAIN_BYTES_PER_SECOND_PER_VIEW,'maximum_concurrent_draining_visits':1}
    r['control_ssh_port']=CONTROL_SSH_PORT
    r['pcap_count']=len(list(d.glob('*.pcap')))
    r['wrapper']=r.get('protocol',w)
    r['observable_family']=r.get('outer_evidence',{}).get('observable_family')
    r['tor_process_uptime_s']=r['phases'].get('request_started',0)-r['phases']['tor_started'] if 'tor_started' in r['phases'] and 'request_started' in r['phases'] else None
    if task.get('workload_type')=='steady':
        r['session_id_steady']=ident
        for visit in (r.get('http') or {}).get('visits',[]):
            visit['session_id_steady']=ident
            visit['visit_index_in_session']=visit['visit_index']
            visit['tor_process_uptime_s']=visit['start_epoch']-r['phases']['tor_started'] if 'tor_started' in r['phases'] else None
    if w.startswith('anytls-pad-'):
        sessions=r.get('outer_evidence',{}).get('target_new_connection_count',0)
        log_path=d/'client.log'
        streams=max(0,log_path.read_text(errors='replace').count('inbound connection to ')-1) if log_path.exists() else 0
        r['anytls_session_reuse']={'warmup_to_target':False,'target_new_sessions':sessions,'target_streams_logged':streams,'intra_task_reuse_detected':streams>sessions if sessions else None}
    if task.get('campaign_id','').startswith(('c5-','c6-')):
        for field in ['request_count','reconnect_count','content_drift','conditional_support']:
            if field in r.get('http',{}):r[field]=r['http'][field]
    r['end_epoch']=time.time();write_new(d/'result.json',r)
    journal(out/'metadata/attempts.jsonl',r)
    print(json.dumps({k:r[k] for k in ['attempt_id','ordinal','status','eligible','errors','quality_checks']}),flush=True)
    return r

WARMUP_HTTP_WORKER = HTTP_WORKER
V3 = ROOT/'data/recapture-v3'


def run_warmup(local_port, server_port, client_pid, result):
    result['phases']['warmup_started'] = time.time()
    with network_io():
        worker = sp.run([sys.executable, '-c', WARMUP_HTTP_WORKER, str(local_port),
                         'https://example.com/', 'visit'], capture_output=True, text=True, timeout=45)
    result['warmup_http'] = json.loads(worker.stdout)
    if not result['warmup_http'].get('application_ok'):
        raise RuntimeError('AnyTLS warmup request unsuccessful')
    result['phases']['warmup_request_finished'] = time.time()
    time.sleep(14)
    sockets = sp.check_output(['ss', '-Hntp'], text=True)
    active = [line for line in sockets.splitlines()
              if f'{VPS}:{server_port}' in line
              and f'pid={client_pid},' in line and line.startswith('ESTAB')]
    if active:
        raise RuntimeError('AnyTLS warmup session remains open')
    result['phases']['warmup_closed'] = time.time()
    result['anytls_session_reuse'] = False


def inspect_outer(path, port, result):
    fields = ['frame.time_epoch', 'ip.src', 'ip.dst', 'tcp.srcport', 'tcp.dstport',
              'udp.srcport', 'udp.dstport', 'tcp.stream', 'udp.stream',
              'tcp.flags.syn', 'tcp.flags.ack', 'tcp.len', 'udp.length',
              'tls.record.content_type', 'tls.record.opaque_type', 'tls.record.length', 'quic.header_form', 'tls.handshake.type']
    command = ['tshark', '-n', '-r', str(path)]
    if port != 10080:
        command += ['-d', f'tcp.port=={port},tls']
    if port in [10085, 10113, 10115, 10200, 10201]:
        command += ['-d', f'udp.port=={port},quic']
    command += ['-T', 'fields', '-E', 'occurrence=a']
    for field in fields:
        command += ['-e', field]
    output = sp.check_output(command, text=True, stderr=sp.DEVNULL)
    flows = {}
    quic_headers = 0
    tls_client_hello = False
    for line in output.splitlines():
        values = line.split('\t')
        values += ['']*(len(fields)-len(values))
        epoch, source, dest, ts, td, us, ud, tcp_id, udp_id, syn, ack, tcp_len, udp_len, tls_types, opaque_types, tls_lengths, quic, handshake_types = values
        if not source or not (ts or us):
            continue
        transport = 'tcp' if ts else 'udp'
        stream = transport+':'+(tcp_id if ts else udp_id)
        direction = 'up' if source == '192.168.34.15' else 'down'
        if source != '192.168.34.15' and dest != '192.168.34.15':
            raise RuntimeError('outer packet has no registered client endpoint')
        flow = flows.setdefault(stream, {'transport': transport, 'first_epoch': float(epoch),
                                          'first_direction': direction, 'first_syn_direction': None,
                                          'first_client_datagram_direction': None,
                                          'up_tls_application_record_lengths': [], 'directions': set()})
        flow['directions'].add(direction)
        if transport == 'tcp' and syn == '1' and ack != '1' and flow['first_syn_direction'] is None:
            flow['first_syn_direction'] = direction
            if direction != 'up':
                raise RuntimeError('first initiating SYN is not up')
        if transport == 'udp' and source == '192.168.34.15' and flow['first_client_datagram_direction'] is None:
            flow['first_client_datagram_direction'] = direction
            if direction != 'up':
                raise RuntimeError('first client datagram is not up')
        if (result.get('permitted_use')!='sealed_heldout_workload' and direction == 'up'
                and '23' in tls_types.split(',')+opaque_types.split(',')):
            for length in tls_lengths.split(','):
                if length.isdigit() and int(length)>5:
                    flow['up_tls_application_record_lengths'].append(int(length))
        quic_headers += sum(x == '1' for x in quic.split(','))
        if direction == 'up' and transport == 'tcp' and '1' in handshake_types.split(','):
            tls_client_hello = True
    warmup_end = result.get('phases', {}).get('warmup_closed', 0)
    for flow in flows.values():
        flow['connection_role'] = 'warmup' if flow['first_epoch'] < warmup_end else 'target_lifetime'
        flow['directions'] = sorted(flow['directions'])
        flow['up_tls_application_record_lengths'] = flow['up_tls_application_record_lengths'][:12]
    target_flows = [flow for flow in flows.values() if flow['connection_role'] == 'target_lifetime']
    if not target_flows:
        raise RuntimeError('no new target connection after warmup')
    udp = port in [10085, 10113, 10114, 10115, 10200, 10201]
    family = ('udp_quic_visible' if quic_headers else 'udp_opaque') if udp else (
        'tcp_tls_visible' if tls_client_hello else 'tcp_opaque')
    return {'direction_valid': True, 'local_endpoint': '192.168.34.15', 'observable_family': family,
            'quic_long_headers': quic_headers, 'tls_client_hello_observed': tls_client_hello, 'connections': flows,
            'target_new_connection_count': len(target_flows)}


def task_metadata(site, arm, condition, ordinal, pair_id, campaign, repeat):
    spec = json.loads((V3/'registry/arm_registry_v3.json').read_text())[arm]
    return {'rank': ordinal, 'domain': site, 'wrapper': arm, 'protocol': spec['wrapper'],
            'condition': condition, 'repeat': repeat, 'pair_id': pair_id,
            'task_id': pair_id+'-'+condition, 'ordinal': ordinal,
            'campaign_id': campaign, 'arm_id': arm if campaign.startswith('c1') else None,
            'carrier_id': arm, 'carrier_config_sha256': spec['client_config_sha256'],
            'inbound_port': spec['port'], 'workload_type': 'W1', 'session_mode': 'fresh',
            'site_partition': 'train', 'prescreen_status': 'prior_train_both_conditions_success',
            'padding_scheme_sha256': hashlib.sha256(json.dumps(spec.get('padding_scheme')).encode()).hexdigest() if spec['wrapper']=='anytls' else None,
            'hy2_obfs': spec.get('hy2_obfs'), 'hy2_cc': spec.get('hy2_cc')}


def prepare_supplement(stage, run_name=None, arm_filter=None):
    out = V3/'c1-intervention'/(run_name or stage)
    for folder in ['metadata', 'configs', 'raw', 'logs']:
        (out/folder).mkdir(parents=True, exist_ok=True)
    state = server_state()
    if state['route'] != {'final': 'direct'} or state['service_active'] != 'active':
        raise RuntimeError('VPS supplementary proxy service unavailable')
    sites = json.loads((V3/'registry/c1_sites.json').read_text())['sites']
    arms = json.loads((V3/'registry/arm_registry_v3.json').read_text())
    if arm_filter:
        arms = {arm: spec for arm, spec in arms.items() if arm in arm_filter.split(',')}
        if not arms:
            raise RuntimeError('no registered arms selected')
    for arm in arms:
        target = out/'configs'/(arm+'.json')
        content = (V3/'registry/client_templates'/(arm+'.json')).read_text()
        if target.exists():
            if target.read_text() != content:
                raise RuntimeError('client configuration drift')
        else:
            with target.open('x') as handle:
                handle.write(content)
            target.chmod(0o600)
    rng = random.Random(42)
    tasks = []
    if stage == 'pilot':
        for index in range(5):
            arm_order = list(arms)
            rng.shuffle(arm_order)
            for arm in arm_order:
                pair = f'pilot-i{index+1:02d}-{arm}'
                tasks.append(task_metadata(sites[index], arm, 'pure', len(tasks)+1, pair, 'c1-pilot', index+1))
    else:
        for repeat in range(1, 4):
            ordered_sites = sites[:]
            rng.shuffle(ordered_sites)
            for index, site in enumerate(ordered_sites):
                for family in ['anytls', 'hysteria2']:
                    arm_order = [arm for arm, spec in arms.items() if spec['wrapper'] == family]
                    rng.shuffle(arm_order)
                    for arm in arm_order:
                        conditions = ['pure', 'top']
                        rng.shuffle(conditions)
                        pair = f'c1-r{repeat:02d}-s{index+1:03d}-{arm}'
                        for condition in conditions:
                            tasks.append(task_metadata(site, arm, condition, len(tasks)+1, pair, 'c1', repeat))
    schedule = out/'metadata/schedule.json'
    if schedule.exists():
        if json.loads(schedule.read_text()) != tasks:
            raise RuntimeError('schedule changed')
    else:
        write_new(schedule, tasks)
    manifest = {'created_epoch': time.time(), 'stage': stage, 'collector_sha256': digest(__file__),
                'vps_config_sha256': state['config_sha256'], 'source_guide': '2026-11-06-paper3-supplementary-capture-guide.md',
                'planned_task_slots': len(tasks), 'success_task_goal': len(tasks), 'pcaps_per_success': 4,
                'failure_policy': 'discard failed temporary PCAP, retain attempt metadata and logs',
                'retention_semantics': 'task-level labels with warmup/bootstrap/request phases and outer connection roles',
                'registry_sha256': {p.name: digest(p) for p in (V3/'registry').glob('*.json')},
                'sing_box': sp.check_output(['/usr/local/bin/sing-box', 'version'], text=True),
                'tor': sp.check_output(['tor', '--version'], text=True), 'concurrency': 1,
                'client_local_endpoint': '192.168.34.15', 's0_s1_model_analysis': 'sealed'}
    path = out/'metadata/manifest.json'
    if path.exists():
        previous = json.loads(path.read_text())
        if previous['collector_sha256'] != manifest['collector_sha256'] or previous['vps_config_sha256'] != manifest['vps_config_sha256']:
            raise RuntimeError('run code/config changed')
        manifest = previous
    else:
        write_new(path, manifest)
    return out, tasks, manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=['pilot', 'formal'], default='pilot')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--run-name')
    parser.add_argument('--arm-filter')
    args = parser.parse_args()
    args.probe = False
    args.request_timeout = 45
    lock = (ROOT/'runtime/formal-capture.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    out, tasks, manifest = prepare_supplement(args.stage, args.run_name, args.arm_filter)
    if args.stage == 'formal':
        gate = V3/'reports/c1_intervention_acceptance.json'
        if not gate.exists() or not json.loads(gate.read_text()).get('all_arms_passed'):
            raise RuntimeError('C1 intervention pilot validation has not passed')
        if json.loads(gate.read_text())['vps_config_sha256'] != manifest['vps_config_sha256']:
            raise RuntimeError('pilot acceptance does not match server configuration')
    records = []
    history = out/'metadata/attempts.jsonl'
    if history.exists():
        records = [json.loads(line) for line in history.read_text().splitlines()]
    successful = {row['task_id'] for row in records if row.get('eligible')}
    attempted = {row['task_id'] for row in records}
    settings = PhysicalOffloads(out)
    def terminate(signum, frame):
        raise KeyboardInterrupt('termination requested')
    signal.signal(signal.SIGTERM, terminate)
    ran = 0
    consecutive = 0
    try:
        settings.disable()
        retry_waves = 1 if args.stage == 'pilot' else 3
        for wave in range(retry_waves):
            for task in tasks:
                if task['task_id'] in (attempted if args.stage == 'pilot' else successful):
                    continue
                if (out/'STOP').exists() or (args.limit and ran >= args.limit):
                    break
                if shutil.disk_usage(ROOT).free < 50*1024**3:
                    raise RuntimeError('less than 50 GiB free')
                retry = 1
                while (out/'raw'/(task['task_id']+f'-a{retry:02d}')).exists():
                    retry += 1
                row = attempt(out, task, manifest, args, retry)
                records.append(row)
                if row['eligible']:
                    successful.add(task['task_id'])
                attempted.add(task['task_id'])
                consecutive = 0 if row['capture_transport_ok'] else consecutive+1
                if consecutive >= 3:
                    raise RuntimeError('three consecutive capture/transport failures')
                ran += 1
            if len(successful) == len(tasks) or (out/'STOP').exists() or (args.limit and ran >= args.limit):
                break
        completed = len(successful) == len(tasks)
        journal(out/'metadata/events.jsonl', {
            'event': 'stage_finished' if completed else 'stage_incomplete', 'epoch': time.time(),
            'stage': args.stage, 'attempts_this_run': ran, 'successful_tasks': len(successful),
            'successful_task_goal': len(tasks), 'valid_pcap_files': 4*len(successful),
            'pending_task_ids': [task['task_id'] for task in tasks if task['task_id'] not in successful]})
        if args.stage == 'formal' and not completed:
            raise RuntimeError('C1 successful task goal incomplete after three waves; pending slots recorded')
    finally:
        settings.restore()


if __name__ == '__main__':
    raise SystemExit('Use paper3_region_worker.py as the regional capture entry point.')
