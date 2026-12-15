"""Export only pre-existing NestTor Current training-domain identifiers for offline matching."""
import csv, hashlib, json, sys
from pathlib import Path

base = Path(sys.argv[1])
source = base / "source_capture_inventory.csv"
splits = base / "dataset_inventory.csv"
by_site = {}
with splits.open() as f:
    for row in csv.DictReader(f):
        if row["campaign"] == "current":
            site, role = row["domain_group"], row["release_split"]
            assert by_site.setdefault(site, role) == role
files = []
with source.open() as f:
    for row in csv.DictReader(f):
        if row["campaign"] != "current" or by_site[row["domain_group"]] != "train":
            continue
        key = row["pcap_path"].split("/continual_flowcrawl_dataset-pcaponly/")[1]
        stack, arm, site, stage = key.split("/")
        if stack not in {"ss", "trojan", "vmess"} or (arm=="pcap-clash_only" and stage=="stage1_raw.pcap"):
            continue
        label = {("pcap","stage1_raw.pcap"):"Ordinary",("pcap","stage2_tor.pcap"):"Direct Tor",
                 ("pcap","stage3_clash.pcap"):"ToP",("pcap-clash_only","stage2_clash.pcap"):"Pure Proxy"}[arm,stage]
        assert label==row['semantic_class'] and site==row["domain_group"] and '..' not in key.split('/')
        files.append(dict(key=key,site=site,stack=stack,label=label,digest=row['pcap_sha256']))
assert len({x['key'] for x in files})==len(files)
print(json.dumps(dict(sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,splits)},files=files)))
