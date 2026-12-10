#!/usr/bin/env python3
"""Generate a reproducible normal-then-spike I/O workload for KPulse."""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path


def _write_marker(marker: Path, values: dict[str, int]) -> int:
    payload = (json.dumps(values, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(
        marker,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_CLOEXEC", 0),
        0o600,
    )
    try:
        written = os.write(fd, payload)
        if written != len(payload):
            raise OSError(f"short marker write: {written} of {len(payload)} bytes")
    finally:
        os.close(fd)
    return 1


def run(
    path: Path,
    marker: Path,
    baseline_seconds: float,
    spike_seconds: float,
    interval: float,
    memory_mb: int = 0,
    memory_hold_seconds: float = 5.0,
    start_gate: Path | None = None,
    gate_timeout_seconds: float = 45.0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    if start_gate:
        deadline = time.monotonic() + gate_timeout_seconds
        while not start_gate.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError(f"collector start gate did not appear: {start_gate}")
            time.sleep(0.05)
    markers: dict[str, int] = {
        "workload_start_ns": time.monotonic_ns(),
        "workload_pid": os.getpid(),
        "baseline_write_calls": 0,
        "spike_write_calls": 0,
        "marker_write_calls": 0,
    }
    payload = b"k" * 4096
    with path.open("wb", buffering=0) as stream:
        deadline = time.monotonic() + baseline_seconds
        while time.monotonic() < deadline:
            stream.write(payload)
            markers["baseline_write_calls"] += 1
            time.sleep(interval)
        if memory_mb:
            pressure = bytearray(memory_mb * 1024 * 1024)
            markers["memory_start_ns"] = time.monotonic_ns()
            for offset in range(0, len(pressure), os.sysconf("SC_PAGESIZE")):
                pressure[offset] = 1
            markers["marker_write_calls"] += 1
            _write_marker(marker, markers)
            time.sleep(memory_hold_seconds)
            markers["memory_end_ns"] = time.monotonic_ns()
            del pressure
        markers["spike_start_ns"] = time.monotonic_ns()
        markers["marker_write_calls"] += 1
        _write_marker(marker, markers)
        deadline = time.monotonic() + spike_seconds
        while time.monotonic() < deadline:
            stream.write(payload)
            markers["spike_write_calls"] += 1
            time.sleep(interval / 10)
        markers["spike_end_ns"] = time.monotonic_ns()
        markers["marker_write_calls"] += 1
        markers["expected_write_calls"] = (
            markers["baseline_write_calls"]
            + markers["spike_write_calls"]
            + markers["marker_write_calls"]
        )
        _write_marker(marker, markers)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=Path("/tmp/kpulse-demo.bin"))
    parser.add_argument("--marker", type=Path, required=True)
    parser.add_argument("--baseline-seconds", type=float, default=15.0)
    parser.add_argument("--spike-seconds", type=float, default=8.0)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("--memory-mb", type=int, default=0)
    parser.add_argument("--memory-hold-seconds", type=float, default=5.0)
    parser.add_argument("--start-gate", type=Path)
    parser.add_argument("--gate-timeout-seconds", type=float, default=45.0)
    args = parser.parse_args()
    if (
        args.baseline_seconds <= 0
        or args.spike_seconds <= 0
        or args.interval <= 0
        or args.memory_mb < 0
        or args.memory_hold_seconds <= 0
        or args.gate_timeout_seconds <= 0
    ):
        raise SystemExit("durations and interval must be positive")
    run(
        args.path,
        args.marker,
        args.baseline_seconds,
        args.spike_seconds,
        args.interval,
        args.memory_mb,
        args.memory_hold_seconds,
        args.start_gate,
        args.gate_timeout_seconds,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
