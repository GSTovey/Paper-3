#!/usr/bin/env python3
"""Align Darkflow packet sequences with exact PCAP frame/payload sequences."""
from __future__ import annotations
import argparse,csv,gzip,json,os,struct,time
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path

def args():
 p=argparse.ArgumentParser()
 p.add_argument('--pcap-root',type=Path,required=True)
 p.add_argument('--darkflow-root',type=Path,required=True)
 p.add_argument('--flow-manifest',type=Path,required=True)
 p.add_argument('--alignment-out',type=Path,required=True)
 p.add_argument('--payload-out',type=Path,required=True)
 p.add_argument('--summary',type=Path,required=True)
 return p.parse_args()

def parse_seq(row,k):
 try:return [int(x) for x in json.loads(row.get(k,'') or '')]
 except:return []

def parse_ts(v):
 v=(v or '').strip()
 for fmt in ('%Y-%m-%d %H:%M:%S.%f UTC','%Y-%m-%d %H:%M:%S UTC'):
  try:return int(datetime.strptime(v,fmt).replace(tzinfo=timezone.utc).timestamp()*1_000_000)
  except ValueError:pass
 return 0

def parse_l3(data,link):
 if link==1:
  if len(data)<14:return None
  off=14; et=int.from_bytes(data[12:14],'big')
  while et in (0x8100,0x88a8,0x9100) and len(data)>=off+4:
   et=int.from_bytes(data[off+2:off+4],'big');off+=4
  if et==0x0800: ip=data[off:]; ver=4
  elif et==0x86dd: ip=data[off:];ver=6
  else:return None
 elif link in (0,101):
  ip=data[4:] if link==0 and len(data)>=4 else data
  if not ip:return None
  ver=ip[0]>>4
 else:return None
 if ver==4:
  if len(ip)<20:return None
  ihl=(ip[0]&15)*4
  if len(ip)<ihl:return None
  proto=ip[9];src='.'.join(map(str,ip[12:16]));dst='.'.join(map(str,ip[16:20])); total=int.from_bytes(ip[2:4],'big'); l4=ip[ihl:]
  ip_payload=max(0,min(len(ip),total)-ihl)
 elif ver==6:
  if len(ip)<40:return None
  proto=ip[6];src=':'.join(f'{ip[i]:02x}{ip[i+1]:02x}' for i in range(8,24,2));dst=':'.join(f'{ip[i]:02x}{ip[i+1]:02x}' for i in range(24,40,2));l4=ip[40:];total=40+int.from_bytes(ip[4:6],'big');ip_payload=max(0,min(len(ip),total)-40)
 else:return None
 if proto==6 and len(l4)>=20:
  sp=int.from_bytes(l4[:2],'big');dp=int.from_bytes(l4[2:4],'big'); off=((l4[12]>>4)&15)*4; flags=l4[13];payload=max(0,ip_payload-off)
  return (src,sp,dst,dp,proto,total,payload,flags)
 if proto==17 and len(l4)>=8:
  sp=int.from_bytes(l4[:2],'big');dp=int.from_bytes(l4[2:4],'big');ulen=int.from_bytes(l4[4:6],'big');payload=max(0,min(ip_payload,ulen)-8)
  return (src,sp,dst,dp,proto,total,payload,0)
 return None

