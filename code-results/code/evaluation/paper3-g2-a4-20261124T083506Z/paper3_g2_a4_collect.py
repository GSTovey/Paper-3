"""Export small G2-A4 results with remote-to-local hash identities."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def collect(run):
    output=run/'result-mapping';output.mkdir(exist_ok=True)
    mapped=[]
    def add(path,name):
        if not path.is_file():return
        target=output/name;target.parent.mkdir(parents=True,exist_ok=True)
        compressed=path.stat().st_size>2*1024*1024 and path.suffix in {'.csv','.json','.jsonl'}
        if compressed:target=target.with_name(target.name+'.gz')
        if compressed:
            with path.open('rb') as source,target.open('wb') as destination,gzip.GzipFile(filename='',fileobj=destination,mode='wb',mtime=0) as zipped:
                shutil.copyfileobj(source,zipped)
        elif not target.exists() or digest(target)!=digest(path):shutil.copyfile(path,target)
        mapped.append(dict(remote_source=str(path),remote_sha256=digest(path),remote_bytes=path.stat().st_size,
                           relative=str(target.relative_to(output)),mapped_sha256=digest(target),mapped_bytes=target.stat().st_size,
                           encoding='gzip' if compressed else 'identity'))
    for name in ['protocol.json','complete.json','summary.json','old_grouping_audit.json','unit-tests.log',
                 'failure_decomposition.csv','failure_decomposition_audited.csv','failure_decomposition_summary.csv',
                 'failure_decomposition_table.csv','failure_decomposition_table.md','failure_decomposition_anytls.csv',
                 'decomposition_audit_complete.json','recalibration_metrics.csv','group_support.csv',
                 'execution_audit.json','all_complete.json','sealed-interface-tests.log']:
        add(run/name,Path('development')/name)
    for root,prefix,names in [
        (run/'metadata/sealed','metadata',['complete.json','reference_quantity.csv','domain_folds.json']),
        (run/'rehearsal/pipeline','rehearsal',['method_freeze.json','validation.json','complete.json']),
        (run/'rehearsal/pipeline/output','rehearsal/output',['opening_receipt.json','opening_metrics.csv','opening_group_support.csv','opening_summary.json']),
        (run/'frozen-opening','freeze',['method_freeze.json','freeze_receipt.json','reference_precheck.csv','partition_normalization.jsonl']),
        (run/'sealed-opening','sealed',['opening_receipt.json','opening_metrics.csv','opening_group_support.csv','opening_summary.json'])]:
        for name in names:add(root/name,Path(prefix)/name)
    for path in sorted((run/'reporting').glob('*')):
        if path.is_file():add(path,Path('sealed/reporting')/path.name)
    for path in sorted(Path(__file__).parent.glob('*.py')):add(path,Path('source')/path.name)
    for path in sorted(run.glob('*.sh')):add(path,Path('source/launchers')/path.name)
    status=dict(captured_at=datetime.now(timezone.utc).isoformat(),run_id=run.name,remote_root=str(run),
                development_complete=(run/'complete.json').exists(),
                rehearsal_validated=(run/'rehearsal/pipeline/validation.json').exists(),
                method_frozen=(run/'frozen-opening/freeze_receipt.json').exists(),
                sealed_opening_complete=(run/'sealed-opening/opening_receipt.json').exists(),
                all_complete=(run/'all_complete.json').exists(),
                reporting_complete=(run/'reporting/reporting_receipt.json').exists(),
                large_remote_only='PCAPs, checkpoint weights, extracted tensors, score arrays, full per-repetition traces and logs')
    (output/'remote_status.json').write_text(json.dumps(status,indent=2)+'\n')
    (output/'mapping_manifest.json').write_text(json.dumps(dict(captured_at=status['captured_at'],run_id=run.name,
        remote_root=str(run),files=mapped),indent=2)+'\n')
    print(json.dumps(dict(status='mapped',files=len(mapped),bytes=sum(r['mapped_bytes'] for r in mapped),all_complete=status['all_complete'])),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True,type=Path);collect(p.parse_args().run)
