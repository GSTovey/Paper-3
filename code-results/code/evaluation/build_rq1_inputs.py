#!/usr/bin/env python3
"""Build the frozen formal RQ1 target_outer manifest and exact-payload events."""
from __future__ import annotations
import argparse,csv,gzip,json
from collections import Counter,defaultdict
from pathlib import Path

def parse_args():
 p=argparse.ArgumentParser()
 p.add_argument('--flow-manifest',type=Path,required=True)
 p.add_argument('--capture-index',type=Path,required=True)
 p.add_argument('--payload-alignment',type=Path,required=True)
 p.add_argument('--payload-sequences',type=Path,required=True)
 p.add_argument('--events-dir',type=Path,required=True)
 p.add_argument('--out-dir',type=Path,required=True)
 p.add_argument('--node-map',type=Path,required=True)
 return p.parse_args()

def main():
 a=parse_args();a.out_dir.mkdir(parents=True,exist_ok=True);event_out=a.out_dir/'events';event_out.mkdir(parents=True,exist_ok=True)
 capidx={r['capture_id']:r for r in csv.DictReader(a.capture_index.open(encoding='utf-8-sig',newline=''))}
 node_hash={}
 for r in csv.DictReader(a.node_map.open(encoding='utf-8-sig',newline='')): node_hash.setdefault(r['node_id'],r.get('mihomo_sha256',''))
 alignment={r['flow_id']:r for r in csv.DictReader(a.payload_alignment.open(encoding='utf-8-sig',newline=''))}
 payload={}
 with gzip.open(a.payload_sequences,'rt',encoding='utf-8') as f:
  for line in f:
   if line.strip():
    r=json.loads(line);payload[r['flow_id']]=r['payload_lengths']
 selected=[]; excluded=[]
 for r in csv.DictReader(a.flow_manifest.open(encoding='utf-8-sig',newline='')):
  if r['endpoint_class']!='target_outer' or not r['condition'].startswith(('pure_','top_')):continue
  ar=alignment.get(r['flow_id'],{})
  if ar.get('status')!='exact' or r['flow_id'] not in payload:
   excluded.append({'flow_id':r['flow_id'],'reason':ar.get('status','missing_payload')});continue
  c='pure' if r['condition'].startswith('pure_') else 'top'
  pair_id=f"rq1|{r['wrapper']}|{r['domain']}|{r['index']}"
  selected.append({**r,'condition':c,'pair_id':pair_id,'pair_key_status':'pending','flow_label_status':'valid_flow','label_source':'task_manifest+route_config','label_scope':'controlled_recapture_task_route','flow_role_source':'allowed_endpoint','condition_label_source':'task_manifest+route_config','connection_mapping_source':'flow_key+allowed_endpoint','mapping_confidence':'endpoint+task_route','session_id':r['flow_id'],'task_id':r['task_id'],'capture_block_id':r['condition'],'server_id':r['node'],'client_id':'','capture_point':'client_outer_egress','config_profile':r['condition'],'config_sha256':node_hash.get(r['node'],''),'split_group':pair_id,'capture_quality_status':'validator_valid','connection_multiplexed':'false','dataset_id':'Paper3-Dataset-v1'})
 keys=defaultdict(list)
 for r in selected:keys[r['pair_id']].append(r)
 for r in selected:r['pair_key_status']='matched_both_sides' if len({x['condition'] for x in keys[r['pair_id']]})==2 else 'single_side'
 fields=['candidate_id','pcap_id','flow_id','capture_id','task_id','pair_id','pair_key_status','session_id','split_group','condition','wrapper','transport','server_id','client_id','capture_point','site','domain','config_profile','config_sha256','flow_label_status','label_source','label_scope','flow_role_source','condition_label_source','connection_mapping_source','mapping_confidence','capture_quality_status','connection_multiplexed','dataset_id','node','file_role','flow_index','flow_key','src_ip','src_port','dst_ip','dst_port','ip_protocol','first_timestamp','flow_duration_usec','last_timestamp','packet_count','up_packet_count','down_packet_count','frame_bytes','up_frame_bytes','down_frame_bytes','fin_seen','rst_seen','syn_seen','endpoint_class','endpoint_allowed','remote_endpoint_set','order_mode','flow_source']
 manifest=a.out_dir/'rq1_target_outer_manifest.csv'
 with manifest.open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
  for r in selected:
   out={k:r.get(k,'') for k in fields};out['candidate_id']=r['flow_id'];out['pcap_id']=r['capture_id'];out['site']=r['domain'];w.writerow(out)
 # Pair audit/support matrix
 pair_counts=Counter(r['pair_key_status'] for r in selected);pair_side=Counter((r['wrapper'],r['condition']) for r in selected)
 support={}
 wrappers=sorted({r['wrapper'] for r in selected}); transports={w:sorted({r['transport'] for r in selected if r['wrapper']==w}) for w in wrappers}
 for w in wrappers:
  ts=transports[w][0] if transports[w] else ''
  others_same=[x for x in wrappers if x!=w and ts in transports[x]]
  others_cross=[x for x in wrappers if x!=w and any(t!=ts for t in transports[x])]
  support[w]={'target_transport':ts,'same_transport_training_wrappers':others_same,'same_transport_supported':bool(others_same),'cross_transport_training_wrappers':others_cross,'cross_transport_supported':bool(others_cross),'counts':{f'{k[0]}|{k[1]}':v for k,v in Counter((r['condition'],r['transport']) for r in selected if r['wrapper']==w).items()}}
 pair_coverage=Counter('|'.join(sorted(set(x['condition'] for x in v))) for v in keys.values())
 pair_side_json={f'{k[0]}|{k[1]}':v for k,v in pair_side.items()}
 (a.out_dir/'rq1_pair_audit.json').write_text(json.dumps({'flow_count':len(selected),'excluded_count':len(excluded),'excluded':excluded,'pair_count':len(keys),'pair_status_counts':dict(pair_counts),'pair_condition_coverage':dict(pair_coverage),'condition_wrapper_counts':pair_side_json},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 (a.out_dir/'rq1_support_matrix.json').write_text(json.dumps(support,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 # Exact-payload target events
 target={r['flow_id'] for r in selected};pair_status_by_flow={r['flow_id']:r['pair_key_status'] for r in selected};flow_event_counts=Counter();shard_idx=0;shard_events=0;event_count=0;shards=[];fh=None
 def open_shard():
  nonlocal fh,shard_idx,shard_events
  if fh:fh.close()
  p=event_out/f'events_{shard_idx:03d}.jsonl.gz';fh=gzip.open(p,'wt',encoding='utf-8');shards.append(str(p));shard_idx+=1;shard_events=0
 open_shard()
 for p in sorted(a.events_dir.glob('events_*.jsonl.gz')):
  with gzip.open(p,'rt',encoding='utf-8') as f:
   for line in f:
    if not line.strip():continue
    e=json.loads(line);fid=e.get('candidate_id','')
    if fid not in target:continue
    idx=int(e.get('event_index',0));seq=payload[fid]
    if idx>=len(seq):continue
    e['payload_length']=seq[idx];e['payload_length_status']='pcap_exact';e['flow_label_status']='valid_flow';e['pair_key_status']=pair_status_by_flow.get(fid,'')
    if shard_events>=1_000_000:open_shard()
    fh.write(json.dumps(e,ensure_ascii=False,separators=(',',':'))+'\n');shard_events+=1;event_count+=1;flow_event_counts[fid]+=1
 if fh:fh.close()
 summary={'manifest':str(manifest),'flow_count':len(selected),'excluded_flow_count':len(excluded),'pair_count':len(keys),'pair_status_counts':dict(pair_counts),'event_count':event_count,'event_flow_count':len(flow_event_counts),'event_shards':shards,'support_matrix':str(a.out_dir/'rq1_support_matrix.json'),'payload_status':'pcap_exact','result_status':'formal_rq1_baseline'}
 (a.out_dir/'rq1_input_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
