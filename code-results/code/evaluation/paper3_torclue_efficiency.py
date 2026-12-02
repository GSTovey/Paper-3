"""Profile frozen 5 s W4m classifiers on the same held-out windows."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import pickle
from pathlib import Path
import sys
from time import perf_counter_ns

import numpy as np
import pandas as pd

from paper3_comparison_methods import canonical_comparison, TORCLUE_SOURCE_GROUP, TORCLUE_VARIANT


STATS = {"lr13": ("V0", "logistic"), "lgbm13": ("V0", "lightgbm"), "lgbm27": ("V2+mask", "lightgbm")}
EMBEDDERS = ("etbert", "trafficformer", "yatc", "netmamba")
SEED, REPEATS = 13, 3
CPU_SCOPE = "decoded_events"
GPU_SCOPE = "sanitized_flow_bytes"


# The released encoders run in separate Python environments, including Python 3.9.
def read_json(path):
    return json.loads(path.read_bytes())


def records(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def file_digest(path):
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024*1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, content):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(content, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load_roster(run):
    path = run / "input/windows.jsonl.gz"
    receipt = read_json(run / "input/coverage.json")
    if file_digest(path) != receipt["window_sha256"]:
        raise ValueError("The profiling windows differ from the registered comparison")
    return list(records(path)), receipt


def roles(rows):
    for fold in range(5):
        yield fold, np.asarray([i for i, row in enumerate(rows) if row["phase"] == "E"
                                and row["fold"] not in {fold, (fold+1) % 5}])


def decoded_inputs(root, rows, sample, *, include_wire_fields):
    from paper3_a1_stage_data import NS, cohort, endpoint_packets, guarded, read_packets, window_payload
    if include_wire_fields:
        from paper3_compare_nesttor_windows import frame_sizes

    allowed = {row["attempt_id"]: row for row in cohort(root)}
    decoded, packets = {}, {}
    for i in sample:
        row = rows[i]
        raw = guarded(Path(allowed[row["attempt"]]["raw_directory"]))
        pcap, receipt = (guarded(raw / name) for name in ("client_outer.pcap", "result.json"))
        if file_digest(pcap) != row["sha256"] or file_digest(receipt) != row["capture_receipt_sha256"]:
            raise ValueError("A sampled capture no longer matches its registered window")
        meta = read_json(receipt)
        port = int(meta["capture_filters"]["client_outer"].rsplit(" ", 1)[1])
        outer = endpoint_packets(read_packets(pcap, "tcp"), meta["local_endpoint"], port, meta["proxy_ip"])
        low = outer[0][0].time + round(row["start_s"]*NS)
        high = outer[0][0].time + round(row["usable_end_s"]*NS)
        events = window_payload(outer, low, high)
        if len(events) != row["events"] or sum(e.payload for e in events) != sum(row["counts"][:2]):
            raise ValueError("The profiling window changed its observed event view")
        decoded[i] = events
        if include_wire_fields:
            flags = {packet.frame: packet.flags for packet, _, _ in outer}
            packets[i] = frame_sizes(pcap, {event.frame for event in events}), flags
    return decoded, packets


def artifact_size(artifact):
    return len(json.dumps(artifact, separators=(",", ":"), allow_nan=False).encode())


def statistical_profiles(args, rows, events, cuts):
    from paper3_a1_stage_data import NS
    from paper3_direction_a_features import build_features, design
    from paper3_direction_a_refinement_features import Matrix, assemble, blocks
    from paper3_structure_feasibility import byte_and_timing_features
    from paper3_torclue_local_inference import local_features
    from paper3_unified_recognition import fit_artifact, predictor, select_matrix

    reference, _ = load_roster(args.reference)
    labels = np.asarray([int(row["condition"] == "top") for row in reference])
    parts = blocks(reference, 2)
    for method, (representation, head) in STATS.items():
        fitted, sizes = {}, []
        matrix = assemble(parts, representation)
        for fold, fit in roles(reference):
            artifact = fit_artifact(select_matrix(matrix, fit), [reference[i] for i in fit], labels[fit],
                                    np.ones(len(fit)), head)
            fitted[fold] = predictor(artifact)
            sizes.append(artifact_size(dict(parameters=artifact, threshold=cuts.loc[(method, fold), "threshold"])))

        def encode(i):
            row = dict(transport="tcp", anchor_s=None)
            if representation == "V0":
                row["stats"] = byte_and_timing_features(events[i])["timing"]
                return Matrix(*design([row], "stats", 2)), [row]
            row.update(build_features(events[i], 5*NS, "", "profile"))
            return assemble(blocks([row], 2), representation), [row]

        yield dict(method=method, build=encode, infer=lambda i, payload: fitted[rows[i]["fold"]](*payload)["score"][0],
                   sizes=sizes, model_format="JSON including readout and cutoff")

    chosen = {m["fold"]: m for m in records(args.short / "refinement/models.jsonl.gz")
              if (m["train_group"], m["method"]) == (TORCLUE_SOURCE_GROUP, TORCLUE_VARIANT)}
    fitted = {fold: predictor(model["parameters"]) for fold, model in chosen.items()}
    sizes = [artifact_size({key: model[key] for key in ("parameters", "threshold")}) for model in chosen.values()]
    yield dict(method="torclue", build=lambda i: local_features(events[i], 5*NS, "tcp", "gap_rate"),
               infer=lambda i, payload: fitted[rows[i]["fold"]](*payload)["score"][0], sizes=sizes,
               model_format="JSON including readout and cutoff")


def nesttor_profile(args, rows, events, packets, cuts):
    from scipy.special import logit
    from common import Packet, past_features
    from run_confirmatory_classic_fsnet import hgb
    from run_residual_hgb_probe import balanced_group_weights

    from paper3_a1_stage_data import NS

    source_run = args.short / "W4m-E10-source"
    nest_source, nest_receipt = load_roster(source_run)
    model_path = args.bundle / "nesttor/model_closed_PAST-Extended-HGB.json"
    if file_digest(model_path) != nest_receipt["nesttor_config_sha256"]:
        raise ValueError("The NestTor PAST profile uses different configuration")
    metadata = read_json(model_path)
    nest_matrix = np.load(source_run / "input/nesttor.npy", allow_pickle=False)
    nest_labels = np.asarray([int(row["condition"] == "top") for row in nest_source])
    groups = np.asarray([f"{row['carrier']}:{label}" for row, label in zip(nest_source, nest_labels, strict=True)])
    fitted, sizes = {}, []
    for fold, fit in roles(nest_source):
        estimator = hgb(metadata)
        estimator.fit(nest_matrix[fit], nest_labels[fit], sample_weight=balanced_group_weights(groups[fit]))
        fitted[fold] = estimator
        sizes.append(len(pickle.dumps((estimator, cuts.loc[("nesttor", fold), "threshold"]), protocol=5)))

    def nest_encode(i):
        sizes, flags = packets[i]
        flows = defaultdict(list)
        for event in events[i]:
            source, target = ("192.0.2.1", "192.0.2.2") if event.direction == 0 else ("192.0.2.2", "192.0.2.1")
            flows[event.connection].append(Packet(event.time/NS, source, 1, target, 1, event.payload,
                                                  sizes[event.frame], flags[event.frame]))
        values = [past_features(flow)[0] for flow in flows.values()]
        return np.asarray([[v[name] for name in metadata["features"]] for v in values]).mean(axis=0, keepdims=True)

    return dict(method="nesttor", build=nest_encode,
                infer=lambda i, payload: logit(np.clip(fitted[rows[i]["fold"]].predict_proba(payload)[0, 1], 1e-7, 1-1e-7)),
                sizes=sizes, model_format="pickle including readout and cutoff")


def cpu_profiles(args, rows, sample):
    has_past = args.method == "nesttor"
    events, packets = decoded_inputs(args.root, rows, sample, include_wire_fields=has_past)
    cuts = canonical_comparison(pd.read_csv(args.reference / "results-final/workpoints.csv",
                                           float_precision="round_trip")).set_index(["method", "fold"])
    machine = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                   if line.startswith("model name"))
    profiles = ([nesttor_profile(args, rows, events, packets, cuts)] if has_past
                else statistical_profiles(args, rows, events, cuts))
    for profile in profiles:
        yield dict(**profile, device="CPU", device_name=machine, input_scope=CPU_SCOPE, sync=lambda: None)


def recover_readouts(args, run, rows, expected):
    import sklearn
    from sklearn.linear_model import LogisticRegression

    source, _ = load_roster(args.reference)
    labels = np.asarray([int(row["condition"] == "top") for row in source])
    cuts = canonical_comparison(pd.read_csv(args.reference / "results-final/workpoints.csv",
                                           float_precision="round_trip")).set_index(["method", "fold"])
    folds = np.asarray([row["fold"] for row in rows])
    sample_ids = np.asarray([row["sample_id"] for row in rows])
    bank = {}
    for method in EMBEDDERS:
        sources = np.load(args.reference / "embeddings" / f"{method}.npy", allow_pickle=False)
        targets = np.load(run / "embeddings" / f"{method}.npy", allow_pickle=False)
        bank[method] = {}
        for fold, fit in roles(source):
            learner = LogisticRegression(class_weight="balanced", max_iter=1000, random_state=SEED)
            learner.fit(sources[fit], labels[fit])
            test = folds == fold
            recovered = learner.decision_function(targets[test])
            original = expected.loc[method].loc[sample_ids[test]].to_numpy()
            error = float(np.max(np.abs(recovered-original)))
            if error > 1e-8:
                raise ValueError(f"{method} readout differs from frozen outputs: {error}")
            bank[method][str(fold)] = dict(coef=learner.coef_[0].tolist(), intercept=float(learner.intercept_[0]),
                                           threshold=cuts.loc[(method, fold), "threshold"], max_logit_error=error)
    write_json(args.output, dict(sklearn=sklearn.__version__, methods=bank))


def gpu_profile(args, run, rows):
    import torch

    device = torch.device("cuda:0")
    torch.manual_seed(SEED)
    torch.set_grad_enabled(False)
    method = args.method
    common = dict(method=method, input_scope=GPU_SCOPE, device="GPU", device_name=torch.cuda.get_device_name(device),
                  sync=lambda: torch.cuda.synchronize(device))
    path = run / "input/outer_views.npz"
    if file_digest(path) != read_json(run / "input/coverage.json")["view_sha256"]:
        raise ValueError("The byte view no longer matches the shared 5 s protocol")
    if method == "tfegnn":
        from paper3_compare_tfegnn_cached import FlowGraphs, score
        sys.path.insert(0, str(args.bundle / "tfegnn/upstream"))
        from config import Config
        from model import MixTemporalGNN
        from utils import construct_graph

        config = Config()
        with np.load(path, allow_pickle=False) as archive:
            views = FlowGraphs(archive, config, construct_graph)
        torch.backends.cudnn.allow_tf32 = True
        torch.backends.cuda.matmul.allow_tf32 = True
        models, sizes = {}, []
        for fold in range(5):
            checkpoint = args.reference / "tfegnn" / f"fold-{fold}.pth"
            model = MixTemporalGNN(num_classes=2, embedding_size=config.EMBEDDING_SIZE, h_feats=config.H_FEATS,
                                   dropout=config.DROPOUT, downstream_dropout=config.DOWNSTREAM_DROPOUT).to(device)
            model.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True))
            models[fold] = model.eval()
            sizes.append(checkpoint.stat().st_size)

        def graphs(i):
            views.flow.cache_clear()
            views.packet.cache_clear()
            for index in views.by_window[i]:
                views.flow(int(index))
            return [i]

        return dict(**common, build=graphs, infer=lambda i, ids: score(models[rows[i]["fold"]], views, ids, device)[0],
                    sizes=sizes, model_format="PyTorch state_dict")

    from paper3_compare_window_encoders import model_encoder

    embed, _, _ = model_encoder(method, args.bundle, device, batch_size=32)
    if method == "trafficformer":
        checkpoint = args.bundle / "trafficformer/assets/pre-trained_model.bin"
    else:
        checkpoint = Path(read_json(args.bundle / "torverse/origins.json")["methods"][method]["pretrained_checkpoint"])
    with np.load(path, allow_pickle=False) as archive:
        owner = archive["owner"]
        arrays = tuple(archive[name] for name in ("headers", "payloads", "lengths"))
    cuts = np.searchsorted(owner, np.arange(len(rows)+1))
    readouts = read_json(args.readouts)["methods"][method]
    heads = {int(fold): (np.asarray(head["coef"]), head["intercept"]) for fold, head in readouts.items()}
    sizes = [checkpoint.stat().st_size + artifact_size({k: v for k, v in head.items() if k != "max_logit_error"})
             for head in readouts.values()]

    def batch(i):
        return tuple(array[cuts[i]:cuts[i+1]] for array in arrays)

    def infer(i, tensors):
        with torch.inference_mode():
            pooled = embed(*tensors).astype(np.float64).mean(axis=0)
        weight, offset = heads[rows[i]["fold"]]
        return np.dot(weight, pooled) + offset

    return dict(**common, build=batch, infer=infer, sizes=sizes, model_format="released checkpoint and JSON readout")


def measure_profile(profile, rows, sample, reference):
    method, sync = profile["method"], profile["sync"]
    for i in sample[:3]:
        profile["infer"](i, profile["build"](i))
    timings, score_errors = [], []
    for _ in range(REPEATS):
        for i in sample:
            sync()
            start = perf_counter_ns()
            value = profile["build"](i)
            sync()
            constructed = perf_counter_ns()
            score = profile["infer"](i, value)
            sync()
            end = perf_counter_ns()
            timings.append((constructed-start, end-constructed, end-start))
            score_errors.append(abs(score-reference.loc[(method, rows[i]["sample_id"])]))
    tolerance = 1e-8 if profile["device"] == "CPU" else 5e-3
    if not np.isfinite(score_errors).all() or max(score_errors) > tolerance:
        raise ValueError(f"{method} profiling scores differ from frozen outputs: {max(score_errors)}")
    p50, p95 = np.quantile(np.asarray(timings)/1e6, [.5, .95], axis=0)
    return dict(method=method, device=profile["device"], device_name=profile["device_name"],
                input_scope=profile["input_scope"], input_p50_ms=p50[0], inference_p50_ms=p50[1],
                total_p50_ms=p50[2], total_p95_ms=p95[2], model_bytes=int(np.median(profile["sizes"])),
                model_format=profile["model_format"], windows=len(sample), repeats=REPEATS,
                max_logit_difference=max(score_errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=("cpu", "nesttor", "readouts", *EMBEDDERS, "tfegnn"))
    parser.add_argument("reference", type=Path)
    parser.add_argument("short", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, default=Path("/mnt/data/zcx"))
    parser.add_argument("--readouts", type=Path)
    args = parser.parse_args()
    if args.method in EMBEDDERS and args.readouts is None:
        parser.error("Supply the verified frozen readouts with --readouts")
    started = utc_now()
    run = args.short / "W4m-5s"
    rows, target = load_roster(run)
    scores_path = run / "results-E10/predictions.csv.gz"
    known = canonical_comparison(pd.read_csv(scores_path, float_precision="round_trip"))
    reference = known.set_index(["method", "sample_id"])["score"]
    if args.method == "readouts":
        recover_readouts(args, run, rows, reference)
        return
    rng = np.random.default_rng(SEED)
    sample = [int(i) for phase in ("M", "L") for i in rng.choice(
        [i for i, row in enumerate(rows) if row["phase"] == phase], 32, replace=False)]
    profiles = (cpu_profiles(args, rows, sample) if args.method in {"cpu", "nesttor"}
                else [gpu_profile(args, run, rows)])
    entries = []
    for profile in profiles:
        result = measure_profile(profile, rows, sample, reference)
        entries.append(result)
        print(result["method"], result["total_p50_ms"], flush=True)
    with args.output.open("x", encoding="utf-8") as handle:
        pd.DataFrame(entries).to_csv(handle, index=False)
    write_json(args.output.with_suffix(".json"), dict(
        started_utc=started, finished_utc=utc_now(), status="complete", seed=SEED, sample_indices=sample,
        windows_sha256=target["window_sha256"], scores_sha256=file_digest(scores_path),
        readouts_sha256=file_digest(args.readouts) if args.readouts else None,
        code_sha256=file_digest(Path(__file__)), output_sha256=file_digest(args.output),
        timing_scope="single window, warm model, no PCAP decoding or collection wait; GPU byte views already sanitized",
    ))


if __name__ == "__main__":
    main()
