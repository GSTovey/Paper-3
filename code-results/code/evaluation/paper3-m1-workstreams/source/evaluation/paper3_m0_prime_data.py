"""Freeze the M0-prime development and pressure-evaluation inputs."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
from itertools import chain
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import numpy as np

from paper3_m0_prime_preflight import DEVELOPMENT_PARTITIONS, SOURCES, audit_finalization
from paper3_supplement_sites import registered_domain
from ws0_physical_data import parse_pcap


BASE = Path("/mnt/data/zcx")
CAPTURE = BASE / "Tor_crawl/data"
V3 = CAPTURE / "recapture-v3"
M0 = BASE / "paper3/data/results/main-experiments/paper3-m0-20261112"
CORE = CAPTURE / "recapture-v2/d1-formal-20261104"
REGIONS = ("chicago", "tokyo", "singapore")
FRESH = {"W1", "W2", "W4"}
PRESSURE = {"W3", "W5", "C4"}
PROTECTED = {"confirm_s0", "confirm_s1", "s0", "s1", "confirmation", "sealed_workload"}
VIEWS = ("pre", "client_outer", "vps_ingress", "vps_egress")
OFFSET = 32
BUDGET = 256


def read_json(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8") as handle:
        yield from (json.loads(line) for line in handle if line.strip())


def write_json(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def encoded(row):
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"


def write_rows(path, values):
    with path.open("x", encoding="utf-8") as handle:
        handle.writelines(encoded(row) for row in values)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def register_sites():
    suffix_file = V3 / "registry/site_sources/public_suffix_list.dat"
    rules = {line.strip() for line in suffix_file.read_text().splitlines()
             if line.strip() and not line.startswith("//")}
    exceptions = {line[1:] for line in rules if line.startswith("!")}

    def canonical(host):
        return registered_domain(host or "", rules, exceptions)

    old = V3 / "registry/existing_site_partition.json"
    newer = V3 / "registry/site_partition_v3.json"
    folded = V3 / "c5-workload-train/registry/development_sites.json"
    protected = {canonical(site) for site, part in read_json(old)["sites"].items()
                 if part.lower() in PROTECTED}
    protected.update(row["registered_domain"] for row in read_json(newer)["sites"]
                     if row["partition"].lower() in PROTECTED)
    protected.discard(None)
    folds = {row["registered_domain"]: row["site_fold"] for row in read_json(folded)["sites"]}
    return canonical, protected, folds, (suffix_file, old, newer, folded)


def safe_result(raw, expected_root, attempt, accepted_alias_root=None):
    allowed = {expected_root / attempt}
    if accepted_alias_root is not None:
        allowed.add(accepted_alias_root / attempt)
    resolved = raw.resolve(strict=True)
    if raw != expected_root / attempt or resolved not in allowed:
        raise ValueError(f"Unexpected capture source: {attempt}")
    result = resolved / "result.json"
    if result.is_symlink():
        raise ValueError(f"Unexpected result link: {attempt}")
    metadata = read_json(result)
    if metadata["attempt_id"] != attempt:
        raise ValueError(f"Result identity mismatch: {attempt}")
    return metadata


def pair_key(row):
    if not row.get("pair_id"):
        return None
    return "/".join((row["region"], row["campaign_id"], str(row["pair_id"])))


def w1_metadata(row, canonical, protected):
    attempt = row["attempt_id"]
    job = row["campaign_id"]
    if (row["workload_type"] != "W1" or row.get("sealed")
            or row["site_partition"] not in DEVELOPMENT_PARTITIONS
            or row["permitted_use"] != "development" or row["region"] not in REGIONS):
        raise ValueError(f"Unexpected W1 row: {attempt}")
    if job == "d1-formal-20261104" and row["region"] == "chicago":
        source = CORE
    elif job in {"c1-intervention", "c2-pure-w1", "c3-carrier-family"}:
        source = V3 / "regions" / row["region"] / job
    else:
        raise ValueError(f"Unexpected W1 source: {job}")
    legacy_alias = V3 / "c1-intervention/formal/raw" if job == "c1-intervention" and row["region"] == "chicago" else None
    result = safe_result(Path(row["raw_directory"]), source / "raw", attempt, legacy_alias)
    actual = canonical(urlsplit((result.get("http") or {}).get("url") or "").hostname)
    site = actual or row["registered_domain"]
    output = dict(row, pair_id=result.get("pair_id"), declared_domain=row["registered_domain"],
                  registered_domain=site, workload_variant="default", target_stratum="public",
                  endpoint_configuration={
                      "proxy_ip": result.get("proxy_ip"),
                      "outer_filter": (result.get("capture_filters") or {}).get("client_outer"),
                      "carrier_config_sha256": result.get("carrier_config_sha256"),
                      "server_config_sha256": (result.get("server_start_state") or {}).get("config_sha256"),
                  })
    if site in protected:
        output["exclusion"] = "effective_domain_reserved"
    return output


def read_closure_rows(receipt):
    for region in REGIONS:
        for job in ("c2-workload-stress", "c4-steady-session"):
            path = V3 / "regions" / region / job / "metadata/collection_accepted_manifest.jsonl"
            receipt[str(path)] = sha256(path)
            for row in rows(path):
                if job == "c4-steady-session" or row["workload_type"] in {"W3", "W4", "W5"}:
                    yield dict(row, campaign_id=job)


def added_metadata(row, canonical, protected, folds):
    attempt, job, region = row["attempt_id"], row["campaign_id"], row["region"]
    raw = Path(row["raw_directory"])
    source_job = raw.parent.parent.name
    if (source_job != job and not (job == "c2-w2-site-coverage"
                                  and source_job == "c2-workload-stress" and row.get("reused_capture"))):
        raise ValueError(f"Unexpected source campaign for {attempt}")
    result = safe_result(raw, V3 / "regions" / region / source_job / "raw", attempt)
    if (region not in REGIONS or row["condition"] not in {"pure", "top"}
            or row["condition"] != result["condition"] or not result.get("eligible")
            or not result.get("pcap_retained")
            or any((raw / f"{view}.pcap").is_symlink()
                   or (raw / f"{view}.pcap").stat().st_size <= 24 for view in VIEWS)):
        raise ValueError(f"Unqualified finalized capture: {attempt}")
    workload = "C4" if job == "c4-steady-session" else row["workload_type"]
    if row["site_partition"].lower() in PROTECTED or workload not in FRESH | PRESSURE:
        raise ValueError(f"Unexpected sealed or unknown task: {attempt}")
    http = result.get("http") or {}
    phase = result.get("phases") or {}
    fixed = job == "c2-workload-stress"
    site = row.get("registered_domain") or canonical(row["domain"]) or row["domain"]
    if fixed:
        site = row["domain"]
    fold = 0 if fixed else row.get("site_fold", folds.get(site))
    anchor = job in {"c5c6-anchor-before", "c5c6-anchor-target-before"}
    if workload in FRESH and not fixed and not anchor and (site not in folds or fold != folds[site]):
        raise ValueError(f"Conflicting active site fold: {attempt}")
    variant = "ny_fixed" if fixed else row.get("workload_variant") or "default"
    start, end = phase.get("request_started"), phase.get("request_finished")
    session = result.get("session_id_steady")
    if workload == "C4":
        if not session:
            raise ValueError(f"No C4 session identity: {attempt}")
        visits = http.get("visits") or []
        actual = {canonical(urlsplit(visit.get("url") or "").hostname) for visit in visits}
        if actual & protected:
            return dict(row, workload_type=workload, exclusion="effective_domain_reserved")
        seventh = next((visit for visit in visits
                        if visit.get("visit_index_in_session", visit.get("visit_index")) == 6), {})
        start = seventh.get("start_epoch")
        if row["condition"] == "top" and (phase.get("tor_bootstrapped") is None
                                          or start is None or start < phase["tor_bootstrapped"]):
            start = None
    if site in protected:
        return dict(row, workload_type=workload, exclusion="effective_domain_reserved")
    host = result.get("proxy_ip")
    local = result.get("local_endpoint")
    outer_filter = (result.get("capture_filters") or {}).get("client_outer", "")
    mapped_port = re.search(r"\bport\s+(\d+)\b", outer_filter)
    port = result.get("inbound_port") or (int(mapped_port[1]) if mapped_port else None)
    if not host or not local or not port:
        raise ValueError(f"Missing observed proxy endpoint: {attempt}")
    ident = f"{region}/{job}/{attempt}"
    metadata = {
        key: row.get(key) for key in (
            "attempt_id", "task_id", "pair_id", "campaign_id", "region", "condition", "wrapper",
            "carrier_id", "arm_id", "domain", "site_partition", "source_task_id", "reused_capture",
        )
    }
    metadata.update(task_uid=f"{region}/{job}/{row['task_id']}", attempt_uid=ident,
                    source_dataset=f"recapture-v3/{region}/{source_job}", raw_directory=str(raw),
                    registered_domain=site, site_fold=fold, workload_type=workload,
                    workload_variant=variant, target_stratum="fixed" if fixed else "public",
                    permitted_use=("diagnostic_only" if anchor else
                                   "evaluation_only" if workload in PRESSURE else "dev_train"),
                    observer_start_epoch=start, observer_end_epoch=end, session_id_steady=session,
                    capture_snaplen=result.get("capture_snaplen"), proxy_ip=host, local_endpoint=local,
                    proxy_port=int(port), phases=phase, sealed=False)
    metadata["endpoint_configuration"] = dict(
        proxy_ip=host, outer_filter=outer_filter,
        carrier_config_sha256=result.get("carrier_config_sha256"),
        server_config_sha256=(result.get("server_start_state") or {}).get("config_sha256"))
    return metadata


def extract(task, events_directory=None):
    path = Path(task["raw_directory"]) / "client_outer.pcap"
    if path.is_symlink():
        raise ValueError(f"Capture path is a link: {task['attempt_uid']}")
    flows, packets, failure = parse_pcap(path)
    if failure:
        raise RuntimeError(f"Parser failed for {task['attempt_uid']}: {failure}")
    start, end = task["observer_start_epoch"], task["observer_end_epoch"]
    warm = task["phases"].get("warmup_closed") or 0
    grouped = defaultdict(list)
    for packet in packets:
        grouped[packet[1]].append(packet)
    event_rows, candidates, modeled = [], [], []
    remote, local, port = task["proxy_ip"], task["local_endpoint"], task["proxy_port"]
    for key, flow in flows.items():
        series = grouped[key]
        orientations = [
            "up" if packet[2] == local and packet[4:6] == (remote, port)
            else "down" if packet[2:4] == (remote, port) and packet[4] == local else None
            for packet in series
        ]
        syn = next((direction for direction, packet in zip(orientations, series)
                    if packet[8] and not packet[9]), None)
        valid = orientations[0] == "up" and None not in orientations and (
            flow["transport"] == "udp" or syn == "up")
        role = "warmup" if warm and flow["first_epoch"] < warm else "target_lifetime"
        family = {
            "tcp": "tcp_tls_visible" if flow["tls_client_hello"] else "tcp_opaque",
            "udp": "udp_quic_visible" if flow["quic_long_headers"] else "udp_opaque",
        }[flow["transport"]]
        candidate_id = f"{task['attempt_uid']}__{key}"
        candidate = dict(flow, candidate_id=candidate_id, attempt_uid=task["attempt_uid"],
                         task_id=task["task_id"], attempt_id=task["attempt_id"],
                         observable_family=family, physical_direction=orientations[0],
                         first_syn_direction=syn, direction_valid=valid, connection_role=role,
                         mapping_status="resolved" if valid else "invalid_direction",
                         permitted_use=task["permitted_use"])
        candidates.append(candidate)
        selected = defaultdict(list)
        for index, (direction, packet) in enumerate(zip(orientations, series)):
            timestamp = packet[0]
            if events_directory is not None:
                event_rows.append(dict(candidate_id=candidate_id, outer_connection_id=key,
                                       attempt_id=task["attempt_id"], task_id=task["task_id"],
                                       event_index=index, capture_timestamp=timestamp,
                                       direction=direction or "unknown", frame_length=packet[6],
                                       payload_length=packet[7], fin_seen=int(packet[10]), rst_seen=int(packet[11]),
                                       transport=flow["transport"], connection_role=role,
                                       tcp_syn=int(packet[8]), tcp_ack=int(packet[9]), observable_family=family,
                                       request_started=start, request_finished=end))
            if start is not None and end is not None and start <= timestamp <= end:
                selected[direction].append(packet)
        if not valid or role == "warmup" or set(orientations) != {"up", "down"}:
            continue
        tensor = np.zeros((2, BUDGET, 5), dtype=np.float32)
        lengths, shape = [], {}
        for index, direction in enumerate(("up", "down")):
            observed = selected[direction]
            chosen = observed[OFFSET:OFFSET + BUDGET]
            timestamps = np.asarray([packet[0] for packet in chosen])
            if (np.diff(timestamps) < 0).any():
                candidate["mapping_status"] = "nonmonotonic_capture_order"
                break
            if chosen:
                tensor[index, :len(chosen), :2] = np.log1p([packet[6:8] for packet in chosen])
                tensor[index, :len(chosen), 2] = np.log1p(np.diff(timestamps, prepend=timestamps[0]) * 1000)
                tensor[index, :len(chosen), 3:] = [packet[10:12] for packet in chosen]
            lengths.append(len(chosen))
            shape[direction] = {
                "events": len(observed),
                "span_seconds": observed[-1][0] - observed[0][0] if observed else None,
                "median_frame_length": float(np.median([packet[6] for packet in observed])) if observed else None,
            }
        if len(lengths) == 2:
            modeled.append((dict(candidate, use_in_snapshot=True, **{
                key: task.get(key) for key in ("region", "registered_domain", "wrapper", "carrier_id",
                                              "condition", "site_fold", "workload_type", "workload_variant",
                                              "target_stratum", "session_id_steady", "task_uid", "pair_key",
                                              "site_partition", "source_dataset")
            }), tensor, lengths, shape))
    event_receipt = None
    if events_directory is not None:
        event_path = events_directory / task["region"] / task["campaign_id"] / (task["attempt_id"] + ".jsonl.gz")
        event_path.parent.mkdir(parents=True, exist_ok=True)
        with event_path.open("xb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as zipped:
            for event in event_rows:
                zipped.write(encoded(event).encode())
        for candidate in candidates:
            candidate["event_path"] = str(event_path)
        for flow, _, _, _ in modeled:
            flow["event_path"] = str(event_path)
        event_receipt = dict(path=str(event_path), sha256=sha256(event_path), events=len(event_rows),
                             input_pcap=str(path), input_sha256=sha256(path))
    return candidates, modeled, event_receipt


def freeze(run, workers):
    prepared = run / "snapshot"
    prepared.mkdir()
    source_proof = audit_finalization(V3)
    write_json(run / "capture_preflight.json", source_proof)
    provenance = source_proof["metadata_sha256"].copy()
    canonical, protected, folds, registries = register_sites()
    for path in registries:
        provenance[str(path)] = sha256(path)
    old_names = ("task_manifest.jsonl", "flow_manifest.jsonl", "features.npy", "lengths.npy", "protocol.json")
    for name in old_names:
        path = M0 / name
        provenance[str(path)] = sha256(path)
    old_tasks = list(rows(M0 / "task_manifest.jsonl"))
    for row in old_tasks:
        folds.setdefault(row["registered_domain"], row["site_fold"])
    added_rows = list(chain(*(read_json(V3 / path)["tasks"] for path in SOURCES.values()),
                            read_closure_rows(provenance)))
    baseline_shapes = {"W2": 1190, "W4": 3589, "W3": 1060, "W5": 1063, "steady": 473}
    if Counter(row["workload_type"] for row in added_rows) != baseline_shapes:
        raise ValueError("Accepted closure counts do not match the frozen collection handoff")
    exclusions = []
    tasks = {}
    groups = defaultdict(list)
    print("M0PRIME_INPUTS", len(old_tasks), len(added_rows), flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        legacy = pool.map(lambda row: w1_metadata(row, canonical, protected), old_tasks)
        additions = lambda: pool.map(lambda row: added_metadata(row, canonical, protected, folds), added_rows)
        for index, task in enumerate(chain(legacy, additions()), 1):
            if index % 2000 == 0:
                print("M0PRIME_METADATA", index, "/", len(old_tasks) + len(added_rows), flush=True)
            pair = pair_key(task)
            if task.get("exclusion"):
                exclusions.append(dict(attempt_id=task["attempt_id"], workload=task["workload_type"],
                                       reason=task["exclusion"]))
                if pair:
                    groups[pair].append(None)
                continue
            if task["workload_type"] == "W1":
                site = task["registered_domain"]
                task["site_fold"] = folds.setdefault(site, task["site_fold"])
            task["pair_key"] = pair
            if task["attempt_uid"] in tasks:
                raise ValueError(f"Duplicate attempt UID: {task['attempt_uid']}")
            tasks[task["attempt_uid"]] = task
            if pair and task["workload_type"] in FRESH:
                groups[pair].append(task)
    for pair, members in groups.items():
        active = [task for task in members if task is not None]
        if len(active) != len(members) or len({task["site_fold"] for task in active}) > 1:
            for task in active:
                exclusions.append(dict(attempt_id=task["attempt_id"], workload=task["workload_type"],
                                       reason="pair_spans_reserved_or_disjoint_fold"))
                tasks.pop(task["attempt_uid"])
        elif len({(task["registered_domain"], task["carrier_id"]) for task in active}) > 1:
            for task in active:
                task["pair_key"] = None
    if len({task["attempt_id"] for task in tasks.values()}) != len(tasks):
        raise ValueError("Duplicate physical attempt IDs")
    if len({task["raw_directory"] for task in tasks.values()}) != len(tasks):
        raise ValueError("Duplicate physical capture references")
    old_flow_rows = list(rows(M0 / "flow_manifest.jsonl"))
    old_values = np.load(M0 / "features.npy", mmap_mode="r")
    old_lengths = np.load(M0 / "lengths.npy", mmap_mode="r")
    if len(old_values) != len(old_lengths) or len(old_values) != len(old_flow_rows):
        raise ValueError("Inconsistent historical feature index")
    metadata = []
    keep = []
    lengths = []
    tensors = []
    candidates = []
    event_index = []
    for index, flow in enumerate(old_flow_rows):
        task = tasks.get(flow["attempt_uid"])
        if task is None:
            continue
        metadata.append(dict(flow, **{key: task.get(key) for key in (
            "registered_domain", "site_fold", "pair_id", "pair_key", "target_stratum", "workload_variant",
        )}, session_id_steady=None))
        keep.append(index)
    added = [task for task in tasks.values() if task["workload_type"] != "W1"]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, (flows, values, event) in enumerate(
                pool.map(lambda task: extract(task, prepared / "events"), added), 1):
            candidates.extend(flows)
            event_index.append(event)
            for flow, tensor, length, _ in values:
                metadata.append(flow)
                tensors.append(tensor)
                lengths.append(length)
            if index % 250 == 0:
                print("M0PRIME_EXTRACT", index, "/", len(added), flush=True)
    counts = Counter((task["workload_type"], task["condition"]) for task in tasks.values())
    if set(counts) != {(workload, condition) for workload in FRESH | PRESSURE
                       for condition in ("pure", "top") if workload not in {"W3", "W5"} or condition == "pure"}:
        raise ValueError("Unexpected class support in frozen tasks")
    fit = np.concatenate((old_values[keep], np.asarray(tensors, dtype=np.float32)), axis=0)
    lens = np.concatenate((old_lengths[keep], np.asarray(lengths, dtype=np.int32)), axis=0)
    np.save(prepared / "features.npy", fit)
    np.save(prepared / "lengths.npy", lens)
    write_rows(prepared / "task_manifest.jsonl", tasks.values())
    write_rows(prepared / "flow_manifest.jsonl", metadata)
    write_rows(prepared / "new_candidates.jsonl", candidates)
    write_rows(prepared / "event_index.jsonl", event_index)
    write_rows(prepared / "exclusions.jsonl", exclusions)
    write_json(prepared / "source_hashes.json", provenance)
    covered = [{metadata[idx]["attempt_uid"] for idx in np.flatnonzero(lens[:, direction] > 0)}
               for direction in range(2)]
    exposure = {
        workload: {
            "tasks": sum(task["workload_type"] == workload for task in tasks.values()),
            "flows": sum(flow["workload_type"] == workload for flow in metadata),
            "scorable_up_tasks": sum(task["workload_type"] == workload and uid in covered[0]
                                     for uid, task in tasks.items()),
            "scorable_down_tasks": sum(task["workload_type"] == workload and uid in covered[1]
                                       for uid, task in tasks.items()),
        }
        for workload in sorted(FRESH | PRESSURE)
    }
    files = {path.name: sha256(path) for path in sorted(prepared.iterdir()) if path.is_file()}
    receipt = dict(status="complete", files_sha256=files,
                   snapshot_sha256=hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                   active_subcohort=dict(sorted(Counter(task["workload_type"] + "/" + task["workload_variant"]
                                                       for task in tasks.values()).items())),
                   counts=exposure,
                   exclusions=dict(Counter(row["reason"] for row in exclusions)),
                   fold_reassignments_due_to_effective_sites=sum(
                       row["attempt_uid"] in tasks and tasks[row["attempt_uid"]]["site_fold"] != row["site_fold"]
                       for row in old_tasks),
                   w1_source=str(M0), new_events=len(event_index), new_candidates=len(candidates),
                   protected_inputs_read=False)
    write_json(run / "snapshot.json", receipt)
    print("M0PRIME_SNAPSHOT", json.dumps(receipt, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    freeze(args.run, args.workers)


if __name__ == "__main__":
    main()
