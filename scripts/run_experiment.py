#!/usr/bin/env python3
"""Run one reproducible KPulse Ubuntu memory-pressure experiment."""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


LOSS_RE = re.compile(
    r"kpulse collector stopped; events=(?P<events>\d+) "
    r"lost=(?P<lost>\d+) loss_rate=(?P<rate>[0-9.]+)"
)
TIME_FIELDS = {
    "max_rss_kb": "Maximum resident set size (kbytes):",
    "user_seconds": "User time (seconds):",
    "system_seconds": "System time (seconds):",
    "elapsed": "Elapsed (wall clock) time (h:mm:ss or m:ss):",
}


def require_commands(names: list[str]) -> None:
    missing = [name for name in names if shutil.which(name) is None]
    if missing:
        raise RuntimeError(f"missing required commands: {', '.join(missing)}")


def parse_elapsed(value: str) -> float:
    parts = value.strip().split(":")
    if len(parts) == 2:
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds)
    if len(parts) == 3:
        hours, minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    raise ValueError(f"invalid elapsed time: {value!r}")


def parse_collector_log(text: str) -> dict[str, Any]:
    matches = list(LOSS_RE.finditer(text))
    if not matches:
        raise ValueError("collector loss summary is missing")
    match = matches[-1]
    return {
        "events": int(match["events"]),
        "lost": int(match["lost"]),
        "loss_rate": float(match["rate"]),
    }


def parse_time_log(text: str) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for key, label in TIME_FIELDS.items():
        match = re.search(re.escape(label) + r"\s*(.+)", text)
        if not match:
            raise ValueError(f"GNU time field is missing: {label}")
        value = match.group(1).strip()
        parsed[key] = parse_elapsed(value) if key == "elapsed" else float(value) if key != "max_rss_kb" else int(value)
    return parsed


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def run_command(command: list[str], *, cwd: Path, log_path: Path) -> None:
    completed = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log_path.write_text(completed.stdout, encoding="utf-8")
    if completed.returncode != 0:
        raise RuntimeError(f"command failed ({completed.returncode}): {' '.join(command)}")


def wait_for_collector(log_path: Path, process: subprocess.Popen[str], timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"collector exited before becoming ready ({process.returncode})")
        if log_path.exists() and "kpulse collector running;" in log_path.read_text(encoding="utf-8", errors="replace"):
            return
        time.sleep(0.1)
    raise RuntimeError("collector did not announce readiness")


