"""Map completed primary counts without waiting for the conditional branch."""

import argparse
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

from paper3_m0_prime_data import read_json, rows, sha256, write_json


def zipped_rows(path, values):
    count = 0
    with path.open("xb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed:
        for row in values:
            compressed.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
            count += 1
    return count


def main(run):
    contexts = sorted(p.parent for p in (run / "primary").glob("*/complete.json"))
    assert len(contexts) == 144
    def metric_rows():
        for context in contexts:
            expected = read_json(context / "complete.json")["metric_rows"]
            count = 0
            for record in rows(context / "metrics.jsonl"):
                yield record
                count += 1
            assert count == expected
    def selections():
        for context in contexts:
            for method in ("M1", "C1"):
                yield dict(context=context.name, method=method, **read_json(context / method / "selection.json"))
    def trace():
        for context in contexts:
            for path in sorted(context.glob("*/lambda-*/seed-*/fit.json")):
                record = read_json(path)
                for epoch in record["history"]:
                    yield dict(context=context.name, method=record["method"], weight=record["weight"],
                               seed=record["seed"], **epoch)
    products = {}
    for name, values in (("metrics-primary.jsonl.gz", metric_rows()),
                         ("selection-primary.jsonl.gz", selections()),
                         ("tail-trace-primary.jsonl.gz", trace())):
        count = zipped_rows(run / name, values)
        products[name] = dict(rows=count, sha256=sha256(run / name))
    protocol = read_json(run / "protocol.json")
    write_json(run / "primary_counts_receipt.json", dict(
        status="complete", generated_at=datetime.now(timezone.utc).isoformat(), contexts=144,
        seeds=protocol["seeds"], snapshot_sha256=protocol["snapshot_sha256"],
        split_plan_sha256=protocol["split_plan_sha256"], protocol_sha256=sha256(run / "protocol.json"),
        source_sha256=sha256(Path(__file__)), products=products, sealed_inputs_used=False))
    print("PRIMARY_COUNTS_EXPORTED", products["metrics-primary.jsonl.gz"]["rows"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    main(parser.parse_args().run)
