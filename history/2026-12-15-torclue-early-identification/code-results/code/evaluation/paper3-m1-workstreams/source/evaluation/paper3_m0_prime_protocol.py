"""Generate the pre-specified M0-prime matrix and shared evaluation cohorts."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib

import numpy as np


DEVELOPMENT = ("W1", "W2", "W4")
ARMS = ("w1_only", "m0_prime_full", "m0_prime_matched")
WRAPPERS = ("anytls", "hysteria1", "hysteria2", "shadowtls3", "ss",
            "trojan", "tuic", "vless", "vless-reality", "vmess")
LABELS = {"pure", "top"}
MATCH_SEED = 42
FIXED_EVENTS = 16


@dataclass(frozen=True)
class Context:
    direction: str
    fold: int
    axis: str
    heldout: str = ""

    @property
    def name(self):
        return "-".join(filter(None, (self.axis, self.heldout, self.direction, f"f{self.fold}")))

    @property
    def arms(self):
        if self.axis == "w4_transfer":
            return ("transfer_source",)
        if self.axis == "load" and self.heldout == "W1":
            return ("m0_prime_full",)
        return ARMS


def matrix():
    for axis, values in (("site", ("",)), ("load", DEVELOPMENT), ("carrier", WRAPPERS)):
        for heldout in values:
            for fold in range(5):
                for direction in ("up", "down"):
                    yield Context(direction, fold, axis, heldout)
    for variant in ("multi_site", "ny_fixed"):
        for direction in ("up", "down"):
            yield Context(direction, 0, "w4_transfer", variant)


def stable_fold(identity):
    return int(hashlib.sha256(identity.encode()).hexdigest(), 16) % 5


def split_membership(context, row):
    workload, fold = row["workload_type"], row["site_fold"]
    fixed = row["target_stratum"] == "fixed"
    if context.axis == "w4_transfer":
        if workload != "W4":
            return None
        if row["workload_variant"] != context.heldout:
            return "test:w4_target_migration"
        if fixed:
            fold = stable_fold(row["pair_key"] or row["task_uid"])
        return "cal" if fold == 0 else "train"
    if workload not in DEVELOPMENT:
        return "test:pressure" if context.axis == "site" else None
    if context.axis == "load" and workload == context.heldout:
        if fold == context.fold:
            return "test:heldout_load_fixed" if fixed else "test:heldout_load"
        return None
    if context.axis == "carrier" and row["wrapper"] == context.heldout:
        if fixed:
            return "test:heldout_carrier_fixed" if fold == context.fold else None
        if fold == context.fold:
            return "test:heldout_carrier_and_site"
        if fold != (context.fold + 1) % 5:
            return "test:heldout_carrier_other_site_folds"
        return None
    if fold == context.fold:
        if context.axis in {"carrier", "site"}:
            return "test:fixed_target" if fixed else "test:heldout_site"
        return None
    return "cal" if fold == (context.fold + 1) % 5 else "train"


def matched_subset(reference, available, flows):
    def key(index):
        row = flows[index]
        return row["wrapper"], row["condition"]

    reference_counts = Counter(key(index) for index in reference)
    pools = defaultdict(lambda: defaultdict(list))
    for index in available:
        pools[key(index)][flows[index]["workload_type"]].append(index)
    rng = np.random.default_rng(MATCH_SEED)
    selected = []
    missing = []
    for group, target in sorted(reference_counts.items()):
        choices = sorted(pools[group].items())
        total = sum(len(indices) for _, indices in choices)
        if total < target:
            missing.append([*group, target, total])
            target = total
        if not total:
            continue
        exact = [target * len(indices) / total for _, indices in choices]
        quotas = [int(value) for value in exact]
        ranked = sorted(range(len(choices)), key=lambda position: (-(exact[position] - quotas[position]), position))
        for position in ranked[:target - sum(quotas)]:
            quotas[position] += 1
        for (_, indices), quota in zip(choices, quotas):
            selected.extend(rng.choice(indices, size=quota, replace=False).tolist())
    return sorted(selected), missing


def split(context, tasks, flows, lengths):
    membership = {uid: split_membership(context, task) for uid, task in tasks.items()}
    shared_eval = defaultdict(list)
    for uid, role in membership.items():
        if role and role.startswith("test:"):
            shared_eval[role.split(":", 1)[1]].append(uid)
    fit, calibration, w1_fit, w1_cal = [], [], [], []
    for index in np.flatnonzero(lengths > 0).tolist():
        row = flows[index]
        role = membership[row["attempt_uid"]]
        if role == "train":
            fit.append(index)
            if row["workload_type"] == "W1":
                w1_fit.append(index)
        if role == "cal":
            calibration.append(index)
            if row["workload_type"] == "W1":
                w1_cal.append(index)
    plans = {}
    for arm in context.arms:
        missing = []
        if arm == "w1_only":
            train, cal = w1_fit, w1_cal
        elif arm == "m0_prime_matched":
            train, missing = matched_subset(w1_fit, fit, flows)
            cal = w1_cal
        else:
            train, cal = fit, w1_cal or calibration
        if {flows[index]["condition"] for index in train} != LABELS:
            raise ValueError(f"{context.name}/{arm} lacks two training classes")
        if {flows[index]["condition"] for index in cal} != LABELS:
            raise ValueError(f"{context.name}/{arm} lacks two calibration classes")
        plans[arm] = (train, cal, calibration if arm == "m0_prime_full" else cal, missing)
    fit_uids = {flows[index]["attempt_uid"] for index in fit}
    cal_uids = {flows[index]["attempt_uid"] for index in calibration}
    target_uids = {uid for identifiers in shared_eval.values() for uid in identifiers}

    def identities(identifiers, field):
        return {tasks[uid][field] for uid in identifiers if tasks[uid].get(field)}

    for first, second in ((fit_uids, cal_uids), (fit_uids, target_uids), (cal_uids, target_uids)):
        for key in ("attempt_id", "raw_directory", "pair_key", "session_id_steady"):
            if identities(first, key) & identities(second, key):
                raise ValueError(f"{context.name} has a shared {key} across splits")
    if not shared_eval:
        raise ValueError(f"{context.name} has no test cohort")
    return plans, dict(shared_eval)
