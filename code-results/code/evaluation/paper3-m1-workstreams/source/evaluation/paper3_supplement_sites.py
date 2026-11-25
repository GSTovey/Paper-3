#!/usr/bin/env python3
"""Freeze dated Tranco candidates before any new-site capture or scoring."""
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import random
import zipfile
import requests

ROOT = Path('/mnt/data/zcx/Tor_crawl')
REGISTRY = ROOT/'data/recapture-v3/registry'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def registered_domain(domain, rules, exceptions):
    labels = domain.rstrip('.').lower().encode('idna').decode().split('.')
    suffix_size = 1
    for offset in range(len(labels)):
        suffix = '.'.join(labels[offset:])
        if suffix in exceptions:
            suffix_size = len(labels)-offset-1
            break
        if suffix in rules:
            suffix_size = max(suffix_size, len(labels)-offset)
        if offset and '*.'+suffix in rules:
            suffix_size = max(suffix_size, len(labels)-offset+1)
    if len(labels)<=suffix_size:
        return None
    return '.'.join(labels[-suffix_size-1:])


def main():
    destination = REGISTRY/'site_partition_v3.json'
    if destination.exists():
        print(json.dumps({'status': 'already_frozen', 'sha256': digest(destination.read_bytes())}))
        return
    sources = REGISTRY/'site_sources'
    sources.mkdir(exist_ok=True)
    session = requests.Session()
    session.trust_env = False
    response = session.get('https://tranco-list.eu/api/lists/date/2026-11-05', timeout=30)
    response.raise_for_status()
    info = response.json()
    if not info.get('available'):
        raise RuntimeError('dated Tranco list unavailable')
    archive = session.get(info['download'], timeout=90)
    archive.raise_for_status()
    psl = session.get('https://publicsuffix.org/list/public_suffix_list.dat', timeout=30)
    psl.raise_for_status()
    for filename, content in [('tranco_metadata.json', response.content),
                              ('tranco_'+info['list_id']+'.zip', archive.content),
                              ('public_suffix_list.dat', psl.content)]:
        path = sources/filename
        if path.exists():
            if path.read_bytes()!=content:
                raise RuntimeError('site source content changed')
        else:
            with path.open('xb') as handle:
                handle.write(content)
    lines = [s.strip() for s in psl.text.splitlines() if s.strip() and not s.startswith('//')]
    rules = {s for s in lines if not s.startswith('!')}
    exceptions = {s[1:] for s in lines if s.startswith('!')}
    old = set()
    # Exclude the actual original 200 entries even if registered domains repeat.
    original_entries = [line.split(',',1)[-1].strip() for line in (ROOT/'code/Tor-Crawl/docker/configs/top1000.txt').read_text().splitlines() if line.strip()][:200]
    old.update(registered_domain(s, rules, exceptions) for s in original_entries)
    candidates = []
    seen = set()
    if zipfile.is_zipfile(io.BytesIO(archive.content)):
        with zipfile.ZipFile(io.BytesIO(archive.content)) as zipped:
            names = [name for name in zipped.namelist() if name.endswith('.csv')]
            if len(names)!=1:
                raise RuntimeError('unexpected Tranco archive members')
            data = zipped.read(names[0]).decode('utf-8')
    else:
        data = archive.content.decode('utf-8')
    for rank, domain in csv.reader(io.StringIO(data)):
        canonical = registered_domain(domain, rules, exceptions)
        if not canonical or canonical in seen or canonical in old:
            continue
        seen.add(canonical)
        candidates.append({'rank': int(rank), 'domain': domain, 'registered_domain': canonical})
        if len(candidates)==2000:
            break
    if len(candidates)!=2000:
        raise RuntimeError('insufficient distinct candidate domains')
    indices = list(range(len(candidates)))
    random.Random(42).shuffle(indices)
    dev = set(indices[:1400])
    for index, row in enumerate(candidates):
        row['partition'] = 'dev_v3' if index in dev else 'confirm_S1'
    output = {'seed': 42, 'tranco_list_id': info['list_id'], 'requested_date': '2026-11-05',
              'tranco_metadata': info, 'tranco_archive_sha256': digest(archive.content),
              'public_suffix_list_sha256': digest(psl.content), 'canonicalization': 'PSL exact, wildcard and exception rules, registered-domain deduplication',
              'candidate_count': 2000, 'partition_counts': dict(Counter(x['partition'] for x in candidates)),
              'prescreen': 'pending; use identical Shadowsocks Pure/ToP requests, no model scores',
              'confirmation_policy': 'S0/S1 model analysis sealed until method freeze', 'sites': candidates}
    with destination.open('x') as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2)
    print(json.dumps({'status': 'frozen', 'list_id': info['list_id'], 'counts': output['partition_counts'], 'sha256': digest(destination.read_bytes())}))


if __name__=='__main__':
    main()