def run_experiment(args: argparse.Namespace) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    out_dir = args.output.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if (out_dir / "experiment.json").exists():
        raise RuntimeError(f"experiment result already exists: {out_dir / 'experiment.json'}")
    collector_binary = root / "bin" / "kpulse-collector"
    if not collector_binary.is_file():
        raise RuntimeError(f"collector binary is missing: {collector_binary}; run make first")
    events = out_dir / "events.jsonl"
    windows = out_dir / "windows.jsonl"
    anomalies = out_dir / "anomalies.jsonl"
    marker = out_dir / "marker.json"
    workload_log = out_dir / "workload.log"
    collector_log = out_dir / "collector.log"
    workload_path = out_dir / "workload.bin"

    workload_command = [
        sys.executable,
        str(root / "scripts" / "demo_workload.py"),
        "--path",
        str(workload_path),
        "--marker",
        str(marker),
        "--baseline-seconds",
        str(args.baseline_seconds),
        "--spike-seconds",
        str(args.spike_seconds),
        "--interval",
        str(args.interval),
        "--memory-mb",
        str(args.memory_mb),
        "--memory-hold-seconds",
        str(args.memory_hold_seconds),
    ]
    memory_phase_seconds = args.memory_hold_seconds if args.memory_mb else 0.0
    total_seconds = args.baseline_seconds + memory_phase_seconds + args.spike_seconds + args.grace_seconds
    collector_command = [
        "sudo",
        "-n",
        "/usr/bin/time",
        "-v",
        "timeout",
        "--signal=INT",
        "--kill-after=5s",
        f"{total_seconds:.3f}s",
        str(collector_binary),
        "--pid",
        "$WORKLOAD_PID",
        "--output",
        str(events),
    ]

    workload: subprocess.Popen[str] | None = None
    collector: subprocess.Popen[str] | None = None
    started_ns = time.monotonic_ns()
    try:
        sys.path.insert(0, str(root))
        events.write_text("", encoding="utf-8")
        events.chmod(0o600)
        workload = subprocess.Popen(workload_command, cwd=root, stdout=workload_log.open("w"), stderr=subprocess.STDOUT, text=True)
        time.sleep(args.collector_start_delay)
        collector_command[collector_command.index("$WORKLOAD_PID")] = str(workload.pid)
        collector = subprocess.Popen(
            collector_command,
            cwd=root,
            stdout=collector_log.open("w"),
            stderr=subprocess.STDOUT,
            text=True,
            env={**os.environ, "LC_ALL": "C"},
            start_new_session=True,
        )
        wait_for_collector(collector_log, collector)
        workload_returncode = workload.wait()
        collector_returncode = collector.wait()
        if workload_returncode != 0:
            raise RuntimeError(f"workload exited with {workload_returncode}")
        if collector_returncode not in (0, 124, 130):
            raise RuntimeError(f"collector wrapper exited with {collector_returncode}")

        run_command(
            [
                sys.executable,
                str(root / "detector" / "aggregate.py"),
                "--input",
                str(events),
                "--output",
                str(windows),
                "--window-seconds",
                str(args.window_seconds),
            ],
            cwd=root,
            log_path=out_dir / "aggregate.log",
        )
        run_command(
            [
                sys.executable,
                str(root / "detector" / "mad_detector.py"),
                "--input",
                str(windows),
                "--output",
                str(anomalies),
                "--baseline-rows",
                str(args.baseline_rows),
                "--threshold",
                str(args.threshold),
            ],
            cwd=root,
            log_path=out_dir / "detector.log",
        )
        marker_data = load_json(marker)
        from detector.report import read_jsonl, summarize

        summary = summarize(read_jsonl(anomalies), marker_data)
        result = {
            "status": "completed",
            "started_ns": started_ns,
            "finished_ns": time.monotonic_ns(),
            "parameters": {
                "memory_mb": args.memory_mb,
                "memory_hold_seconds": args.memory_hold_seconds,
                "baseline_seconds": args.baseline_seconds,
                "spike_seconds": args.spike_seconds,
                "interval": args.interval,
                "collector_start_delay": args.collector_start_delay,
                "grace_seconds": args.grace_seconds,
                "window_seconds": args.window_seconds,
                "baseline_rows": args.baseline_rows,
                "threshold": args.threshold,
            },
            "marker": marker_data,
            "summary": summary,
            "collector": parse_collector_log(collector_log.read_text(encoding="utf-8", errors="replace")),
            "resources": parse_time_log(collector_log.read_text(encoding="utf-8", errors="replace")),
            "artifacts": {name: str(path) for name, path in {
                "events": events,
                "windows": windows,
                "anomalies": anomalies,
                "marker": marker,
                "collector_log": collector_log,
            }.items()},
        }
    except Exception as error:
        if workload is not None and workload.poll() is None:
            workload.send_signal(signal.SIGTERM)
        if collector is not None and collector.poll() is None:
            try:
                os.killpg(collector.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        result = {
            "status": "failed",
            "started_ns": started_ns,
            "finished_ns": time.monotonic_ns(),
            "error": str(error),
        }
    (out_dir / "experiment.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if result["status"] != "completed":
        raise RuntimeError(result["error"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--memory-mb", type=int, default=0)
    parser.add_argument("--memory-hold-seconds", type=float, default=5.0)
    parser.add_argument("--baseline-seconds", type=float, default=15.0)
    parser.add_argument("--spike-seconds", type=float, default=8.0)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("--collector-start-delay", type=float, default=0.3)
    parser.add_argument("--grace-seconds", type=float, default=4.0)
    parser.add_argument("--window-seconds", type=float, default=5.0)
    parser.add_argument("--baseline-rows", type=int, default=3)
    parser.add_argument("--threshold", type=float, default=6.0)
    args = parser.parse_args()
    if platform.system() != "Linux":
        raise SystemExit("run_experiment.py requires Linux and an eBPF-capable kernel")
    if any(value <= 0 for value in (args.memory_hold_seconds, args.baseline_seconds, args.spike_seconds, args.interval, args.collector_start_delay, args.grace_seconds, args.window_seconds, args.threshold)):
        raise SystemExit("duration, window, and threshold values must be positive")
    if args.memory_mb < 0 or args.baseline_rows < 1:
        raise SystemExit("memory-mb must be non-negative and baseline-rows must be positive")
    require_commands(["sudo", "timeout"])
    if not Path("/usr/bin/time").exists():
        raise SystemExit("/usr/bin/time is required")
    try:
        result = run_experiment(args)
    except RuntimeError as error:
        print(f"experiment failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
