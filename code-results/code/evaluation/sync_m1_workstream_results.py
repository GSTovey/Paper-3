"""Download the remote result map and verify every mapped source identity."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess


def digest(handle):
    checksum = hashlib.sha256()
    for block in iter(lambda: handle.read(1024 * 1024), b""):
        checksum.update(block)
    return checksum.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--run-id", default="paper3-m1-20261123T090709Z")
    parser.add_argument("--host", default="192.168.34.15_das")
    parser.add_argument("--control-path", default="/tmp/paper3-20261124-ssh.sock")
    args = parser.parse_args()
    assert re.fullmatch(r"[a-zA-Z0-9_-]+", args.run_id)
    root = args.project.resolve()
    main_directory = root / "code-results/results/main-experiments" / args.run_id
    main_directory.mkdir(parents=True, exist_ok=True)
    remote = f"{args.host}:/mnt/data/zcx/paper3/data/results/main-experiments/{args.run_id}/result-mapping/"
    options = ["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ControlPath=" + args.control_path]
    for name in ("mapping_manifest.json", "remote_status.json"):
        subprocess.run([*options, remote + name, str(main_directory / name)], check=True)
    manifest = json.loads((main_directory / "mapping_manifest.json").read_text(encoding="utf-8"))
    routes = {"G1": main_directory, "source": root / "code-results/code/evaluation/paper3-m1-workstreams"}
    for label, suffix in (("G2_M0", "g2-m0-prime"), ("G2_M1", "g2-m1"),
                           ("G3_M0", "g3-r1-m0-prime"), ("G3_M1", "g3-m1"), ("G4", "g4-rehearsal")):
        routes[label] = root / "code-results/results/diagnostics" / (args.run_id + "-" + suffix)

    def fetch(record):
        relative = Path(record["local_relative"])
        if relative.is_absolute() or ".." in relative.parts or relative.parts[0] not in routes:
            raise ValueError("Unsafe mapping path")
        path = routes[relative.parts[0]].joinpath(*relative.parts[1:])
        path.parent.mkdir(parents=True, exist_ok=True)
        same = False
        if path.is_file():
            with path.open("rb") as handle:
                same = digest(handle) == record["mapped_sha256"]
        if not same:
            subprocess.run([*options, remote + str(relative), str(path)], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with path.open("rb") as handle:
            assert digest(handle) == record["mapped_sha256"], str(path)
        assert path.stat().st_size == record["mapped_bytes"], str(path)
        if record["encoding"] == "gzip":
            with gzip.open(path, "rb") as handle:
                assert digest(handle) == record["remote_sha256"], str(path)
        elif record["encoding"] == "identity":
            assert record["mapped_sha256"] == record["remote_sha256"]
        else:
            raise ValueError("Unknown result encoding")
        return dict(local_path=str(path), **record), int(not same)

    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(fetch, manifest["files"]))
    checked = [record for record, _ in records]
    status = json.loads((main_directory / "remote_status.json").read_text(encoding="utf-8"))
    required = ("G2_M0", "G2_M1", "G3_M0", "G3_M1", "G4")
    final = ((main_directory / "complete.json").is_file()
             and all(status["states"][label]["status"] == "complete" for label in required)
             and all(status["states"][label]["exit_code"] == 0 for label in
                     ("final_summary", "G2_M1", "G3_M1", "G4", "G4_output_tables", "G4_crash_recovery")))
    receipt = dict(verified_at=datetime.now(timezone.utc).isoformat(),
                   remote_snapshot_at=manifest["captured_at"], run_id=args.run_id,
                   files=len(checked), mapped_bytes=sum(row["mapped_bytes"] for row in checked),
                   all_file_sha256_match=True, compressed_sources_sha256_match=True,
                   final_results=final, files_mapping=checked)
    (main_directory / "local_mapping.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(files=len(checked), downloaded=sum(count for _, count in records),
                          bytes=receipt["mapped_bytes"], all_sha256_match=True, final_results=final)), flush=True)


if __name__ == "__main__":
    main()