def pcap_packets(path):
 out=defaultdict(list)
 with open(path,'rb') as f:
  gh=f.read(24)
  if len(gh)!=24: return out
  magic=gh[:4]
  if magic in (b'\xd4\xc3\xb2\xa1',b'\x4d\x3c\xb2\xa1'): endian='<'
  elif magic in (b'\xa1\xb2\xc3\xd4',b'\xa1\xb2\x3c\x4d'): endian='>'
  else:return out
  _,_,_,_,_,snap,link=struct.unpack(endian+'IHHiiii',gh)
  use_ns=magic in (b'\x4d\x3c\xb2\xa1',b'\xa1\xb2\x3c\x4d')
  frame=0
  while True:
   h=f.read(16)
   if not h:break
   if len(h)!=16:break
   sec,frac,inc,orig=struct.unpack(endian+'IIII',h);data=f.read(inc)
   if len(data)!=inc:break
   q=parse_l3(data,link)
   if q:
    src,sp,dst,dp,proto,total,payload,flags=q
    ts=sec*1_000_000+(frac//1000 if use_ns else frac)
    conv=(tuple(sorted(((src,sp),(dst,dp)))),proto)
    out[conv].append({'ts':ts,'src':src,'sp':sp,'dst':dst,'dp':dp,'proto':proto,'length':total,'payload':payload,'flags':flags,'frame_index':frame})
   frame+=1
 return out

def match(row,packets):
 dirs=parse_seq(row,'pkt_dir_seq');lens=parse_seq(row,'pkt_len_seq');usec=parse_seq(row,'pkt_usec_seq')
 if not dirs or len(dirs)!=len(lens) or len(dirs)!=len(usec):return None,'bad_darkflow_sequence'
 src=row['src_ip'];sp=int(row['src_port']);dst=row['dst_ip'];dp=int(row['dst_port']);proto=int(row['ip_protocol']);first=parse_ts(row['first_timestamp'])
 conv=(tuple(sorted(((src,sp),(dst,dp)))),proto);ps=packets.get(conv,[])
 candidates=[]
 for i,p in enumerate(ps):
  if p['ts']!=first or (p['src'],p['sp'],p['dst'],p['dp'])!=(src,sp,dst,dp) or p['length']!=lens[0]:continue
  if i+len(dirs)>len(ps):continue
  ok=True
  for j,(d,l,t) in enumerate(zip(dirs,lens,usec)):
   q=ps[i+j]
   want=(src,sp,dst,dp) if d>0 else (dst,dp,src,sp)
   if (q['src'],q['sp'],q['dst'],q['dp'])!=want or q['length']!=l or q['ts']-first!=t:
    ok=False;break
  if ok:candidates.append(i)
 if len(candidates)==1:
  i=candidates[0]; seg=ps[i:i+len(dirs)]
  return {'payload_lengths':[q['payload'] for q in seg],'frame_indices':[q['frame_index'] for q in seg],'raw_flags':[q['flags'] for q in seg]},'exact'
 if not candidates:return None,'no_exact_match'
 return None,'ambiguous_match'

def main():
 a=args();a.alignment_out.parent.mkdir(parents=True,exist_ok=True);a.payload_out.parent.mkdir(parents=True,exist_ok=True)
 rows_by_cap=defaultdict(list)
 with a.flow_manifest.open(encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f):rows_by_cap[r['capture_id']].append(r)
 fields=['flow_id','capture_id','status','darkflow_packet_count','matched_packet_count','unmatched_reason','raw_frame_index_unique','direction_match','length_match','timestamp_match']
 counts=Counter();total=0;matched=0;event_count=0
 with a.alignment_out.open('w',encoding='utf-8',newline='') as af,gzip.open(a.payload_out,'wt',encoding='utf-8') as pf:
  w=csv.DictWriter(af,fieldnames=fields);w.writeheader()
  for cap,rows in sorted(rows_by_cap.items()):
   packets=pcap_packets(a.pcap_root/Path(cap.removeprefix('pcap/')))
   darkflow_rows=[]
   with (a.darkflow_root/Path(cap.removeprefix('pcap/')).with_suffix('.csv')).open(encoding='utf-8',newline='') as df:
    darkflow_rows=list(csv.DictReader(df))
   for r in rows:
    total+=1
    drow=darkflow_rows[int(r['flow_index'])] if int(r['flow_index']) < len(darkflow_rows) else {}
    joined={**r, **drow}
    seq=parse_seq(joined,'pkt_dir_seq')
    extra,reason=match(joined,packets)
    status='exact' if extra else 'unmatched';counts[reason]+=1
    if extra:
     matched+=1;event_count+=len(extra['payload_lengths'])
     pf.write(json.dumps({'flow_id':r['flow_id'],'payload_lengths':extra['payload_lengths'],'frame_indices':extra['frame_indices'],'raw_flags':extra['raw_flags']},separators=(',',':'))+'\n')
    w.writerow({'flow_id':r['flow_id'],'capture_id':cap,'status':status,'darkflow_packet_count':len(seq),'matched_packet_count':len(extra['payload_lengths']) if extra else 0,'unmatched_reason':'' if extra else reason,'raw_frame_index_unique':int(len(set(extra['frame_indices']))==len(extra['frame_indices'])) if extra else 0,'direction_match':int(bool(extra)),'length_match':int(bool(extra)),'timestamp_match':int(bool(extra))})
 summary={'flow_count':total,'exact_flow_matches':matched,'unmatched_flow_count':total-matched,'event_count_exact':event_count,'reasons':dict(counts),'payload_output':str(a.payload_out),'alignment_output':str(a.alignment_out)}
 a.summary.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
