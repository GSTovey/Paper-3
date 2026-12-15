#!/usr/bin/env python3
"""Measure the seven frozen TorClue evaluation paths on the same W4m visits."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import gc
from itertools import takewhile
import os
from pathlib import Path
import pickle
import platform
import random
from statistics import median
from sys import getsizeof
from time import perf_counter_ns
import tracemalloc

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from threadpoolctl import threadpool_info

from paper3_a1_stage_data import NS, window_payload
from paper3_budgeted_transfer_data import read_json, utc_now, write_json
from paper3_torclue_behavior_units import ratio_bin
from paper3_torclue_complementary import CLOCKS, CONTROL, EARLY_CLOCKS, HEAD, NO_CONTEXT, arbitrary_matrix
from paper3_torclue_early_evaluate import load, role_for
from paper3_torclue_early_native_views import FLOW_PACKETS, PAYLOAD_BYTES, Packet, past_features
from paper3_torclue_early_replay import MS
from paper3_torclue_refinement_inputs import iter_visits
from paper3_unified_recognition import fit_artifact, predictor, select_matrix


BUDGET_MS = (1000, 2000, 5000)
SEED = 13
METHODS = ("R1b-frozen", "two-units-minimum", "TorClue-basic", CONTROL,
           "ECHO-dist-LR", "NestTor-PAST-HGB", "ET-BERT-pooled", "TCP-event-extraction")


def load_pickle(path):
    with path.open("rb") as stream:
        return pickle.load(stream)


def save_pickle(path, artifact):
    with path.open("xb") as stream:
        pickle.dump(artifact, stream, protocol=5)


def choose_sample(source, output, pairs_per_cell):
    receipt = read_json(source.with_suffix(".json"))
    if receipt["status"] != "complete" or receipt["visits"] != receipt["expected"]:
        raise ValueError("The complete W4m inputs must be available before sampling")
    candidates = defaultdict(dict)
    total = 0
    for visit in iter_visits(source):
        total += 1
        row = visit["identity"]
        span, events = visit["windows"]["E"]
        if span >= max(BUDGET_MS) * MS and events and events[0].time < min(BUDGET_MS) * MS:
            candidates[row["fold"], row["carrier"], row["pair"]][row["condition"]] = row["attempt"]
    if total != receipt["visits"]:
        raise ValueError("W4m visit count differs from the replay receipt")
    strata = defaultdict(list)
    for (fold, carrier, pair), sides in sorted(candidates.items()):
        if set(sides) == {"pure", "top"}:
            strata[fold, carrier].append((pair, sides))
    selected = set()
    sampling = []
    rng = random.Random(SEED)
    for (fold, carrier), records in sorted(strata.items()):
        draws = rng.sample(records, min(pairs_per_cell, len(records)))
        selected.update(attempt for _, sides in draws for attempt in sides.values())
        sampling.append(dict(fold=fold, carrier=carrier, eligible_pairs=len(records), selected_pairs=len(draws)))
    if len(strata) != 25 or len(selected) != 2 * sum(row["selected_pairs"] for row in sampling):
        raise ValueError("The common efficiency sample lacks a fold/carrier cell")
    with output.open("xb") as stream:
        for visit in iter_visits(source):
            if visit["identity"]["attempt"] in selected:
                pickle.dump(visit, stream, protocol=5)
    write_json(output.with_suffix(".json"), dict(status="complete", source=str(source), seed=SEED,
               budgets_ms=BUDGET_MS, eligible_pairs=sum(row["eligible_pairs"] for row in sampling),
               sampled_visits=len(selected), cells=sampling, sampled_utc=utc_now()))


def recover_cascade(early, observations, workpoints, output):
    """Materialize source-only heads omitted from the original prediction ledger."""
    dataset = load(early, "W4m")
    frame = dataset.frame
    y = frame.label.to_numpy()
    eligible = np.ones(len(frame), dtype=bool)
    fixed = {ms: np.asarray([r["fixed"][str(ms)]["code"] if r["horizon_ns"] >= ms * MS else None
                             for r in dataset.rows], dtype=float) for ms in EARLY_CLOCKS}
    # The event head uses the all-connection prefix at the confirming frame.
    from paper3_budgeted_transfer_data import records
    from paper3_torclue_behavior_units import observed_units

    by_attempt = {r["attempt"]: r for r in records(observations) if r["position"] == "E"}
    times, exact, units = [], [], []
    for row in dataset.rows:
        previous = row["unit"]
        if previous and previous["ready_ns"] <= row["horizon_ns"]:
            direction = observed_units(by_attempt[row["attempt"]], -1)
            unit = direction["k"]["2"]
            if (direction["ready"][1] != previous["ready_ns"] or unit["bins"] != previous["state"]
                    or unit["event_sha256"] != previous["event_sha256"]):
                raise ValueError("The archived pair-confirmation head has a different source input")
            times.append(previous["ready_ns"])
            exact.append(ratio_bin(unit["equal_time"]))
            units.append(previous["state"])
        else:
            times.append(np.nan)
            exact.append(None)
            units.append([None, None])
    times, units, exact = (np.asarray(x, dtype=float) for x in (times, units, exact))
    cuts = pd.read_csv(workpoints, float_precision="round_trip")
    cuts = cuts.loc[(cuts.study == "site") & (cuts.source == "W4m-E") & (cuts.method == CONTROL)
                    & (cuts.profile == "as-frozen") & cuts.budget_ms.isin(BUDGET_MS)]
    bank = {}
    for fold in range(5):
        test = frame.fold.eq(fold).to_numpy()
        fit, cal = role_for(dataset, [("W4m", dataset, test)], eligible, fold)

        def head(values, source_allowed=None, archive_rule=False):
            present = np.isfinite(values).all(axis=1)
            train = fit[present[fit]]
            if source_allowed is not None:
                train = train[source_allowed[train]]
            if np.unique(y[train]).size != 2 or (archive_rule and np.unique(y[cal[present[cal]]]).size != 2):
                return None
            matrix = select_matrix(arbitrary_matrix(values), train)
            return fit_artifact(matrix, [NO_CONTEXT] * len(train), y[train], np.ones(len(train)), HEAD)

        event = head(np.column_stack((exact, units)), times <= max(EARLY_CLOCKS) * MS)
        clocks = {}
        for ms in EARLY_CLOCKS:
            if ms >= max(BUDGET_MS):
                break
            clocks[ms] = (head(fixed[ms][:, None], archive_rule=True),
                          head(np.where((times <= ms * MS)[:, None], np.column_stack((fixed[ms], units)), np.nan)))
        bank[fold] = dict(event=event, clocks=clocks,
                          cuts=cuts.loc[cuts.fold == fold].set_index("budget_ms").confidence_cut.to_dict())
        if set(bank[fold]["cuts"]) != set(BUDGET_MS):
            raise ValueError("The archived default cascade workpoints are incomplete")
    save_pickle(output, bank)


def add_count(counts, event):
    d = event.direction
    counts[d] += event.payload
    counts[d + 2] += 1


@dataclass(slots=True)
class RunState:
    direction: int
    size: int
    count: int = 1
    run: int = 1
    before_size: int = 0
    before_count: int = 0

    def add(self, event):
        if self.direction == event.direction:
            self.size += event.payload
            self.count += 1
            return None
        self.run += 1
        code = None
        if self.run in (3, 5):
            self.before_size, self.before_count = self.size, self.count
        elif self.run in (4, 6):
            first = (self.before_size, self.before_count)
            second = (self.size, self.count)
            up, down = (first, second) if self.direction else (second, first)
            code = ratio_bin((up[0], down[0], up[1], down[1]))
        self.direction, self.size, self.count = event.direction, event.payload, 1
        return code


class LocalState:
    __slots__ = ("candidates", "locked", "codes")

    def __init__(self):
        self.candidates, self.locked, self.codes = {}, None, None

    def add(self, event):
        if self.codes is not None or (self.locked is not None and event.connection != self.locked[0]):
            return False
        if self.locked is not None:
            conn, segment, first = self.locked
            code = segment.add(event)
            if code is not None:
                self.codes, self.locked = (first, code), None
                return True
        elif event.connection not in self.candidates:
            self.candidates[event.connection] = RunState(event.direction, event.payload)
        else:
            segment = self.candidates[event.connection]
            first = segment.add(event)
            if first is not None:
                self.locked = event.connection, segment, first
                self.candidates.clear()
        return False


def retained_size(value, seen=None):
    """Estimate retained CPython objects once each, including buffers and keys."""
    if seen is None:
        seen = set()
    if id(value) in seen:
        return 0
    seen.add(id(value))
    size = getsizeof(value)
    if isinstance(value, dict):
        return size + sum(retained_size(k, seen) + retained_size(v, seen) for k, v in value.items())
    if isinstance(value, (tuple, list)):
        return size + sum(retained_size(v, seen) for v in value)
    if isinstance(value, (LocalState, RunState)):
        return size + sum(retained_size(getattr(value, name), seen) for name in value.__slots__)
    return size


class Measurement:
    __slots__ = ("state", "score_ns", "online_bytes", "buffer_bytes", "encoder_ns")

    def __init__(self, state=False):
        self.state, self.score_ns, self.online_bytes, self.buffer_bytes, self.encoder_ns = state, 0, 0, 0, 0

    def score(self, fn, *args):
        start = perf_counter_ns()
        val = fn(*args)
        self.score_ns += perf_counter_ns() - start
        return val

    def online(self, *parts):
        self.online_bytes = max(self.online_bytes, retained_size(parts))

    def buffer(self, *parts):
        if self.state:
            self.buffer_bytes = max(self.buffer_bytes, retained_size(parts))


def global_decision(code):
    return None if code is None else int(code >= 3)


def local_decision(codes):
    return int(min(codes) == 0)


def linear_tree(model, values):
    if model is None or any(value is None for value in values):
        return np.nan
    return float(model(arbitrary_matrix(np.asarray([values], dtype=float)), [NO_CONTEXT])["score"][0])


def restricted_path(method, events, deadline, measure, cascade=None):
    counts = [0, 0, 0, 0] if method != METHODS[1] else None
    local = LocalState() if method != METHODS[0] else None
    clock_list = tuple(ms * MS for ms in EARLY_CLOCKS if ms * MS < deadline) if cascade else ()
    clocks = iter(clock_list)
    next_clock = next(clocks, None)
    clock_code = None
    if measure.state:
        measure.online(counts, local)
    for event in events:
        if event.time > deadline:
            break
        while next_clock is not None and event.time > next_clock:
            code = ratio_bin(counts) if clock_code is None else clock_code[0]
            heads = cascade["clocks"][next_clock // MS]
            values = [code] if local.codes is None or heads[1] is None else [code, *local.codes]
            model = heads[len(values) > 1]
            if measure.score(linear_tree, model, values) >= cascade["cut"]:
                return 1, next_clock
            next_clock, clock_code = next(clocks, None), None
        if event.time == next_clock and clock_code is None:
            clock_code = (ratio_bin(counts),)
        if counts is not None and event.time < deadline:
            add_count(counts, event)
        ready = local.add(event) if local is not None else False
        if measure.state:
            measure.online(counts, local, clock_code)
        if ready:
            if cascade:
                same_frame = counts
                if event.time == deadline:
                    same_frame = counts.copy()
                    add_count(same_frame, event)
                if measure.score(linear_tree, cascade["event"], [ratio_bin(same_frame), *local.codes]) >= cascade["cut"]:
                    return 1, event.time
            else:
                result = measure.score(local_decision, local.codes)
                if result or method == METHODS[1]:
                    return result, event.time
    while next_clock is not None:
        code = ratio_bin(counts) if clock_code is None else clock_code[0]
        heads = cascade["clocks"][next_clock // MS]
        values = [code] if local.codes is None or heads[1] is None else [code, *local.codes]
        if measure.score(linear_tree, heads[len(values) > 1], values) >= cascade["cut"]:
            return 1, next_clock
        next_clock, clock_code = next(clocks, None), None
    if counts is None:
        return None, None
    result = measure.score(global_decision, ratio_bin(counts))
    return result, deadline if result is not None else None


def echo_vector(events, wire, edges, clock_ms):
    times = np.asarray([event.time for event in events], dtype=float) / NS
    sizes = np.asarray([wire[event.frame] for event in events]).clip(60, 1499)
    directions = np.asarray([1 - event.direction for event in events])
    columns = []
    for direction in (0, 1):
        mask = directions == direction
        columns.extend((np.histogram(times[mask], 10, (0, clock_ms / 1000))[0],
                        np.histogram(sizes[mask], bins=edges)[0]))
    return np.stack(columns, axis=1).ravel()


def echo_cut(vector, model, edge_cut, terminal):
    probability = float(expit(vector @ model[0] + model[1]))
    if terminal:
        return int(probability >= edge_cut)
    return int(probability > .5) if max(probability, 1 - probability) > edge_cut else None


def echo_path(events, wire, fold, clock_ms, models, cuts, measure):
    final = cuts[fold, clock_ms]
    retained = []
    stream = iter(events)
    pending = next(stream, None)
    for ms in (ms for ms in CLOCKS if ms <= clock_ms):
        while pending is not None and pending.time < ms * MS:
            retained.append(pending)
            pending = next(stream, None)
        if not retained:
            continue
        measure.buffer(retained)
        vector = echo_vector(retained, wire, final["size_bins"], ms)
        terminal = ms == clock_ms
        cut = final["terminal" if terminal else "confidence"]
        result = measure.score(echo_cut, vector, models[fold, ms], cut, terminal)
        if result is not None:
            return result, ms * MS
    return None, None


def grouped_prefix(events, deadline, measure):
    flows = defaultdict(list)
    for event in events:
        if event.time >= deadline:
            break
        flows[event.connection].append(event)
    measure.buffer(flows)
    return flows


def past_vector(flows, wire, flags, columns):
    views = []
    for flow in flows.values():
        packets = []
        for event in flow:
            up, down = "192.0.2.1", "192.0.2.2"
            source, dest = (up, down) if event.direction == 0 else (down, up)
            packets.append(Packet(event.time / NS, source, 1, dest, 1, event.payload,
                                  wire[event.frame], flags[event.frame]))
        features, _ = past_features(packets)
        views.append([features[column] for column in columns])
    return np.mean(views, axis=0)[None, :]


def past_score(vector, model, cut):
    score = float(logit(np.clip(model.predict_proba(vector)[0, 1], 1e-7, 1 - 1e-7)))
    return int(score >= cut)


def etbert_views(events, payloads, deadline, measure):
    flows = defaultdict(list)
    for event in events:
        if event.time >= deadline:
            break
        retained = flows[event.connection]
        if len(retained) < FLOW_PACKETS:
            retained.append(payloads[event.frame])
    measure.buffer(flows)
    padded = np.zeros((len(flows), FLOW_PACKETS, PAYLOAD_BYTES), dtype=np.uint8)
    lengths = np.zeros((len(flows), FLOW_PACKETS, 2), dtype=np.uint8)
    for i, retained in enumerate(flows.values()):
        for j, payload in enumerate(retained):
            padded[i, j, :len(payload)] = np.frombuffer(payload, dtype=np.uint8)
            lengths[i, j, 1] = len(payload)
    return padded, lengths


def etbert_score(vector, model, cut):
    return int(float(model.decision_function(vector)[0]) >= cut)


def elapsed_model_bytes(method, bank, fold, ms):
    if method == CONTROL:
        selected = bank[fold]
        artifacts = [selected["event"], *(x for clock, heads in selected["clocks"].items()
                                         if clock < ms for x in heads)]
        return len(pickle.dumps(artifacts, protocol=5))
    if method == METHODS[4]:
        return sum(weights.nbytes + 8 for (f, clock), (weights, _) in bank.items() if f == fold and clock <= ms)
    if method in METHODS[5:7]:
        return len(pickle.dumps(bank[fold, ms], protocol=5))
    return 0


def rss_bytes():
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")


def method_runner(method, path, bundle):
    if method in METHODS[:3]:
        return (lambda visit, events, ms, measure:
                restricted_path(method, events, ms * MS, measure)), None, 0, None
    if method == CONTROL:
        artifacts = load_pickle(path / "cascade.pkl")
        bank = {}
        for fold, saved in artifacts.items():
            event = predictor(saved["event"]) if saved["event"] else None
            clocks = {ms: tuple(predictor(x) if x else None for x in heads) for ms, heads in saved["clocks"].items()}
            bank[fold] = {ms: dict(event=event, clocks=clocks, cut=value) for ms, value in saved["cuts"].items()}

        def infer(visit, events, ms, measure):
            return restricted_path(method, events, ms * MS, measure, bank[visit["identity"]["fold"]][ms])

        return infer, artifacts, 0, None
    if method == METHODS[4]:
        import json

        bank = {(row["fold"], row["budget_ms"]): (np.asarray(row["coef"]).reshape(-1), row["intercept"])
                for row in read_json(path / "echo-linear.json")}
        frame = pd.read_csv(path / "echo-workpoints.csv", float_precision="round_trip")
        # This workpoint export contains only the archived W4m site split.
        frame = frame.loc[frame.profile.eq("as-frozen")].copy()
        frame["size_bins"] = frame.size_bins.map(json.loads)
        cuts = frame.set_index(["fold", "budget_ms"], verify_integrity=True).to_dict("index")

        def infer(visit, events, ms, measure):
            return echo_path(events, visit["wire"], visit["identity"]["fold"], ms, bank, cuts, measure)

        return infer, bank, 0, None
    key = "nesttor" if method == METHODS[5] else "etbert"
    bank = load_pickle(path / f"{key}.pkl")
    frame = pd.read_csv(path / "native-workpoints.csv", float_precision="round_trip")
    frame = frame.loc[(frame.study == "site") & (frame.source == "W4m-E") & (frame.profile == "as-frozen")
                      & (frame.method == method)]
    cuts = frame.set_index(["fold", "budget_ms"], verify_integrity=True).threshold.to_dict()
    if method == METHODS[5]:
        columns = read_json(bundle / "nesttor/model_closed_PAST-Extended-HGB.json")["features"]

        def infer(visit, events, ms, measure):
            key = (visit["identity"]["fold"], ms)
            flows = grouped_prefix(events, ms * MS, measure)
            vector = past_vector(flows, visit["wire"], visit["flags"], columns)
            return measure.score(past_score, vector, bank[key], cuts[key]), ms * MS

        return infer, bank, 0, None

    import inspect
    import torch
    from paper3_compare_window_encoders import model_encoder

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.manual_seed(SEED)
    embed, checkpoint, _ = model_encoder("etbert", bundle, torch.device("cpu"), 32)
    encoder = inspect.getclosurevars(embed).nonlocals["model"]
    storages = {p.untyped_storage().data_ptr(): p.untyped_storage().nbytes() for p in encoder.state_dict().values()}

    def infer(visit, events, ms, measure):
        key = (visit["identity"]["fold"], ms)
        payloads, lengths = etbert_views(events, visit["payloads"], ms * MS, measure)
        start = perf_counter_ns()
        parts = [embed(None, payloads[i:i + 32], lengths[i:i + 32]) for i in range(0, len(payloads), 32)]
        vector = np.concatenate(parts).mean(axis=0, dtype=np.float64)[None, :]
        measure.encoder_ns += perf_counter_ns() - start
        return measure.score(etbert_score, vector, bank[key], cuts[key]), ms * MS

    return infer, bank, sum(storages.values()), checkpoint


def shared_replay(visit, ms):
    rows = visit["packets"]
    start = rows[0][0].time
    end = start + ms * MS + 1
    return window_payload(takewhile(lambda row: row[0].time < end, rows), start, end)


def event_steps(visit, ms):
    deadline = ms * MS
    for event in visit["windows"]["E"][1]:
        if event.time > deadline:
            break
        yield event


def decision_table(method, previous):
    if method in METHODS[:4]:
        path = previous / "internal/policy-decisions.csv.gz"
    elif method == METHODS[4]:
        path = previous / "echo/decisions.csv.gz"
    else:
        path = previous / "external/decisions.csv.gz"
    table = pd.read_csv(path, float_precision="round_trip", low_memory=False)
    same = table.loc[(table.study == "site") & (table.source == "W4m-E") & (table.target == "W4m")
                     & (table.profile == "as-frozen") & (table.method == method) & table.budget_ms.isin(BUDGET_MS)]
    return same.set_index(["sample_id", "budget_ms"], verify_integrity=True)[["prediction", "tau_ns"]]


def medians(values):
    return dict(feature_ms=median(v[0] for v in values) / 1e6, score_ms=median(v[1] for v in values) / 1e6,
                process_ms=median(v[2] for v in values) / 1e6, encoder_ms=median(v[3] for v in values) / 1e6)


def measure_method(args):
    started = utc_now()
    roster = list(iter_visits(args.sample))
    manifest = read_json(args.sample.with_suffix(".json"))
    if len(roster) != manifest["sampled_visits"]:
        raise ValueError("Benchmark sample differs from the registered draw")
    method = args.method
    extraction = method == METHODS[-1]
    expected = None if extraction else decision_table(method, args.previous)
    gc.collect()
    before = rss_bytes()
    t0 = perf_counter_ns()
    infer, bank, encoder_bytes, checkpoint = (None, None, 0, None) if extraction else method_runner(method, args.models, args.bundle)
    load_ms = (perf_counter_ns() - t0) / 1e6
    gc.collect()
    resident = rss_bytes() - before
    t0 = perf_counter_ns()
    if extraction:
        shared_replay(roster[0], BUDGET_MS[0])
    else:
        infer(roster[0], event_steps(roster[0], BUDGET_MS[0]), BUDGET_MS[0], Measurement())
    first_ms = (perf_counter_ns() - t0) / 1e6
    for visit in roster[1:4]:
        for ms in BUDGET_MS:
            if extraction:
                shared_replay(visit, ms)
            else:
                infer(visit, event_steps(visit, ms), ms, Measurement())
    gc.collect()
    warmed_resident = rss_bytes() - before
    details = []
    for ms in BUDGET_MS:
        for index, visit in enumerate(roster):
            frame = visit["identity"]
            checks = []
            for _ in range(args.repeats):
                clock = Measurement()
                begin = perf_counter_ns()
                if extraction:
                    result = shared_replay(visit, ms)
                else:
                    result = infer(visit, event_steps(visit, ms), ms, clock)
                total = perf_counter_ns() - begin
                checks.append((total - clock.score_ns, clock.score_ns, total, clock.encoder_ns))
            if extraction:
                if result != list(event_steps(visit, ms)):
                    raise ValueError("Common TCP replay does not reproduce the frozen payload events")
                measurement = Measurement()
                trace_call = lambda: shared_replay(visit, ms)
            else:
                pred, wait = result
                ref = expected.loc[(f"W4m/{frame['attempt']}/E", ms)]
                comparison = (None if pd.isna(ref.prediction) else int(ref.prediction),
                              None if pd.isna(ref.tau_ns) else int(ref.tau_ns))
                if (pred, wait) != comparison:
                    raise ValueError(f"{method} decision/clock mismatch at {ms} ms: {(pred, wait)}, {comparison}")
                measurement = Measurement(state=True)
                trace_call = lambda: infer(visit, event_steps(visit, ms), ms, Measurement())
                if method == METHODS[6]:
                    etbert_views(event_steps(visit, ms), visit["payloads"], ms * MS, measurement)
                else:
                    infer(visit, event_steps(visit, ms), ms, measurement)
            # Trace allocations separately from timers and retained-state accounting.
            tracemalloc.start()
            trace_call()
            _, traced_peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            details.append(dict(visit=index, label=frame["condition"], carrier=frame["carrier"], fold=frame["fold"],
                                budget_ms=ms, **medians(checks), online_bytes=measurement.online_bytes,
                                buffer_bytes=measurement.buffer_bytes, traced_peak_bytes=traced_peak))
        print(f"{method} {ms} ms: {len(roster)} visits, decision parity verified", flush=True)
    args.output.mkdir()
    table = pd.DataFrame(details)
    table.to_csv(args.output / "visits.csv", index=False)
    rows = []
    for ms, part in table.groupby("budget_ms"):
        row = {"method": method, "budget_ms": ms, "visits": len(part)}
        for column in ("feature_ms", "score_ms", "process_ms", "encoder_ms", "online_bytes", "buffer_bytes", "traced_peak_bytes"):
            row[f"{column}_p50"], row[f"{column}_p95"] = part[column].quantile([.5, .95])
        row["serial_visits_per_s"] = 1000 / part.process_ms.mean()
        row["median_fold_model_artifact_bytes"] = median(elapsed_model_bytes(method, bank, fold, ms) for fold in range(5))
        row.update(encoder_weight_bytes=encoder_bytes, model_bank_preload_rss_delta_bytes=resident,
                   warmed_worker_rss_delta_bytes=warmed_resident, preload_ms=load_ms, first_visit_ms=first_ms)
        rows.append(row)
    pd.DataFrame(rows).to_csv(args.output / "metrics.csv", index=False)
    write_json(args.output / "receipt.json", dict(status="complete", started_utc=started, finished_utc=utc_now(),
        method=method, sample=str(args.sample), previous=str(args.previous), models=str(args.models), device="CPU",
        platform=platform.platform(), python=platform.python_version(), affinity=sorted(os.sched_getaffinity(0)),
        threadpools=threadpool_info(), repeats=args.repeats, encoder_checkpoint=checkpoint,
        verified=len(table), rss_scope="fresh per-method worker, all five source folds and applicable clocks",
        traced_scope="Python/NumPy allocations excluding native backend activations and preloaded decoded inputs"))


def collect_results(folder, previous):
    timings, details, receipts = [], {}, {}
    for method in METHODS:
        directory = folder / method
        receipts[method] = read_json(directory / "receipt.json")
        if receipts[method]["status"] != "complete":
            raise ValueError("The efficiency cohort has an unfinished method")
        timings.append(pd.read_csv(directory / "metrics.csv"))
        details[method] = pd.read_csv(directory / "visits.csv")
    frame = pd.concat(timings, ignore_index=True)
    shared = details[METHODS[-1]].set_index(["budget_ms", "visit"]).process_ms
    for method in METHODS[:-1]:
        total = details[method].set_index(["budget_ms", "visit"]).process_ms.add(shared)
        for ms, values in total.groupby(level="budget_ms"):
            rows = (frame.method == method) & (frame.budget_ms == ms)
            frame.loc[rows, "with_shared_tcp_replay_ms_p50"] = values.quantile(.5)
            frame.loc[rows, "with_shared_tcp_replay_ms_p95"] = values.quantile(.95)
            frame.loc[rows, "with_shared_tcp_replay_serial_visits_per_s"] = 1000 / values.mean()
    frame.to_csv(folder / "metrics.csv", index=False)
    identities = [visit["identity"] for visit in iter_visits(folder / "sample.pkl")]
    sites, group = np.unique([row["site"] for row in identities], return_inverse=True)
    blocks = [np.flatnonzero(group == i) for i in range(len(sites))]
    draws = np.random.default_rng(SEED).integers(len(sites), size=(2000, len(sites)))
    resamples = [np.concatenate([blocks[i] for i in selected]) for selected in draws]
    joint = details[METHODS[2]].set_index(["budget_ms", "visit"]).process_ms
    contrasts = []
    for method in METHODS[3:-1]:
        baseline = details[method].set_index(["budget_ms", "visit"]).process_ms
        for scope, ratio in (("decoded", baseline / joint), ("with_shared_tcp_replay", (baseline + shared) / (joint + shared))):
            for ms, group in ratio.groupby(level="budget_ms", sort=True):
                values = group.droplevel("budget_ms").sort_index().to_numpy()
                if len(values) != len(identities) or not np.isfinite(values).all():
                    raise ValueError("The runtime contrast lacks pairwise visit support")
                lo, hi = np.quantile([np.median(values[draw]) for draw in resamples], (.025, .975))
                contrasts.append(dict(method=method, reference=METHODS[2], scope=scope, budget_ms=ms,
                                      visits=len(values), sites=len(sites), baseline_to_reference_p50=np.median(values),
                                      ratio_ci_low=lo, ratio_ci_high=hi, draws=len(resamples), seed=SEED))
    pd.DataFrame(contrasts).to_csv(folder / "paired-runtime-ratios.csv", index=False)
    trials = pd.read_csv(previous / "echo/source-binning-trials.csv")
    timing = pd.to_timedelta(trials.duration).dt.total_seconds()
    source = read_json(previous / "echo/receipt.json")
    elapsed = (datetime.fromisoformat(source["finished_utc"]) - datetime.fromisoformat(source["started_utc"])).total_seconds()
    write_json(folder / "receipt.json", dict(status="complete", finished_utc=utc_now(), methods=receipts,
        sites=len(sites), regions=len({row["region"] for row in identities}),
        matched_pairs=len({row["pair"] for row in identities}),
        runtime_ratios="Per-visit median baseline/joint ratio with paired site-cluster bootstrap",
        echo_tpe_archived=dict(trials=len(trials), trial_duration_s_p50=timing.median(),
                               trial_duration_s_p95=timing.quantile(.95), sum_trial_elapsed_s=timing.sum(),
                               archived_run_elapsed_s=elapsed)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sample = sub.add_parser("sample")
    sample.add_argument("source", type=Path)
    sample.add_argument("output", type=Path)
    sample.add_argument("--pairs-per-cell", type=int, default=2)
    recover = sub.add_parser("recover-cascade")
    for name in ("early", "observations", "cuts", "output"):
        recover.add_argument(name, type=Path)
    bench = sub.add_parser("measure")
    bench.add_argument("method", choices=METHODS)
    for name in ("sample", "models", "previous", "bundle", "output"):
        bench.add_argument(name, type=Path)
    bench.add_argument("--repeats", type=int, default=3)
    collect = sub.add_parser("collect")
    collect.add_argument("folder", type=Path)
    collect.add_argument("previous", type=Path)
    args = parser.parse_args()
    if args.command == "sample":
        choose_sample(args.source, args.output, args.pairs_per_cell)
    elif args.command == "recover-cascade":
        recover_cascade(args.early, args.observations, args.cuts, args.output)
    elif args.command == "measure":
        measure_method(args)
    else:
        collect_results(args.folder, args.previous)


if __name__ == "__main__":
    main()
