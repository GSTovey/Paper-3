#!/usr/bin/env python3
"""Check truncated copies against successful TCP and UDP capture evidence."""
import json
from pathlib import Path
import subprocess
import time

import paper3_regional_capture as capture

ROOT=capture.ROOT
V3=ROOT/'data/recapture-v3'


def main():
    directory=V3/'reports/storage-snaplen-validation'
    directory.mkdir(parents=True,exist_ok=False)
    trials=[]
    for job,protocol,workload in [('workload-transport-validation','ss','W3'),('c2-pure-w1','hysteria2','W1')]:
        history=V3/'regions/chicago'/job/'metadata/attempts.jsonl'
        rows=[json.loads(line) for line in history.read_text().splitlines()]
        source=next(row for row in rows if row.get('eligible') and row['wrapper']==protocol and row['workload_type']==workload)
        signatures={}
        view_evidence={}
        for view in ['client_outer','vps_ingress','vps_egress']:
            original=Path(source['raw_directory'])/(view+'.pcap')
            truncated=directory/(protocol+'-'+view+'-snap256.pcap')
            subprocess.run(['editcap','-F','pcap','-s','256',str(original),str(truncated)],check=True,capture_output=True)
            full,full_signatures=capture.analyze_pcap(original)
            short,short_signatures=capture.analyze_pcap(truncated)
            if not short['parse_ok'] or not any(flow['transport_observed'] for flow in short['flows']):
                raise RuntimeError('truncated capture lost parse/transport evidence')
            if short['packets']!=full['packets'] or short['max_frame_length']!=full['max_frame_length']:
                raise RuntimeError('packet count/original frame length changed')
            if not full_signatures.intersection(short_signatures):
                raise RuntimeError('no packet signature overlap after truncation')
            signatures[view]=short_signatures
            view_evidence[view]={'original_bytes':full['bytes'],'truncated_bytes':short['bytes'],
                                 'packets':short['packets'],'original_max_frame_length':short['max_frame_length'],
                                 'parse_ok':short['parse_ok'],'transport_evidence_retained':True}
        overlap=len(signatures['client_outer'] & signatures['vps_ingress'])
        if overlap<3:
            raise RuntimeError('truncated cross-view matching failed')
        trials.append({'source_attempt_id':source['attempt_id'],'protocol':protocol,
                       'cross_view_signature_overlap':overlap,'views':view_evidence})
    report={'created_epoch':time.time(),'passed':True,'snaplen_bytes':256,
            'scope':'post-capture truncation regression on actual successful TCP and UDP multi-view PCAPs',
            'pre_view':'original full pre captures remain referenced, no truncation',
            'udp_signature':'original UDP length and first 32 captured payload bytes','trials':trials}
    capture.write_new(directory/'verification.json',report)
    print(json.dumps(report))


if __name__=='__main__':
    main()
