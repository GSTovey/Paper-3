"""Audit the finalized W2/W4 additions before building the M0′ snapshot."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


SOURCES = {
    "c2_w2": "c2-w2-site-coverage/metadata/accepted_w2_cohort.json",
    "c5": "c5-workload-train/metadata/accepted_capture_manifest.json",
}
COHORTS = {
    ("c2_w2", "W2"): (710, 355, 96),
    ("c5", "W2"): (480, 240, 0),
    ("c5", "W4"): (1993, 994, 0),
}
CAMPAIGNS = {"c2_w2": "c2-w2-site-coverage", "c5": "c5-workload-train"}
DEVELOPMENT_PARTITIONS = {"train", "cal", "calibration", "dev_v3"}
LABELS = {"pure", "top"}


def audit_rows(manifests, root, expected=COHORTS):
    visits, reused = Counter(), Counter()
    groups, folds = defaultdict(Counter), {}
    attempts, physical = set(), set()
    for source, rows in manifests.items():
        for row in rows:
            cohort = source, row["workload_type"]
            attempt, label = row["attempt_id"], row["condition"]
            if (cohort not in expected or row["campaign_id"] != CAMPAIGNS[source]
                    or row["permitted_use"] != "dev_train" or row.get("sealed")
                    or row["site_partition"] not in DEVELOPMENT_PARTITIONS
                    or label not in LABELS or row["eligible"] is not True
                    or row["pcap_retained"] is not True):
                raise ValueError(f"Disallowed or ineligible source row: {source}/{attempt}")
            if cohort[1] == "W4" and row.get("workload_variant") != "multi_site":
                raise ValueError(f"C5 W4 missing multi_site flag: {attempt}")
            site, fold = row["registered_domain"].lower().rstrip("."), row["site_fold"]
            if not site or type(fold) is not int or fold not in range(5) or folds.setdefault(site, fold) != fold:
                raise ValueError(f"Invalid or conflicting site fold: {source}/{attempt}")
            folder = Path(row["raw_directory"])
            try:
                relative = folder.relative_to(root / "regions")
            except ValueError as error:
                raise ValueError(f"Raw directory outside regional data: {source}/{attempt}") from error
            if (len(relative.parts) != 4 or relative.parts[0] != row["region"]
                    or relative.parts[1] not in {CAMPAIGNS[source], "c2-workload-stress"}
                    or relative.parts[2:] != ("raw", attempt) or ".." in relative.parts):
                raise ValueError(f"Unexpected raw directory: {source}/{attempt}")
            if not attempt or attempt in attempts or folder in physical:
                raise ValueError(f"Duplicated physical capture reference: {source}/{attempt}")
            attempts.add(attempt)
            physical.add(folder)
            pair, carrier, region = row["pair_id"], row["carrier_id"], row["region"]
            if not pair or not carrier or not region:
                raise ValueError(f"Missing pair identity: {source}/{attempt}")
            group = groups[cohort, pair]
            group[(region, carrier, site, label)] += 1
            visits[cohort] += 1
            reused[cohort] += bool(row.get("reused_capture"))

    complete_pairs = Counter()
    for (cohort, pair), members in groups.items():
        if (len({member[:-1] for member in members}) != 1
                or any(count != 1 for count in members.values())):
            raise ValueError(f"Inconsistent or repeated pair member: {cohort}/{pair}")
        complete_pairs[cohort] += {member[-1] for member in members} == LABELS

    comparison = {}
    for cohort, expected_counts in expected.items():
        observed = visits[cohort], complete_pairs[cohort], reused[cohort]
        if observed != expected_counts:
            raise ValueError(f"Finalization count mismatch for {cohort}: {observed} != {expected_counts}")
        comparison["/".join(cohort)] = dict(zip(("visits", "complete_pairs", "reused"), observed))
    return comparison


def audit_finalization(root):
    root = root.resolve()
    files = {}

    def read(path):
        resolved = path.resolve(strict=True)
        if resolved != path or not resolved.is_relative_to(root):
            raise ValueError(f"Unexpected metadata path: {path}")
        content = path.read_bytes()
        files[str(path)] = hashlib.sha256(content).hexdigest()
        return json.loads(content)

    finalization = read(root / "registry/collection_finalization.json")
    if finalization["state"] != "complete":
        raise ValueError("Collection finalization is not complete")
    manifests = {}
    for source, relative in SOURCES.items():
        path = root / relative
        if Path(finalization["manifests"][source]) != path:
            raise ValueError(f"Unexpected finalized manifest for {source}")
        manifest = read(path)
        if manifest["permitted_use"] != "dev_train":
            raise ValueError(f"Manifest is not marked dev_train: {source}")
        manifests[source] = manifest["tasks"]
    return {
        "status": "accepted_metadata_checked",
        "cohorts": audit_rows(manifests, root),
        "metadata_sha256": files,
        "pcap_read": False,
        "sealed_data_read": False,
        "snapshot_frozen": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v3-root", type=Path, default=Path("/mnt/data/zcx/Tor_crawl/data/recapture-v3"))
    args = parser.parse_args()
    print(json.dumps(audit_finalization(args.v3_root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
