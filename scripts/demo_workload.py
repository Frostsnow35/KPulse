#!/usr/bin/env python3
"""Generate a reproducible normal-then-spike I/O workload for KPulse."""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path


def run(path: Path, marker: Path, baseline_seconds: float, spike_seconds: float, interval: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb", buffering=0) as stream:
        deadline = time.monotonic() + baseline_seconds
        while time.monotonic() < deadline:
            stream.write(b"k" * 4096)
            time.sleep(interval)
        spike_start_ns = time.monotonic_ns()
        marker.write_text(json.dumps({"spike_start_ns": spike_start_ns}) + "\n", encoding="utf-8")
        deadline = time.monotonic() + spike_seconds
        while time.monotonic() < deadline:
            stream.write(b"k" * 4096)
            time.sleep(interval / 10)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=Path("/tmp/kpulse-demo.bin"))
    parser.add_argument("--marker", type=Path, required=True)
    parser.add_argument("--baseline-seconds", type=float, default=15.0)
    parser.add_argument("--spike-seconds", type=float, default=8.0)
    parser.add_argument("--interval", type=float, default=0.2)
    args = parser.parse_args()
    if args.baseline_seconds <= 0 or args.spike_seconds <= 0 or args.interval <= 0:
        raise SystemExit("durations and interval must be positive")
    run(args.path, args.marker, args.baseline_seconds, args.spike_seconds, args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
