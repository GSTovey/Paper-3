"""Map CPU diagnostics and formal opening outputs to their local project homes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess


def digest(handle):
    h=hashlib.sha256()
    for block in iter(lambda:handle.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',required=True,type=Path)
    parser.add_argument('--run-id',default='paper3-g2-a4-20261124T083506Z')
    parser.add_argument('--host',default='192.168.34.15_das')
    parser.add_argument('--control-path',default='/tmp/paper3-g2-a4-20261125.sock')
    args=parser.parse_args();assert re.fullmatch(r'[A-Za-z0-9_-]+',args.run_id)
    root=args.project.resolve();diagnostics=root/'code-results/results/diagnostics'/args.run_id
    formal=root/'code-results/results/main-experiments'/args.run_id
    source=root/'code-results/code/evaluation'/args.run_id
    diagnostics.mkdir(parents=True,exist_ok=True)
    remote=f'{args.host}:/mnt/data/zcx/paper3/data/results/diagnostics/{args.run_id}/result-mapping/'
    options=['scp','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','ControlPath='+args.control_path]
    for name in ['mapping_manifest.json','remote_status.json']:
        subprocess.run(options+[remote+name,str(diagnostics/name)],check=True)
    manifest=json.loads((diagnostics/'mapping_manifest.json').read_text(encoding='utf-8'))
    routes={key:diagnostics/key for key in ['development','metadata','rehearsal']}
    routes.update(source=source,sealed=formal,freeze=formal/'freeze')
    def fetch(record):
        parts=Path(record['relative']).parts
        assert parts and parts[0] in routes and '..' not in parts
        path=routes[parts[0]].joinpath(*parts[1:]);path.parent.mkdir(parents=True,exist_ok=True)
        same=False
        if path.is_file():
            with path.open('rb') as handle:same=digest(handle)==record['mapped_sha256']
        if not same:
            subprocess.run(options+[remote+record['relative'],str(path)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        with path.open('rb') as handle:assert digest(handle)==record['mapped_sha256'],str(path)
        assert path.stat().st_size==record['mapped_bytes']
        if record['encoding']=='gzip':
            with gzip.open(path,'rb') as handle:assert digest(handle)==record['remote_sha256'],str(path)
        else:assert record['mapped_sha256']==record['remote_sha256']
        return dict(local_path=str(path),**record),int(not same)
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fetch,manifest['files']))
    status=json.loads((diagnostics/'remote_status.json').read_text(encoding='utf-8'))
    record=dict(verified_at=datetime.now(timezone.utc).isoformat(),remote_snapshot_at=manifest['captured_at'],
        run_id=args.run_id,all_complete=status['all_complete'],files=len(results),
        reporting_complete=status.get('reporting_complete',False),
        bytes=sum(r['mapped_bytes'] for r,_ in results),all_mapped_hashes_match=True,
        compressed_source_hashes_match=True,files_mapping=[r for r,_ in results])
    (diagnostics/'local_mapping.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({**{k:record[k] for k in ['files','bytes','all_complete','all_mapped_hashes_match']},
                       'downloaded':sum(n for _,n in results)},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
