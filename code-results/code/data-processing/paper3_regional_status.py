#!/usr/bin/env python3
"""Count unique retained PCAPs and keep operational pilots separate from data."""
import argparse
from collections import Counter
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import subprocess

from paper3_regional_plan import V3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify-files',action='store_true')
    args = parser.parse_args()
    roles = json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes']
    groups = []
    all_paths = set()
    failed_paths = set()
    for region in roles:
        directory = V3/'regions'/region
        for history in sorted(directory.glob('*/metadata/attempts.jsonl')):
            job = history.parents[1].name
            rows = []
            for line in history.read_text().splitlines():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
            if job=='c2-new-site-prescreen':
                groups.append({'region':region,'job':job,'attempts':len(rows),'retained_valid_pcap_files':0,'scope':'availability metadata only'})
                continue
            successful = {row['task_id']:row for row in rows if row.get('eligible')}
            paths = []
            missing = []
            for row in successful.values():
                files = list(Path(row['raw_directory']).glob('*.pcap'))
                if len(files)!=4:
                    missing.append(row['task_id'])
                paths.extend(str(path.resolve()) for path in files)
            for row in rows:
                if not row.get('eligible'):
                    failed_paths.update(str(path) for path in Path(row['raw_directory']).glob('*.pcap'))
            all_paths.update(paths)
            operational = job in ['connectivity','workload-pilot','workload-transport-validation','paced-streaming-validation','steady-pilot','anchor-before','anchor-after']
            state = history.parent/'status.json'
            state = json.loads(state.read_text()) if state.exists() else {}
            groups.append({'region':region,'job':job,'state':state.get('state'),
                           'attempts':len(rows),'successful_tasks':len(successful),
                           'retained_valid_pcap_files':len(set(paths)),
                           'kind':'pilot_or_anchor' if operational else 'supplementary_data',
                           'missing_successful_tasks':missing,'statuses':dict(Counter(row.get('status') for row in rows))})
    result = {'checked_at':datetime.now(timezone(timedelta(hours=8))).isoformat(),
              'service':subprocess.run(['systemctl','show','paper3-v3-regional-collection','-p','ActiveState','-p','MainPID','-p','NRestarts'],capture_output=True,text=True).stdout.strip(),
              'retained_unique_valid_pcap_files':len(all_paths),'completed_failed_pcap_files_remaining':len(failed_paths),
              'pilot_and_anchor_pcap_files':sum(row.get('retained_valid_pcap_files',0) for row in groups if row.get('kind')=='pilot_or_anchor'),
              'supplementary_data_pcap_files':sum(row.get('retained_valid_pcap_files',0) for row in groups if row.get('kind')=='supplementary_data'),
              'groups':groups}
    if args.verify_files:
        result['unique_retained_bytes'] = sum(Path(path).stat().st_size for path in all_paths)
        result['all_successes_have_four_pcaps'] = not any(row.get('missing_successful_tasks') for row in groups)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
