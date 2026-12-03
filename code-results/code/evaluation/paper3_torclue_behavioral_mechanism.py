#!/usr/bin/env python3
"""Trace W4m length evidence across four views of the same authorized visits."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_address
import json
from pathlib import Path
import re
import subprocess

import numpy as np
import pandas as pd

from paper3_a1_stage_data import (NS, VIEWS, cohort, endpoint_packets, guarded, initiator, joined_outer,
                                 logged_routes, read_packets, time_ns, verified_pre_destinations, window_payload)
from paper3_budgeted_transfer_data import FEATURES, W4M_MANIFEST, frozen_sites, read_json, records, utc_now
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import read_a1
from paper3_direction_a_features import build_features
from paper3_structure_feasibility import byte_and_timing_features
from paper3_torclue_behavioral_evidence import (complete, frame_from_rows, matrices, metrics, score_frame, scopes,
                                                write_run)
from paper3_torclue_local_observations import bind
from paper3_torclue_scientific_controls import compare, verified
from paper3_w4m_structure_events import file_digest


WINDOW_FIELDS = ("sample_id", "attempt", "pair", "site", "fold", "carrier", "condition", "phase", "budget_s", "start_s")
PERTURBATIONS = {"quantize32": lambda n: max(1, 32 * ((n + 16) // 32)),
                 "quantize128": lambda n: max(1, 128 * ((n + 64) // 128)),
                 "scale075": lambda n: max(1, round(.75 * n)),
                 "offset32": lambda n: n + 32}
CONTROL_TYPES = {"CIRC", "ORCONN", "STREAM"}


def view_packets(raw, receipt, view):
    path = guarded(raw / f"{view}.pcap")
    expected = receipt["views"][view]
    if not expected["parse_ok"] or file_digest(path) != expected["sha256"]:
        raise ValueError(f"{view} differs from the accepted capture")
    return read_packets(path, "tcp")


def pre_path(packets, receipt):
    match = re.fullmatch(r"tcp port (\d+)", receipt["capture_filters"]["pre"])
    if not match:
        raise ValueError("The proxy entry has no audited local port")
    port = int(match[1])
    result = []
    for p in packets:
        if not (ip_address(p.source[0]).is_loopback and ip_address(p.dest[0]).is_loopback):
            continue
        if p.dest[1] == port and p.source[1] != port:
            result.append((p, 0, p.source))
        elif p.source[1] == port and p.dest[1] != port:
            result.append((p, 1, p.dest))
    return result


def egress_path(packets, endpoints):
    by_stream = defaultdict(list)
    for p in packets:
        if p.dest in endpoints and p.source not in endpoints:
            by_stream[p.stream].append((p, 0, p.source))
        elif p.source in endpoints and p.dest not in endpoints:
            by_stream[p.stream].append((p, 1, p.dest))
    qualified = [row for stream in by_stream.values()
                 if any(initiator(p, direction) for p, direction, _ in stream) for row in stream]
    return sorted(qualified, key=lambda item: (item[0].time, item[0].frame))


def control_times(raw):
    events = defaultdict(list)
    with guarded(raw / "tor-control.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            match = re.match(r"650[- ](CIRC|ORCONN|STREAM)\b", row.get("line", ""))
            if match and row.get("epoch") is not None:
                events[match[1]].append(time_ns(row["epoch"]))
    return {key: sorted(events[key]) for key in CONTROL_TYPES}


def nearby(events, times, start):
    def match(time, stamps, radius):
        i = bisect_left(stamps, time - radius)
        return i < len(stamps) and stamps[i] <= time + radius

    return {f"{kind}_{radius}ms": sum(match(start + e.time, stamps, radius * 1_000_000)
                                      for e in events if e.direction == 0)
            for kind, stamps in times.items() for radius in (50, 250)}


def view_row(base, view, events, status, span_s, **extra):
    result = dict(base, view=view, status=status, observed_span_s=span_s, **extra)
    if status != "available":
        return result
    result.update(dict(zip(FEATURES, byte_and_timing_features(events)["timing"], strict=True)))
    result.update(up_events=sum(e.direction == 0 for e in events), down_events=sum(e.direction == 1 for e in events),
                  connections=len({event.connection for event in events}),
                  size_hist=[dict(Counter(e.payload for e in events if e.direction == direction)) for direction in (0, 1)])
    return result


def measure_visit(root, row, saved, register, folds, windows):
    raw, receipt, outer, port, common = bind(root, "W4m", row, register, folds, saved)
    nat = receipt["server_start_state"]["nat_client"]
    top = common["condition"] == "top"
    measure = {"client_outer": outer}
    failures = {}
    for view in ("pre", "vps_ingress", "vps_egress"):
        try:
            packets = view_packets(raw, receipt, view)
            if view == "pre":
                measure[view] = pre_path(packets, receipt)
            elif view == "vps_ingress":
                measure[view] = endpoint_packets(packets, nat, port)
            else:
                if top:
                    inner_targets = verified_pre_destinations(raw, receipt)
                else:
                    local_peers = {peer for _, _, peer in measure.get("pre", [])}
                    inner_targets = {target for peer, target in logged_routes(raw / "client.log") if peer in local_peers}
                targets = {target for peer, target in logged_routes(raw / "vps-connections.log")
                           if peer[0] == nat and target in inner_targets}
                attributed = egress_path(packets, targets) if targets else []
                if attributed:
                    measure[view] = attributed
                else:
                    failures[view] = "unresolved_route"
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            failures[view] = "truncated_transport_frame" if "truncated" in str(error) else type(error).__name__
    clock = joined_outer(outer, measure.get("vps_ingress", []))[2]
    controls = control_times(raw) if top and (raw / "tor-control.jsonl").is_file() else {}
    outer_start = outer[0][0].time
    application_start = time_ns(receipt["phases"]["request_started"])
    result, perturbed, transport = [], [], []
    for view, packets in measure.items():
        events = window_payload(packets, packets[0][0].time, packets[-1][0].time + 1) if packets else []
        transport.append(dict(attempt=common["attempt"], carrier=common["carrier"], condition=common["condition"],
                              region=common["region"], view=view, tcp_payload_frames=sum(p.size > 0 for p, _, _ in packets),
                              full_new_events=len(events),
                              full_payload_sum=sum(p.size for p, _, _ in packets), full_new_sum=sum(e.payload for e in events),
                              max_tcp_payload=max((p.size for p, _, _ in packets), default=0),
                              tcp_payload_over_1460=sum(p.size > 1460 for p, _, _ in packets),
                              declared_snaplen=receipt.get("capture_snaplen")))
    for window in windows:
        if any(window[k] != common[k] for k in ("attempt", "pair", "site", "condition", "fold", "sha256")):
            raise ValueError("An observed visit differs from its frozen score identity")
        base = {key: window[key] for key in WINDOW_FIELDS}
        base.update(label=int(top), outer_connections=window["counts"][4])
        start = outer_start + round(window["start_s"] * NS)
        end = outer_start + round(window["usable_end_s"] * NS)
        local = window_payload(outer, start, end)
        duration = round(window["duration_s"] * NS)
        nominal = build_features(local, duration, window["sha256"], window["sample_id"])
        if nominal["counts"] != window["counts"] or not np.allclose(nominal["stats"], window["stats"], rtol=0., atol=1e-10):
            raise ValueError("Outer length replay differs from the registered inference window")
        result.append(view_row(base, "client_outer", local, "available", (end - start) / NS,
                               **nearby(local, controls, start),
                               up_before_request=sum(start + e.time < application_start for e in local if e.direction == 0),
                               up_after_request=sum(start + e.time >= application_start for e in local if e.direction == 0),
                               **{f"{kind}_window_events": bisect_left(stamps, end) - bisect_left(stamps, start)
                                  for kind, stamps in controls.items()}))
        for view in ("pre", "vps_ingress", "vps_egress"):
            if view not in measure:
                result.append(view_row(base, view, [], failures.get(view, "unavailable"), None))
                continue
            if view == "pre":
                low, high = start, end
            elif clock:
                lower, upper = clock
                low, high = start + upper, end + lower
            else:
                result.append(view_row(base, view, [], "unresolved_vps_clock", None))
                continue
            result.append(view_row(base, view, window_payload(measure[view], low, high), "available", (high - low) / NS,
                                   clock_width_ms=(clock[1] - clock[0]) / 1e6 if view != "pre" else 0))
        if window["budget_s"] == 5 and window["phase"] in {"M", "L"}:
            perturbed.append(dict(window, perturbation="identity_replay"))
            for variation, adjust in PERTURBATIONS.items():
                updated = [e._replace(payload=adjust(e.payload)) for e in local]
                values = build_features(updated, duration, window["sha256"], window["sample_id"])
                if values["counts"][2:] != window["counts"][2:]:
                    raise ValueError("Length perturbation altered event or connection counts")
                perturbed.append(window | values | {"perturbation": variation})
    return result, perturbed, transport


def site_interval(pairs, values):
    use = pd.DataFrame({"site": pairs["site"].to_numpy(), "value": values}).groupby("site").value.agg(["sum", "size"])
    rng = np.random.default_rng(13)
    draw = rng.integers(len(use), size=(2000, len(use)))
    totals, sizes = use["sum"].to_numpy()[draw].sum(axis=1), use["size"].to_numpy()[draw].sum(axis=1)
    return np.quantile(totals / sizes, (.025, .975)).tolist()


def joint_effects(frame):
    out = []
    names = ("up_log_size_mean", "down_log_size_mean", "up_log_size_std", "down_log_size_std", "log_up_bytes", "log_down_bytes")
    for (phase, budget), stage in frame.groupby(["phase", "budget_s"]):
        for carrier, carrier_cell in [("all", stage), *list(stage.groupby("carrier"))]:
            for scope, cell in [("all", carrier_cell), ("both_one", carrier_cell[carrier_cell.outer_connections == 1])]:
                for panel, views in (("local", ("pre", "client_outer")), ("four_views", VIEWS),
                                     ("outer_vs_ingress", ("client_outer", "vps_ingress"))):
                    used = cell[(cell.status == "available") & cell.view.isin(views)]
                    for name in names:
                        direction = name.split("_")[0] if name.startswith(("up_", "down_")) else name.split("_")[1]
                        nmin = 2 if name.endswith("std") else 1
                        for support in ("all_direction_states", "all_views_direction_present"):
                            selected = used if support == "all_direction_states" else used[used[f"{direction}_events"] >= nmin]
                            p = selected.pivot(index=["pair", "site"], columns=["view", "label"], values=name)
                            if any((v, k) not in p for v in views for k in (0, 1)):
                                continue
                            p = p.dropna().reset_index()
                            if not len(p):
                                continue
                            effects = {v: np.sign(p[v, 1] - p[v, 0]).to_numpy() for v in views}
                            for v in views:
                                values = effects[v]
                                low, high = site_interval(p, values) if carrier == "all" else (np.nan, np.nan)
                                out.append(dict(phase=phase, budget_s=budget, carrier=carrier, scope=scope, panel=panel,
                                                support=support, metric=name, view=v, pairs=len(p), sites=p.site.nunique(),
                                                signed_effect=values.mean(), low=low, high=high,
                                                pure_median=p[v, 0].median(), top_median=p[v, 1].median()))
                            if "pre" in views:
                                for v in views:
                                    if v == "pre":
                                        continue
                                    diff = effects[v] - effects["pre"]
                                    low, high = site_interval(p, diff) if carrier == "all" else (np.nan, np.nan)
                                    out.append(dict(phase=phase, budget_s=budget, carrier=carrier, scope=scope, panel=panel,
                                                    support=support, metric=name, view=f"{v}-pre", pairs=len(p),
                                                    sites=p.site.nunique(), signed_effect=diff.mean(), low=low, high=high))
    return out


def payload_histograms(frame):
    result = []
    for (phase, budget, view), panel in frame[frame.status == "available"].groupby(["phase", "budget_s", "view"]):
        if budget != 5 or view not in ("client_outer", "pre"):
            continue
        for carrier, group in [("all", panel), *list(panel.groupby("carrier"))]:
            for scope, cell in (("all", group), ("both_one", complete(group[group.outer_connections == 1]))):
                for condition, subset in cell.groupby("condition"):
                    for direction in (0, 1):
                        exact = Counter()
                        for values in subset.size_hist:
                            exact.update(values[direction])
                        if not exact:
                            continue
                        common = dict(phase=phase, carrier=carrier, view=view, direction=direction, scope=scope,
                                      condition=condition, observations=len(subset), events=exact.total())
                        for rank, (size, n) in enumerate(exact.most_common(12), start=1):
                            result.append(dict(**common, kind="exact_top", rank=rank, low_bytes=size, high_bytes=size, count=n))
                        edges = (1, 64, 128, 256, 384, 512, 640, 768, 896, 1024, 1280, 1461, 2001, 4001)
                        for left, right in zip(edges, (*edges[1:], 2**31)):
                            count = sum(n for size, n in exact.items() if left <= size < right)
                            result.append(dict(**common, kind="range", low_bytes=left, high_bytes=right - 1, count=count))
    return result


def perturbation_metrics(ledger, model_path):
    bank = {(r["method"], r["fold"]): r for r in records(model_path)}
    predictions, summaries, contrasts = [], [], []
    for variation, group in sorted(ledger.items()):
        base, values = frame_from_rows(group), matrices(group)
        for fold in range(5):
            test = np.flatnonzero(base.fold.to_numpy() == fold)
            for name in ("F1-rule", "F1-tree", "F3", "F7", "F8"):
                predictions.append(score_frame(base, group, values[name], test, name, bank[name, fold], perturbation=variation))
    predictions = pd.concat(predictions, ignore_index=True)
    for (phase, name), cell in predictions.groupby(["phase", "method"]):
        reference = cell[cell.perturbation == "identity_replay"]
        for variation, group in cell.groupby("perturbation"):
            for scope in ("all", "both_one"):
                a, b = scopes(reference)[scope], scopes(group)[scope]
                summaries.append(dict(phase=phase, method=name, perturbation=variation, scope=scope, **metrics(b)))
                if variation != "identity_replay" and name in ("F1-tree", "F3", "F7"):
                    contrasts.append(dict(perturbation=variation, **compare(a, b, "frozen_input_sensitivity", scope, phase, 5)))
    return predictions, summaries, contrasts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for key in ("root", "a1", "data", "minimal"):
        parser.add_argument(f"--{key}", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    started = utc_now()
    models, = verified(args.minimal, ("models.jsonl.gz",))
    data = args.data / "windows.jsonl.gz"
    if file_digest(data) != read_json(args.data / "coverage.json")["files"][data.name]:
        raise ValueError("Short-window ledger differs from the extraction receipt")
    windows = defaultdict(list)
    for row in records(data):
        if row["frozen_tcp"] and row["scorable"] and row["phase"] in {"E", "M", "L"} and (
                row["task"] == "regression" or (row["task"] == "fixed" and row["budget_s"] == 5)):
            windows[row["attempt"]].append(row)
    if len(windows) != 994 or sum(map(len, windows.values())) != 5963:
        raise ValueError("Four-view input differs from the registered W4m analysis roster")
    reg = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, reg)
    a1 = read_a1(args.a1)
    allowed = [r for r in cohort(args.root) if r["attempt_id"] in windows]
    if len(allowed) != len(windows) or {r["attempt_id"] for r in allowed} != windows.keys():
        raise ValueError("W4m event identities do not all match the accepted campaign")

    def measure(row):
        attempt = row["attempt_id"]
        return measure_visit(args.root, row, a1[attempt], reg, folds, windows[attempt])

    observations, perturbations, transport_audit = [], defaultdict(list), []
    with ThreadPoolExecutor(args.workers) as workers:
        for i, (views, changed, transport) in enumerate(workers.map(measure, allowed), start=1):
            observations.extend(views)
            for r in changed:
                perturbations[r["perturbation"]].append(r)
            transport_audit.extend(transport)
            if i % 100 == 0:
                print(f"Four views: {i}/{len(allowed)} visits", flush=True)
    frame = pd.DataFrame(observations)
    edges = payload_histograms(frame)
    coverage = frame.groupby(["phase", "budget_s", "view", "carrier", "condition", "status"]).size().rename("observations").reset_index()
    clock = frame[frame.view == "vps_ingress"].drop_duplicates("attempt").groupby(["carrier", "condition"]).clock_width_ms.agg(
        observations="size", measured="count", minimum="min", median="median", maximum="max").reset_index()
    control_cols = [c for c in frame if c.endswith("ms") and c != "clock_width_ms" or c.endswith("_window_events")]
    tor_times = frame[(frame.label == 1) & (frame.view == "client_outer")].groupby(["phase", "budget_s"])[
        control_cols + ["up_events", "up_before_request", "up_after_request"]].sum().reset_index()
    tx = pd.DataFrame(transport_audit)
    tx_summary = tx.groupby(["view", "carrier", "condition"]).agg(
        visits=("attempt", "size"), tcp_payload_frames=("tcp_payload_frames", "sum"), unique_payload_events=("full_new_events", "sum"),
        tcp_payload_bytes=("full_payload_sum", "sum"), unique_payload_bytes=("full_new_sum", "sum"),
        max_tcp_payload=("max_tcp_payload", "max"), tcp_payload_over_1460=("tcp_payload_over_1460", "sum")).reset_index()
    scores, sensitivity, sens_contrasts = perturbation_metrics(perturbations, models)
    write_run(args.output, started, [data, args.a1, args.root / W4M_MANIFEST, models], {
        "cross-view-effects.csv": joint_effects(frame), "view-coverage.csv": coverage, "clock-support.csv": clock,
        "tor-timing.csv": tor_times, "transport-profile.csv": tx_summary, "payload-frequencies.csv": edges,
        "sensitivity.csv": sensitivity, "sensitivity-contrasts.csv": sens_contrasts,
        "sensitivity-scores.csv.gz": scores, "view-rows.csv.gz": frame.drop(columns="size_hist"),
        "transport-visits.csv.gz": tx,
    }, [], visits=len(allowed), view_rows=len(frame), replayed_windows=sum(map(len, windows.values())),
              perturbations=list(PERTURBATIONS), workers=args.workers,
              argv={key: str(value) for key, value in vars(args).items()},
              alignment="pre and client outer share client clock; VPS uses conservative interval from unique TCP signatures")


if __name__ == "__main__":
    main()
