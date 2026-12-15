"""Read-only archive and Git inclusion audit. Run from any directory."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
from collections import Counter

ROOT = Path(__file__).resolve().parents[3]
HISTORY = ROOT / "history"
ARCHIVE = HISTORY / "2026-12-15-torclue-early-identification"
LEDGER = HISTORY / "2026-12-15-operations.jsonl"
REGISTRY = ROOT / "docs/ideas/torclue-method-registry.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def content(p):
    return os.fsencode(os.readlink(p)) if p.is_symlink() else p.read_bytes()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git-ref", help="also verify commit contents, e.g. HEAD or origin/main")
    opts = parser.parse_args()
    snap = json.loads((ARCHIVE / "snapshot.json").read_text())
    inventory = ARCHIVE / "inventory.csv"
    check(sha(inventory.read_bytes()) == snap["inventory_sha256"], "Unexpected inventory digest")
    rows = list(csv.DictReader(inventory.open(encoding="utf-8")))
    expected = {r["path"]: r for r in rows if r["kind"] != "directory"}
    check(len(expected) == snap["files"] + snap["links"], "Inventory count mismatch")
    records = [json.loads(s) for s in LEDGER.read_text().splitlines() if s.strip()]
    removed = set()
    for rec in records:
        if rec["action"] == "prune" and rec["status"] == "completed":
            manifest = ROOT / rec["manifest"]
            check(sha(manifest.read_bytes()) == rec["manifest_sha256"], "Deletion manifest changed")
            for row in csv.DictReader(manifest.open(encoding="utf-8")):
                check(expected[row["path"]]["sha256"] == row["sha256"], row["path"])
                removed.add(row["path"])
    audit = Counter()
    wanted = set()
    for name, row in expected.items():
        p = ARCHIVE / name
        if name in removed:
            check(not os.path.lexists(p), f"Archived copy reappeared: {name}")
            audit["pruned"] += 1
            continue
        if p.name == ".DS_Store":
            audit["local_metadata"] += 1
            continue
        check(p.exists() and sha(content(p)) == row["sha256"], f"Missing or altered: {name}")
        check(p.is_symlink() == (row["kind"] == "symlink"), name)
        if p.is_symlink():
            check(p.resolve().is_relative_to(ARCHIVE), f"External link: {name}")
        audit[row["kind"]] += 1
        wanted.add(p)
    reg = json.loads(REGISTRY.read_text())
    for file in [ROOT / "README.md", REGISTRY, ROOT / reg["active_design"]["spec"],
                 ROOT / reg["operation_log"], Path(__file__).resolve(),
                 *HISTORY.glob("*.md"), *HISTORY.glob("*.csv"), *HISTORY.glob("*.jsonl"),
                 *ARCHIVE.glob("*.json"), *ARCHIVE.glob("*.csv"), *ARCHIVE.glob("*.md")]:
        check(file.is_file(), str(file))
        wanted.add(file)
    for rec in records:
        for name, digest in rec.get("files_sha256", {}).items():
            p = ROOT / name
            check(sha(content(p)) == digest, f"Logged file changed: {name}")
            wanted.add(p)
    print(dict(audit), "required Git paths", len(wanted))
    if opts.git_ref:
        rev = git("rev-parse", "--verify", "--end-of-options", opts.git_ref+"^{commit}").decode().strip()
        tree = {}
        for raw in git("ls-tree", "-rz", rev).split(b"\0"):
            if raw:
                hdr, key = raw.split(b"\t", 1)
                mode, _, blob = hdr.decode().split()
                tree[os.fsdecode(key)] = (mode, blob)
        bad = []
        for p in sorted(wanted):
            name = str(p.relative_to(ROOT))
            data = content(p)
            key = hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
            mode = "120000" if p.is_symlink() else ("100755" if p.stat().st_mode & 0o111 else "100644")
            if tree.get(name) != (mode, key):
                bad.append(name)
        stale = [k for k in expected if k not in ("README.md",reg["active_design"]["spec"],
                 "docs/ideas/torclue-method-registry.json") and k in tree and not (ROOT/k).exists()]
        stale += [str((ARCHIVE/k).relative_to(ROOT)) for k in removed if str((ARCHIVE/k).relative_to(ROOT)) in tree]
        check(not bad and not stale, f"{rev}: {len(bad)} missing/changed, {len(stale)} stale. Examples: {(bad+stale)[:4]}")
        print("Verified commit", rev, "excluding local credentials and system metadata.")


if __name__ == "__main__":
    main()
