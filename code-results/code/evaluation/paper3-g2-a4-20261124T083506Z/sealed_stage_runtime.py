"""Crash recovery with immutable attempts and an atomic, live-process claim."""

import hashlib
import json
import os
from pathlib import Path
import socket
import uuid


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def process_start(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (FileNotFoundError, ProcessLookupError):
        return None


def owner_alive(owner):
    if owner["hostname"] != socket.gethostname():
        raise ValueError("Opening owner belongs to another host")
    current = process_start(owner["pid"])
    return current is not None and current == owner["process_start"]


def claim_owner(out, identity, resume_reason):
    out = Path(out)
    claims = sorted(out.glob("owner_claim_*.json"))
    if claims:
        latest = load(claims[-1])
        if any(latest[key] != value for key, value in identity.items()):
            raise ValueError("Opening claim hashes differ")
        if owner_alive(latest):
            raise ValueError("The previous opening process is still alive")
        if not resume_reason:
            raise ValueError("A crashed owner requires a recorded resume reason")
    generation = len(claims) + 1
    owner = dict(identity, hostname=socket.gethostname(), pid=os.getpid(),
                 process_start=process_start(os.getpid()), resume_reason=resume_reason,
                 generation=generation)
    prepared = out / ("owner_prepared_" + uuid.uuid4().hex + ".json")
    save_new(prepared, owner)
    # Linking a fully written record makes concurrent claims atomic. All records
    # remain present, including failed preparations and dead owners.
    try:
        os.link(prepared, out / f"owner_claim_{generation:06d}.json")
    except FileExistsError as exc:
        raise ValueError("Another process claimed this opening") from exc
    return owner


def validate_stage(workspace, stage):
    workspace = Path(workspace)
    receipt = workspace / f"stage_{stage}.json"
    for name, expected in load(receipt)["outputs_sha256"].items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Unsafe stage output path")
        if digest(workspace / relative) != expected:
            raise ValueError(f"Stage output hash mismatch: {name}")
    return receipt


def publish_stage(out, workspace, stage):
    out, workspace = Path(out), Path(workspace)
    receipt = validate_stage(workspace, stage)
    pending = out / f"stage_{stage}.pending.json"
    if not pending.exists():
        extra_names = ("extraction_regression.json",) if stage == 3 else ("regression.json",) if stage == 5 else ()
        extras = {name: digest(workspace / name) for name in extra_names if (workspace / name).is_file()}
        record = workspace / "publish_prepared.json"
        save_new(record, dict(workspace=str(workspace.resolve()), receipt_sha256=digest(receipt),
                              stage=stage, extra_sha256=extras))
        os.link(record, pending)
    prepared = load(pending)
    if prepared["workspace"] != str(workspace.resolve()) or prepared["receipt_sha256"] != digest(receipt):
        raise ValueError("Pending stage identity differs")
    names = {Path(name).parts[0] for name in load(receipt)["outputs_sha256"]}
    for name, expected in prepared["extra_sha256"].items():
        if digest(workspace / name) != expected:
            raise ValueError("Supplementary stage output hash differs")
        names.add(name)
    for name in sorted(names):
        target, source = out / name, workspace / name
        if not target.exists():
            target.symlink_to(source.resolve(), target_is_directory=source.is_dir())
        elif source.is_file() and digest(target) != digest(source):
            raise ValueError(f"Existing output differs: {name}")
    # Publishing the completion receipt last keeps a mid-commit crash resumable.
    completed = out / f"stage_{stage}.json"
    if not completed.exists():
        os.link(receipt, completed)
    if digest(completed) != digest(receipt):
        raise ValueError("Published stage receipt differs")
    validate_stage(out, stage)


def execute_stage(out, stage, action):
    out = Path(out)
    if (out / f"stage_{stage}.json").exists():
        validate_stage(out, stage)
        return
    pending = out / f"stage_{stage}.pending.json"
    if pending.exists():
        publish_stage(out, Path(load(pending)["workspace"]), stage)
        return
    workspace = out / ".stage-workspaces" / f"stage-{stage}" / uuid.uuid4().hex
    workspace.mkdir(parents=True)
    inputs = ("extracted",) if stage == 4 else ("sealed_metrics.jsonl",) if stage == 5 else ()
    for name in inputs:
        (workspace / name).symlink_to((out / name).resolve(), target_is_directory=(out / name).is_dir())
    action(workspace)
    publish_stage(out, workspace, stage)
