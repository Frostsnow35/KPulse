"""Offline aggregation of validated KPulse raw syscall events."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Mapping


def _validate(event: Mapping[str, object]) -> tuple[int, int, int, int, int, int, str]:
    required = ("ts_ns", "duration_ns", "ret", "pid", "tgid", "op", "comm")
    if any(name not in event for name in required):
        raise ValueError("invalid event: missing required field")
    values = [event[name] for name in required[:-1]]
    if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
        raise ValueError("invalid event: integer field has wrong type")
    ts_ns, duration_ns, ret, pid, tgid, op = values
    comm = event["comm"]
    duration_valid = event.get("duration_valid", True)
    if isinstance(duration_valid, int) and not isinstance(duration_valid, bool):
        if duration_valid not in (0, 1):
            raise ValueError("invalid event: duration_valid must be bool")
        duration_valid = bool(duration_valid)
    if not isinstance(duration_valid, bool):
        raise ValueError("invalid event: duration_valid must be bool")
    if ts_ns < 0 or duration_ns < 0 or pid <= 0 or tgid <= 0 or op not in (0, 1) or not isinstance(comm, str):
        raise ValueError("invalid event: field is out of range")
    return ts_ns, duration_ns, ret, pid, tgid, op, comm, duration_valid


def _p95(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def aggregate_events(events: Iterable[Mapping[str, object]], window_ns: int = 10_000_000_000) -> list[dict[str, object]]:
    if window_ns <= 0:
        raise ValueError("window_ns must be positive")
    groups: dict[tuple[int, int, int], dict[str, object]] = {}
    for event in events:
        ts, duration, ret, pid, tgid, op, comm, duration_valid = _validate(event)
        window_start = (ts // window_ns) * window_ns
        key = (window_start, pid, tgid)
        group = groups.setdefault(key, {"comm": comm, "read_calls": 0, "write_calls": 0,
                                        "read_bytes": 0, "write_bytes": 0,
                                        "errors": 0, "read_latency": [], "write_latency": []})
        group["comm"] = comm
        prefix = "read" if op == 0 else "write"
        group[f"{prefix}_calls"] += 1
        if duration_valid:
            group[f"{prefix}_latency"].append(duration)
        if ret < 0:
            group["errors"] += 1
        else:
            group[f"{prefix}_bytes"] += ret

    rows = []
    for (window_start, pid, tgid), group in sorted(groups.items()):
        duration = window_ns / 1_000_000_000
        read_latency = group["read_latency"]
        write_latency = group["write_latency"]
        rows.append({
            "window_start_ns": window_start,
            "window_duration_ns": window_ns,
            "pid": pid,
            "tgid": tgid,
            "comm": group["comm"],
            "read_calls_rate": group["read_calls"] / duration,
            "write_calls_rate": group["write_calls"] / duration,
            "read_bytes_rate": group["read_bytes"] / duration,
            "write_bytes_rate": group["write_bytes"] / duration,
            "read_latency_mean_ns": statistics.fmean(read_latency) if read_latency else 0.0,
            "write_latency_mean_ns": statistics.fmean(write_latency) if write_latency else 0.0,
            "read_latency_p95_ns": _p95(read_latency),
            "write_latency_p95_ns": _p95(write_latency),
            "io_errors_rate": group["errors"] / duration,
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--window-seconds", type=float, default=10.0)
    args = parser.parse_args()
    if not math.isfinite(args.window_seconds) or args.window_seconds <= 0:
        raise SystemExit("window-seconds must be finite and positive")
    events = []
    with args.input.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError("record must be an object")
                events.append(event)
            except (json.JSONDecodeError, ValueError) as error:
                raise SystemExit(f"invalid event at line {line_number}: {error}") from error
    rows = aggregate_events(events, int(args.window_seconds * 1_000_000_000))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
