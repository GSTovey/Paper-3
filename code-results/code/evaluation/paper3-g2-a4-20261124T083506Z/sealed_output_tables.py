"""Preregistered site, conditional-request, and carrier-exposure output tables."""

from collections import defaultdict
from pathlib import Path

import numpy as np

from run_m0_prime import score_metrics
from run_m1_protocol import write_csv


def cluster_record(record):
    """W6 uses sessions; W7 and confirmation W1 use registered sites."""
    row = dict(record)
    if row["workload_type"] == "W6":
        row["workload_type"] = "C4"
        row["session_id_steady"] = (row.get("session_id_steady") or row.get("session_id")
                                    or row["task_uid"])
    elif row["workload_type"] in {"W1", "W7"}:
        row["target_stratum"] = "public"
    return row


class OutputTables:
    def __init__(self, tasks, flows):
        self.tasks, self.flows = tasks, flows
        self.groups = defaultdict(list)
        for index, flow in enumerate(flows):
            self.groups[flow["attempt_uid"]].append(index)
        self.site, self.conditional, self.confirmation, self.development = [], [], [], []

    def records(self, task_ids, scores, threshold, metadata):
        tasks = [self.tasks[uid] for uid in task_ids]
        ids = [i for uid in task_ids for i in self.groups[uid]]
        task_values = []
        for uid in task_ids:
            values = scores[self.groups[uid]]
            task_values.append(values[np.isfinite(values)].max() if np.isfinite(values).any() else np.nan)
        for unit, records, values in (("visit", tasks, np.asarray(task_values)),
                                      ("flow", [self.flows[i] for i in ids], scores[ids])):
            if records:
                yield dict(metadata, unit=unit, **score_metrics(
                    [cluster_record(r) for r in records], values, threshold))

    def add(self, method, metadata, scores, threshold):
        trained = set(method.get("trained_carriers", ()))
        grouped = defaultdict(list)
        for uid, task in self.tasks.items():
            workload = task["workload_type"]
            if workload in {"W1", "W7"}:
                grouped[("site", workload, task["registered_domain"], "ALL")].append(uid)
                grouped[("site", workload, task["registered_domain"], task["carrier_id"])].append(uid)
            if workload == "W7":
                supported = task.get("conditional_request_supported", "unknown")
                grouped[("conditional", workload, str(supported), "ALL")].append(uid)
                grouped[("conditional", workload, str(supported), task["carrier_id"])].append(uid)
            if workload == "W1":
                partition = str(task.get("site_partition", "unknown"))
                status = "seen" if task["carrier_id"] in trained else "new"
                grouped[("confirmation", workload, partition + "/" + status, "ALL")].append(uid)
                grouped[("confirmation", workload, partition + "/" + status, task["carrier_id"])].append(uid)
        for (table, workload, stratum, carrier), task_ids in sorted(grouped.items()):
            meta = dict(metadata, workload=workload, stratum=stratum, carrier_id=carrier)
            result = list(self.records(task_ids, scores, threshold, meta))
            getattr(self, table).extend(result)
            if table == "confirmation" and carrier != "ALL":
                for row in result:
                    reference = [r for r in method.get("development_reference_metrics", [])
                                 if r["carrier_id"] == carrier and r["unit"] == row["unit"]
                                 and r["seed"] == metadata["seed"] and r["workload"] == "W1"]
                    if reference:
                        record = dict(row)
                        for metric in ("fpr", "recall"):
                            values = [r[metric] for r in reference if r.get(metric) is not None]
                            base = float(np.mean(values)) if values else None
                            record["development_" + metric] = base
                            record[metric + "_delta_development"] = row[metric] - base if base is not None and row[metric] is not None else None
                        self.development.append(record)

    def write(self, out):
        paths = []
        for name, values in (("site_metrics", self.site), ("conditional_request_metrics", self.conditional),
                              ("confirmation_carrier_metrics", self.confirmation),
                              ("confirmation_vs_development", self.development)):
            if values:
                path = Path(out) / (name + ".csv")
                write_csv(path, values)
                paths.append(path)
        return paths
