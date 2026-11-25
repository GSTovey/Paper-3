#!/usr/bin/env python3
"""Validate actual C1 interventions using the five retained pilots per arm."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
import subprocess
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl/data/recapture-v3')


def record_prefixes(path, port, after):
    fields = ['frame.time_epoch', 'tcp.stream', 'ip.src', 'tcp.flags.syn',
              'tcp.flags.ack', 'tls.record.content_type', 'tls.record.opaque_type', 'tls.record.length']
    command = ['tshark', '-n', '-r', str(path), '-d', f'tcp.port=={port},tls', '-T', 'fields']
    for field in fields:
        command += ['-e', field]
    output = subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL)
    starts = {}
    values = defaultdict(list)
    for line in output.splitlines():
        cells = line.split('\t')
        cells += ['']*(len(fields)-len(cells))
        epoch, stream, source, syn, ack, content, opaque, lengths = cells
        if not epoch or not stream:
            continue
        if syn == '1' and ack != '1':
            starts[stream] = float(epoch)
        if source != '192.168.34.15' or starts.get(stream, 0) < after:
            continue
        if '23' in content.split(',')+opaque.split(','):
            # TLS 1.3 uses opaque_type even when no traffic keys are available.
            values[stream].extend(int(x) for x in lengths.split(',') if x.isdigit() and int(x)>5)
    return [value[:8] for value in values.values()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--shift-directory')
    parser.add_argument('--output', default='c1_pilot_validation.json')
    args = parser.parse_args()
    directory = ROOT/'c1-intervention/pilot-session-expiry'
    rows = [json.loads(line) for line in (directory/'metadata/attempts.jsonl').read_text().splitlines()]
    if args.shift_directory:
        rows = [row for row in rows if row.get('carrier_id', row['wrapper']) != 'anytls-pad-shift']
        shift = ROOT/'c1-intervention'/args.shift_directory/'metadata/attempts.jsonl'
        rows.extend(json.loads(line) for line in shift.read_text().splitlines())
    arms = json.loads((ROOT/'registry/arm_registry_v3.json').read_text())
    report = {'created_epoch': time.time(), 'pilot_directory': str(directory),
              'scope': 'transport and intervention validation; no model scores; train sites only',
              'tls_record_interpretation': 'configured padding lengths are plaintext TLS writes; ciphertext record length includes AEAD and inner content-type overhead', 'arms': {}}
    for arm, config in arms.items():
        selected = [row for row in rows if row.get('carrier_id',row['wrapper'])==arm and row.get('eligible')]
        details = []
        for row in selected:
            evidence = row['outer_evidence']
            detail = {'attempt_id': row['attempt_id'], 'direction_passed': row['quality_checks'].get('direction'),
                      'quic_long_headers': evidence['quic_long_headers']}
            if config['wrapper']=='anytls':
                prefixes = record_prefixes(Path(row['raw_directory'])/'client_outer.pcap', config['port'], row['phases']['warmup_closed'])
                detail['target_up_ciphertext_record_prefixes'] = prefixes
                reuse = row.get('anytls_session_reuse')
                warmup_reused = reuse.get('warmup_to_target') if isinstance(reuse,dict) else reuse
                detail['fresh_after_warmup'] = bool(prefixes) and not warmup_reused
                log = (Path(row['raw_directory'])/'client.log').read_text()
                detail['padding_update_logged'] = 'Update padding succeed' in log
                if arm=='anytls-pad-off':
                    detail['intervention_passed'] = bool(prefixes) and all(len(p)>1 and p[1]==51 for p in prefixes) and detail['padding_update_logged']
                elif arm=='anytls-pad-shift':
                    detail['intervention_passed'] = bool(prefixes) and all(any(1117<=n<=1417 for n in p[2:]) for p in prefixes) and detail['padding_update_logged']
                else:
                    detail['intervention_passed'] = bool(prefixes) and all(any(417<=n<=1017 for n in p[2:]) for p in prefixes)
            elif arm=='hy2-salamander':
                detail['intervention_passed'] = evidence['quic_long_headers']==0
            else:
                detail['intervention_passed'] = evidence['quic_long_headers']>0
                detail['hy2_cc_configured'] = config['hy2_cc']
                detail['bandwidth_mbps'] = config.get('bandwidth_mbps')
                if arm=='hy2-cc-alt':
                    client_log = (Path(row['raw_directory'])/'client.log').read_text()
                    detail['brutal_runtime_log_present'] = '[brutal]' in client_log
                    detail['intervention_passed'] &= detail['brutal_runtime_log_present']
            details.append(detail)
        passed = len(details)>=5 and all(x['direction_passed'] and x['intervention_passed'] for x in details)
        report['arms'][arm] = {'successful_pilots': len(details), 'passed': passed, 'details': details}
    report['all_arms_passed'] = all(arm['passed'] for arm in report['arms'].values())
    import paper3_supplement_capture as capture
    report['vps_config_sha256'] = capture.server_state()['config_sha256']
    report['arm_registry_sha256'] = capture.digest(ROOT/'registry/arm_registry_v3.json')
    path = ROOT/'reports'/args.output
    with path.open('x') as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps({'all_arms_passed': report['all_arms_passed'], 'arms': {k:{'passed':v['passed'],'successful_pilots':v['successful_pilots']} for k,v in report['arms'].items()}}))


if __name__=='__main__':
    main()
