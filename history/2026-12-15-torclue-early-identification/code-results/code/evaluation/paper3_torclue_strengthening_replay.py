"""Summarize event composition and recording boundaries on existing captures."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import math
import pickle

import numpy as np
import pandas as pd

from paper3_a1_stage_data import cohort, initiator, time_ns, window_payload
from paper3_structure_feasibility import byte_and_timing_features
from paper3_direction_a_refinement_features import Matrix
from paper3_torclue_behavior_units import organize, pairs as units_for_direction
from paper3_torclue_behavioral_mechanism import control_times, pre_path, view_packets
from paper3_torclue_local_observations import bind
from paper3_torclue_strengthening import EARLY, LEGACY_LENGTH, REFINEMENT, WINDOWS, NS, code, decision_metrics, pair_support, records
from paper3_unified_recognition import predictor


GROUPS = ("units", "same_connection_other", "other_connections", "global")
DIRECTIONS = ("up", "down")
TWO = 2
FIVE = 5 * NS


def visits(path):
    with path.open("rb") as stream:
        while True:
            try:
                yield pickle.load(stream)
            except EOFError:
                return


def private_visit(attempt):
    return sha256(attempt.encode()).hexdigest()


def tally(events):
    up = [e.payload for e in events if e.direction == 0]
    down = [e.payload for e in events if e.direction == 1]
    return [sum(up), sum(down), len(up), len(down)]


def direction_fields(events):
    counters = tally(events)
    fields = dict(zip(("up_bytes", "down_bytes", "up_events", "down_events"), counters))
    fields.update({
        f"{d}_mean": counters[j] / counters[j + 2] if counters[j + 2] else np.nan
        for j, d in enumerate(DIRECTIONS)
    })
    if counters[2] and counters[3]:
        fields["logit"] = math.log(fields["up_mean"] / fields["down_mean"])
    else:
        fields["logit"] = np.nan
    return fields


def selected_units(events, expected):
    _, runs = organize(events)
    candidates = [(blocks[0][1].close, key, blocks)
                  for key, connection in runs.items() for direction in range(2)
                  if (blocks := units_for_direction(connection, direction))]
    _, chosen, blocks = min(candidates, key=lambda x: x[0])
    first_two = blocks[:TWO]
    indices = [a.members + b.members for a, b in first_two]
    confirmation = [events[b.close].time for _, b in first_two]
    lengths = [tally([events[i] for i in members]) for members in indices]
    signature = sha256(",".join(str(events[i].frame) for group in indices for i in group).encode()).hexdigest()
    assert signature == expected["event_sha256"] and confirmation[-1] == expected["ready_ns"]
    assert [code(length) for length in lengths] == expected["state"]
    return chosen, first_two, indices, confirmation


def decompose(events, original, anchor, receipt, controls):
    expected = original["unit"]
    chosen, blocks, indices, confirmation = selected_units(events, expected)
    selected = set(i for members in indices for i in members)
    core = [events[i] for members in indices for i in members]
    same = [e for i, e in enumerate(events) if e.connection == chosen and i not in selected]
    other = [e for e in events if e.connection != chosen]
    assert tally(core + same + other) == tally(events)
    assert tally(core) == expected["counts"]
    identity = {k: original[k] for k in ("view", "alignment", "carrier", "fold", "condition")} | dict(
        visit=private_visit(original["attempt"]))
    group_rows = [identity | dict(group=name) | direction_fields(values)
                  for name, values in zip(GROUPS, (core, same, other, events))]
    unit_rows = []
    for j, (members, (a, b), closing) in enumerate(zip(indices, blocks, confirmation), 1):
        elements = [events[i] for i in members]
        stats = direction_fields(elements)
        onset = elements[0].time
        activity = {kind: sum(anchor + onset <= t <= anchor + closing for t in times)
                    for kind, times in controls.items()}
        phases = receipt["phases"]
        unit_rows.append(identity | stats | dict(
            unit=j, bin=expected["state"][j-1], start_s=onset/NS,
            confirmed_s=closing/NS, duration_s=(closing-onset)/NS,
            first_run_direction=a.direction, first_run_events=len(a.members), second_run_events=len(b.members),
            confirmation_before_bootstrap=bool(phases.get("tor_bootstrapped") and
                                              anchor+closing < time_ns(phases["tor_bootstrapped"])),
            confirmation_before_request=bool(anchor+closing < time_ns(phases["request_started"])),
            control_logged=bool(controls)) | {f"control_{k}": v for k,v in activity.items()})
    return unit_rows, group_rows


def local_components(runs, workspace, out, workers):
    early = runs / EARLY / "replay-W4m"
    archive = pair_support(records(early/"views.jsonl.gz"))
    expected = defaultdict(dict)
    for row in archive:
        if row["view"] in ("pre", "client_outer"):
            expected[row["attempt"]][row["alignment"], row["view"]] = row
    source = {row["attempt_id"]: row for row in cohort(workspace) if row["attempt_id"] in expected}
    assert len(source) == len(expected) == 474

    def reconcile(item):
        identity = item["identity"]
        attempt = identity["attempt"]
        raw = Path(source[attempt]["raw_directory"])
        receipt_bytes = (raw/"result.json").read_bytes()
        assert sha256(receipt_bytes).hexdigest() == identity["capture_receipt_sha256"]
        receipt = json.loads(receipt_bytes)
        pre = pre_path(view_packets(raw, receipt, "pre"), receipt)
        begin = {"E": item["packets"][0][0].time, "AP0": time_ns(receipt["phases"]["request_started"])}
        logs = control_times(raw) if identity["condition"] == "top" and (raw/"tor-control.jsonl").is_file() else {}
        result = ([], [])
        for origin, start in begin.items():
            span, outer = item["windows"]["AP" if origin == "AP0" else "E"]
            assert span >= FIVE, (attempt, origin, span)
            for view, subset in (("pre", window_payload(pre, start, start+FIVE)),
                                 ("client_outer", [e for e in outer if e.time < FIVE])):
                units, groups = decompose(subset, expected[attempt][origin, view], start, receipt, logs)
                result[0].extend(units)
                result[1].extend(groups)
        return result

    filt = (row for row in visits(runs / REFINEMENT / "w4m.pkl") if row["identity"]["attempt"] in expected)
    all_units, all_groups = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, result in enumerate(pool.map(reconcile, filt), 1):
            all_units.extend(result[0])
            all_groups.extend(result[1])
            if index % 100 == 0:
                print(f"Verified composition on {index}/474 visits.", flush=True)
    units, groups = pd.DataFrame(all_units), pd.DataFrame(all_groups)
    assert len(units) == 474*2*2*2 and len(groups) == 474*2*2*4
    units.to_csv(out/"local-unit-components.csv.gz", index=False)
    groups.to_csv(out/"global-support-components.csv.gz", index=False)

    # The lower continuous share breaks a bin tie only for decomposition.
    keys = ["visit", "condition", "carrier", "view", "alignment"]
    focus = units.sort_values(["bin","logit","unit"]).drop_duplicates(keys).copy()
    ties = units.groupby(keys).bin.nunique().eq(1).rename("tied_bin")
    focus = focus.join(ties, on=keys)
    grouped = ["view", "alignment", "condition"]
    focus.groupby(grouped + ["carrier","unit","tied_bin"]).size().rename("count").reset_index().to_csv(
        out/"local-minimum-unit.csv",index=False)

    names = ["up_mean","down_mean","up_bytes","down_bytes","up_events","down_events","logit","duration_s","confirmed_s"]
    result = []
    for keys_, sub in focus.groupby(grouped):
        summary = dict(zip(grouped, keys_)) | dict(n=len(sub))
        for name in names:
            for q in (.25,.5,.75):
                summary[f"{name}_p{int(q*100)}"] = sub[name].quantile(q)
        result.append(summary)
    pd.DataFrame(result).to_csv(out/"local-minimum-components.csv", index=False)

    names = ["up_bytes","down_bytes","up_events","down_events","logit"]
    per_visit = focus.pivot(index=["visit","view","condition"], columns="alignment", values=names)
    shifts = {}
    for name in names:
        before, after = per_visit[name]["E"], per_visit[name]["AP0"]
        shifts[name] = after-before if name == "logit" else np.log(after)-np.log(before)
    deltas = pd.DataFrame(shifts).reset_index()
    assert np.allclose(deltas.logit,deltas.up_bytes-deltas.down_bytes-deltas.up_events+deltas.down_events)
    deltas.groupby(["view","condition"])[names].agg(["mean","median"]).to_csv(out/"local-logit-decomposition.csv")
    global_moments = groups.groupby(grouped+["group"]).agg(
        n=("visit","size"), n_bidirectional=("logit","count"), median_up_mean=("up_mean","median"),
        median_down_mean=("down_mean","median"), median_logit=("logit","median"),
        all_up_events=("up_events","sum"), all_down_events=("down_events","sum"),
    )
    global_moments.to_csv(out/"global-mixture-summary.csv")
    groups.pivot(index=keys, columns="group", values="logit").reset_index().assign(
        move=lambda f: f["global"]-f["units"],
        global_high_local_low=lambda f: (f["global"] >= math.log(.6)) & (f["units"] < math.log(.6)),
    ).groupby(grouped).agg(count=("visit","size"), median_logit_move=("move","median"),
                             opposite=("global_high_local_low","sum")).to_csv(out/"global-mixture-changes.csv")
    log_cols = [c for c in units if c.startswith("control_") and c!="control_logged"]
    focus.groupby(grouped)[log_cols+["control_logged","confirmation_before_bootstrap","confirmation_before_request"]].sum().to_csv(
        out/"local-clock-associations.csv")


def length_summary(events):
    output = direction_fields(events)
    log_sizes = [np.asarray([math.log1p(e.payload) for e in events if e.direction == j]) for j in range(2)]
    for j, d in enumerate(DIRECTIONS):
        seq = log_sizes[j]
        output[f"{d}_logmean"] = np.mean(seq) if len(seq) else np.nan
        output[f"{d}_logstd"] = np.std(seq) if len(seq) else np.nan
        output[f"{d}_raw_p50"] = np.expm1(np.median(seq)) if len(seq) else np.nan
        previous = {}
        gaps = []
        for e in events:
            if e.direction == j:
                if e.connection in previous:
                    gaps.append((e.time-previous[e.connection])/1e6)
                previous[e.connection] = e.time
        output[f"{d}_gap_p50_ms"] = np.median(gaps) if gaps else np.nan
    return output


def length_changes(runs, out):
    legacy = runs / LEGACY_LENGTH / "stability"
    data = pd.read_csv(legacy/"predictions.csv.gz",float_precision="round_trip")
    data = data[(data.method=="F3")&(data.family=="observation")&(data.train_condition=="W4m")&
                (data.target_condition=="W4m")&(data.phase=="L")]
    shared = data.groupby("attempt").budget_s.nunique().loc[lambda s:s.eq(5)].index
    stable = data[data.attempt.isin(shared)].groupby("attempt").connections.nunique().loc[lambda s:s.eq(1)].index
    assert (len(shared),len(stable)) == (646,409)
    paired = data[data.attempt.isin(stable) & data.budget_s.isin((5,10))].set_index(["attempt","budget_s"])
    # The archived observation predictions reuse the minimal W4m fits.
    models = {r["fold"]: r for r in records(legacy.parent/"minimal/models.jsonl.gz") if r["method"]=="F3"}
    assert len(models)==5
    scorers = {k: predictor(r["parameters"]) for k,r in models.items()}
    composition, transitions, substitutions = [], [], []
    for visit in visits(runs / REFINEMENT / "w4m.pkl"):
        identity = visit["identity"]
        attempt = identity["attempt"]
        if attempt not in stable:
            continue
        _, events = visit["windows"]["L"]
        a,b = (paired.loc[(attempt,t)] for t in (5,10))
        first, combined = ([e for e in events if e.time < int(round(r.duration_s*NS))] for r in (a,b))
        second = combined[len(first):]
        assert combined[:len(first)]==first
        for segment, ref in ((first,a),(combined,b)):
            assert tally(segment)==[ref.up_bytes,ref.down_bytes,ref.up_events,ref.down_events]
        ident = dict(visit=private_visit(attempt), label=a.label, fold=a.fold, carrier=a.carrier)
        connection_identity = {e.connection for e in first}=={e.connection for e in combined}
        assert len({e.connection for e in first})==a.connections and len({e.connection for e in combined})==b.connections
        s1,s2,full = [length_summary(items) for items in (first,second,combined)]
        for d in DIRECTIONS:
            n1,n2 = s1[f"{d}_events"],s2[f"{d}_events"]
            if n1 and n2:
                p = n1/(n1+n2)
                m1,m2 = s1[f"{d}_logmean"],s2[f"{d}_logmean"]
                v1,v2 = s1[f"{d}_logstd"]**2,s2[f"{d}_logstd"]**2
                assert np.isclose(full[f"{d}_logmean"], p*m1+(1-p)*m2)
                assert np.isclose(full[f"{d}_logstd"]**2,p*v1+(1-p)*v2+p*(1-p)*(m1-m2)**2)
                full[f"{d}_between_var"] = p*(1-p)*(m1-m2)**2
                full[f"{d}_within_added_var"] = (1-p)*(v2-v1)
            full[f"{d}_added_share"] = n2/(n1+n2) if n1+n2 else np.nan
        for part, measure in zip(("first5","added5","combined10"),(s1,s2,full)):
            composition.append(ident | measure | dict(part=part, same_connections=connection_identity))
        r = models[a.fold]
        group = tuple(r["parameters"]["groups"])
        x0,x1 = (byte_and_timing_features(value)["timing"][5:9] for value in (first,combined))
        mean_only, std_only = x0.copy(),x0.copy()
        mean_only[::2],std_only[1::2] = x1[::2],x1[1::2]
        x = np.stack((x0,x1,mean_only,std_only))
        scores = scorers[a.fold](Matrix(x,np.ones_like(x,dtype=bool),group),
                                [dict(transport="tcp",anchor_s=0)]*len(x))["score"]
        assert np.allclose(scores[:2],[a.score,b.score],rtol=0,atol=1e-9),(attempt,scores[:2],a.score,b.score)
        assert np.isclose(a.threshold,r["threshold"]) and np.isclose(b.threshold,r["threshold"])
        pred0,pred1 = int(a.prediction),int(b.prediction)
        transitions.append(ident | dict(same_connections=connection_identity, score5=a.score-a.threshold,
                                        score10=b.score-b.threshold, correct5=pred0==a.label,correct10=pred1==b.label))
        for name, score in zip(("original5","complete10","mean-change","spread-change"),scores):
            substitutions.append(ident | dict(change=name,prediction=int(score>=a.threshold),score=score))
    moments = pd.DataFrame(composition)
    decisions = pd.DataFrame(transitions)
    assert len(decisions)==409
    moments.to_csv(out/"length-visit-components.csv.gz",index=False)
    variance_fields = [f"{direction}_{term}" for direction in DIRECTIONS
                       for term in ("added_share", "between_var", "within_added_var")]
    moments[moments.part.eq("combined10")].groupby("label")[variance_fields].agg(
        ["count", "median", "mean"]).to_csv(out/"length-variance-components.csv")
    decisions.to_csv(out/"length-score-transitions.csv",index=False)
    decisions.groupby(["label","same_connections","correct5","correct10"]).size().rename("count").reset_index().to_csv(
        out/"length-transition-counts.csv",index=False)
    summary = [dict(change=name) | decision_metrics(part) for name,part in pd.DataFrame(substitutions).groupby("change")]
    pd.DataFrame(summary).to_csv(out/"length-frozen-sensitivity.csv",index=False)
    fields = [f"{d}_{v}" for d in DIRECTIONS for v in ("logmean","logstd","events","raw_p50","gap_p50_ms")]
    moments.groupby(["part","label"])[fields].median().reset_index().to_csv(out/"length-feature-summary.csv",index=False)
    spans = moments.pivot(index=["visit","label"],columns="part",values=fields)
    changes = {k:spans[k]["combined10"]-spans[k]["first5"] for k in fields if "log" in k}
    pd.DataFrame(changes).groupby(level="label").quantile([.25,.5,.75]).to_csv(out/"length-feature-shifts.csv")


def echo_windows(runs, out):
    """Check the inputs and report the archived ECHO operating policy separately."""
    ref = runs / REFINEMENT
    rows = records(runs / WINDOWS / "input/windows.jsonl.gz")
    registered = {(r["attempt"],r["phase"]):r for r in rows}
    parity = []
    for visit in visits(ref/"w4m.pkl"):
        attempt = visit["identity"]["attempt"]
        for phase in ("E","M","L"):
            row = registered[attempt,phase]
            span, events = visit["windows"][phase]
            replay = [e for e in events if e.time < 10*NS]
            parity.append(dict(phase=phase, attempt=attempt, complete=span>=10*NS,
                               counts_agree=tally(replay)==row["counts"][:4],
                               connections_agree=len({e.connection for e in replay})==row["counts"][4]))
    frame = pd.DataFrame(parity)
    frame.groupby("phase").agg(windows=("attempt","size"), full_windows=("complete","sum"),
                                counts_agree=("counts_agree","sum"),
                                connections_agree=("connections_agree","sum")).to_csv(
                                    out/"echo-window-parity.csv")
    predictions = pd.read_csv(ref / "mechanism/w4m-decisions.csv.gz", float_precision="round_trip", low_memory=False)
    echo = predictions[(predictions.method=="ECHO-dist-LR")&(predictions.profile=="as-frozen")&
                       (predictions.budget_ms==10000)&predictions.position.isin(("E","M","L"))]
    assert len(echo)==len(registered)
    for r in echo.itertuples():
        other = registered[r.attempt,r.position]
        assert (r.fold,r.site,r.pair,r.carrier,r.label)==(
            other["fold"],other["site"],other["pair"],other["carrier"],int(other["condition"]=="top"))
    settings = pd.read_csv(ref/"frozen-models/echo-workpoints.csv", float_precision="round_trip")
    source = settings[(settings.budget_ms==10000)&(settings.profile=="as-frozen")]
    assert len(source)==5 and np.allclose(source.terminal,.5,rtol=0,atol=2e-16)
    echo = echo.merge(source[["fold","terminal"]], on="fold", validate="many_to_one")
    results = []
    for phase, group in echo.groupby("position"):
        terminal = group.assign(prediction=np.where(
            group.score.notna(),group.score.ge(group.terminal).astype(int),np.nan))
        for policy, scored in (("default-early-exit",group),("default-terminal",terminal)):
            results.append(dict(phase=phase, policy=policy) | decision_metrics(scored))
    pd.DataFrame(results).to_csv(out/"echo-window-policies.csv",index=False)


def termination_packets(runs, out, workers):
    receipt = runs / EARLY / "replay-W1/receipt.json"
    values = json.loads(receipt.read_text())["argv"]
    raw_root, allowlist = Path(values["root"]),Path(values["w1"])
    source = {row["attempt"]:row for row in records(allowlist) if "/W1/" in row["cell"]}
    roster = [row for row in records(receipt.with_name("early.jsonl.gz")) if row["anchor_valid"] and
              (row["horizon_ns"] < FIVE or row["fixed"]["5000"]["code"] is None)]

    def observe(row):
        _, metadata, frames, _, identity = bind(raw_root,"W1",source[row["attempt"]],None,None,None)
        assert all(identity[key]==row[key] for key in ("sha256","capture_receipt_sha256","site","condition","pair"))
        anchor = frames[0][0].time
        phases = metadata["phases"]
        end = min(time_ns(phases["teardown_started"]),time_ns(phases["captures_stopped"]))
        assert end-anchor == row["horizon_ns"] and initiator(frames[0][0],frames[0][1])
        seen = [(p,d) for p,d,_ in frames if p.time < end]
        identified = {p.stream for p,d in seen if p.size or initiator(p,d)}
        fin, resets = defaultdict(set),set()
        for p,d in seen:
            if p.flags & 1:
                fin[p.stream].add(d)
            if p.flags & 4:
                resets.add(p.stream)
        closed = {key for key in identified if fin[key]=={0,1}}
        latest_event = window_payload(frames,anchor,end)
        assert code(tally(latest_event))==row["fixed"]["5000"]["code"] or row["horizon_ns"]>=FIVE
        return dict(visit=private_visit(row["attempt"]),label=identity["condition"],carrier=identity["carrier"],
                    record_end_s=(end-anchor)/NS,last_frame_s=(seen[-1][0].time-anchor)/NS,
                    last_payload_s=latest_event[-1].time/NS if latest_event else np.nan,
                    request_end_s=(time_ns(phases["request_finished"])-anchor)/NS,
                    connections=len(identified), both_fin=len(closed), reset_connections=len(resets&identified),
                    without_two_fins=len(identified-closed), archive_candidate=bool(row.get("terminal_candidate")),
                    verified_natural=row["frozen_natural_ns"] is not None, has_both_directions=code(tally(latest_event)) is not None)

    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n,row in enumerate(pool.map(observe,roster),1):
            rows.append(row)
            if n % 150 == 0:
                print(f"Verified packet boundaries on {n}/{len(roster)} pending W1 visits.",flush=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(out/"w1-pending-packet-boundaries.csv.gz",index=False)
    frame.assign(all_two_fins=lambda x:x.connections.eq(x.both_fin),
                 some_reset=lambda x:x.reset_connections.gt(0)).groupby(
        ["label","all_two_fins","some_reset","verified_natural","has_both_directions"]).size().rename("n").reset_index().to_csv(
            out/"w1-pending-close-summary.csv",index=False)
    fields = ["record_end_s","last_payload_s","last_frame_s","request_end_s","connections","both_fin","without_two_fins"]
    frame.groupby("label")[fields].median().reset_index().to_csv(out/"w1-pending-clock-medians.csv",index=False)


def full_endpoints(runs, out, workers):
    """Measure the literal offline endpoint for every accepted W1 visit."""
    folder = runs / EARLY / "replay-W1"
    values = json.loads((folder/"receipt.json").read_text())["argv"]
    raw_root = Path(values["root"])
    source = {row["attempt"]:row for row in records(Path(values["w1"])) if "/W1/" in row["cell"]}
    roster = [row for row in records(folder/"early.jsonl.gz") if row["anchor_valid"]]
    assert len(roster)==2521

    def score(row):
        horizon = row["horizon_ns"]
        early = row["fixed"]["10000"]
        counts = early["counts"]
        if horizon > 10*NS:
            _, metadata, frames, _, identity = bind(raw_root,"W1",source[row["attempt"]],None,None,None)
            assert all(identity[k]==row[k] for k in ("sha256","capture_receipt_sha256","site","condition","pair"))
            anchor = frames[0][0].time
            phases = metadata["phases"]
            end = min(time_ns(phases[k]) for k in ("teardown_started","captures_stopped"))
            assert end-anchor==horizon
            events = window_payload(frames,anchor,end)
            assert tally([e for e in events if e.time<10*NS])==counts
            counts = tally(events)
        else:
            assert early["span_ns"]==horizon
        z = code(counts)
        prior = row["fixed"]["5000"]["code"]
        return dict(label=int(row["condition"]=="top"),fold=row["fold"],score=z,
                    prediction=int(z>=3) if z is not None else None,time_s=horizon/NS,
                    prior_decision=int(prior>=3) if horizon>=FIVE and prior is not None else None)

    short = [row for row in roster if row["horizon_ns"]<=10*NS]
    long = [row for row in roster if row["horizon_ns"]>10*NS]
    result = [score(row) for row in short]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n,row in enumerate(pool.map(score,long),1):
            result.append(row)
            if n % 150==0:
                print(f"Replayed {n}/{len(long)} existing captures beyond the cached ten seconds.",flush=True)
    frame = pd.DataFrame(result)
    overall = decision_metrics(frame)
    for label in (0,1):
        mask = frame.label.eq(label)&frame.prediction.eq(label)
        overall[f"correct_time_p50_{label}"] = frame.loc[mask,"time_s"].median()
    overall["replayed_beyond_cached"] = len(long)
    pd.DataFrame([overall]).to_csv(out/"w1-literal-record-end.csv",index=False)
    for method in ("prediction","prior_decision"):
        frame[method] = np.where(frame[method].isna(),"unresolved",
                                 np.where(frame[method].eq(frame.label),"correct","error"))
    frame.groupby(["label","prior_decision","prediction"]).size().rename("n").reset_index().to_csv(
        out/"w1-literal-record-transitions.csv",index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("components","length","ending","echo","literal-endpoints"))
    parser.add_argument("runs",type=Path)
    parser.add_argument("workspace",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    if args.mode=="components":
        local_components(args.runs,args.workspace,args.output,args.workers)
    elif args.mode=="length":
        length_changes(args.runs,args.output)
    elif args.mode=="echo":
        echo_windows(args.runs,args.output)
    elif args.mode=="literal-endpoints":
        full_endpoints(args.runs,args.output,args.workers)
    else:
        termination_packets(args.runs,args.output,args.workers)


if __name__ == "__main__":
    main()
