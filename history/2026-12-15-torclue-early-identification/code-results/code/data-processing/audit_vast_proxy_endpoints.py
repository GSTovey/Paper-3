#!/usr/bin/env python3
"""Read-only Vast audit: inspect TCP conversations and timestamp order.

The script is intended to run on the Vast host. It never assigns labels or
selects a target flow; it only reports observable endpoint patterns for a
deterministic sample from both source directories.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path


RAW = Path("/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family")
WRAPPERS = ("anytls", "hysteria2", "mieru", "ss", "trojan", "vless", "vmess")
GROUPS = ("Tor_over_Proxy", "Pure_Proxy")


def run(*args: str) -> str:
    result = subprocess.run(args, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[:500]}")
    return result.stdout


def capinfo(path: Path) -> dict[str, object]:
    text = run("capinfos", str(path))
    packets = re.search(r"Number of packets:\s+(\d+)", text)
    order = re.search(r"Strict time order:\s+(\w+)", text)
    return {
        "packets": int(packets.group(1)) if packets else None,
        "strict_time_order": order.group(1) if order else "unknown",
    }


def conversations(path: Path) -> list[dict[str, object]]:
    text = run("tshark", "-r", str(path), "-q", "-z", "conv,tcp")
    rows: list[dict[str, object]] = []
    in_table = False
    for line in text.splitlines():
        if line.startswith("TCP Conversations"):
            in_table = True
            continue
        if not in_table or not line.strip() or line.startswith("=") or line.startswith("Filter"):
            continue
        if "<->" not in line:
            continue
        parts = line.split()
        try:
            pivot = parts.index("<->")
            left, right = parts[pivot - 1], parts[pivot + 1]
        except (ValueError, IndexError):
            continue
        rows.append({"left": left, "right": right, "raw": line.strip()})
    return rows


def main() -> None:
    output: list[dict[str, object]] = []
    for group in GROUPS:
        for wrapper in WRAPPERS:
            site_dirs = sorted(p for p in (RAW / group / wrapper).iterdir() if p.is_dir())
            if not site_dirs:
                continue
            sites = [site_dirs[0], site_dirs[len(site_dirs) // 2], site_dirs[-1]]
            for site in sites:
                pcaps = sorted(site.glob("*.pcap"))[:3]
                for path in pcaps:
                    output.append(
                        {
                            "group": group,
                            "wrapper": wrapper,
                            "site": site.name,
                            "pcap": str(path),
                            "file": capinfo(path),
                            "tcp_conversations": conversations(path),
                        }
                    )
    print(json.dumps({"sample_size": len(output), "rows": output}, ensure_ascii=False))


if __name__ == "__main__":
    main()
