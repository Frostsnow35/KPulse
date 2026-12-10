#!/usr/bin/env python3
"""Run one reproducible KPulse Ubuntu memory-pressure experiment."""
from __future__ import annotations

import argparse
import importlib.util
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
TRACE_STATS_RE = re.compile(
    r"kpulse tracepoint counters; read_enter=(?P<read_enters>\d+) "
    r"write_enter=(?P<write_enters>\d+) read_exit=(?P<read_exits>\d+) "
    r"write_exit=(?P<write_exits>\d+) unmatched_exit=(?P<unmatched_exits>\d+) "
    r"map_update_fail=(?P<map_update_failures>\d+) "
    r"ringbuf_reserve_fail=(?P<ringbuf_reserve_failures>\d+)"
    r"(?: write_enter_raw=(?P<write_enters_raw>\d+) "
    r"write_exit_raw=(?P<write_exits_raw>\d+) "
    r"unmatched_write_exit=(?P<unmatched_write_exits>\d+))?"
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
    result = {
        "events": int(match["events"]),
        "lost": int(match["lost"]),
        "loss_rate": float(match["rate"]),
    }
    stats = list(TRACE_STATS_RE.finditer(text))
    if stats:
        result.update({
            key: int(value)
            for key, value in stats[-1].groupdict().items()
            if value is not None
        })
    return result


def validate_capture_coverage(collector: dict[str, Any], marker: dict[str, Any]) -> float:
    expected = marker.get("expected_write_calls")
    events = collector.get("events")
    lost = collector.get("lost")
    if (
        not isinstance(expected, int)
        or isinstance(expected, bool)
        or expected <= 0
        or not isinstance(events, int)
        or isinstance(events, bool)
        or not isinstance(lost, int)
        or isinstance(lost, bool)
        or events < 0
        or lost < 0
    ):
        raise ValueError("capture counters must be non-negative integers with a positive workload expectation")
    accounted = events + lost
    coverage = accounted / expected
    observed_exits = collector.get("write_exits")
    if observed_exits is not None and observed_exits != expected:
        raise ValueError(
            f"capture mismatch: expected {expected} tracepoint exits, observed {observed_exits}"
        )
    observed_enters = collector.get("write_enters")
    if observed_enters is not None and observed_enters != expected:
        raise ValueError(
            f"capture mismatch: expected {expected} tracepoint entries, observed {observed_enters}"
        )
    unmatched_write_exits = collector.get("unmatched_write_exits")
    if unmatched_write_exits:
        raise ValueError(
            f"capture incomplete: {unmatched_write_exits} write exits had no matching entry event"
        )
    if accounted != expected:
        raise ValueError(
            f"capture mismatch: expected {expected} workload traced writes, "
            f"collector accounted for {accounted} (delivered={events}, lost={lost})"
        )
    return coverage


def parse_time_log(text: str) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for key, label in TIME_FIELDS.items():
        match = re.search(re.escape(label) + r"\s*(.+)", text)
        if not match:
            raise ValueError(f"GNU time field is missing: {label}")
        value = match.group(1).strip()
        parsed[key] = parse_elapsed(value) if key == "elapsed" else float(value) if key != "max_rss_kb" else int(value)
    return parsed


def build_collector_command(collector_binary: Path, *, workload_pid: int, events_path: Path) -> list[str]:
    return [
        "sudo",
        "-n",
        "/usr/bin/time",
        "-v",
        str(collector_binary),
        "--pid",
        str(workload_pid),
        "--output",
        str(events_path),
    ]


def find_collector_pid(collector_binary: Path, workload_pid: int, events_path: Path) -> int | None:
    binary = str(collector_binary)
    output = str(events_path)
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            command = entry.joinpath("cmdline").read_bytes().decode(errors="replace").split("\0")
        except (OSError, ProcessLookupError):
            continue
        if (
            command
            and command[0] == binary
            and "--pid" in command
            and command[command.index("--pid") + 1] == str(workload_pid)
            and "--output" in command
            and command[command.index("--output") + 1] == output
        ):
            return int(entry.name)
    return None


def signal_collector(
    collector_binary: Path,
    workload_pid: int,
    events_path: Path,
    signal_name: str,
) -> bool:
    pid = find_collector_pid(collector_binary, workload_pid, events_path)
    if pid is None:
        return False
    completed = subprocess.run(
        ["sudo", "-n", "kill", f"-{signal_name}", str(pid)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"could not signal collector PID {pid}: {completed.stdout.strip()}")
    return True


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def validate_window_count(path: Path, baseline_rows: int) -> int:
    with path.open(encoding="utf-8") as stream:
        count = sum(1 for line in stream if line.strip())
    required = baseline_rows + 1
    if count < required:
        raise ValueError(
            f"aggregated {count} windows; baseline-rows={baseline_rows} "
            f"requires at least {required} windows; increase baseline duration or reduce baseline rows"
        )
    return count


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


def spawn_collector(command: list[str], cwd: Path, log_path: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        command,
        cwd=cwd,
        stdout=log_path.open("w"),
        stderr=subprocess.STDOUT,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
        start_new_session=False,
    )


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
    start_gate = out_dir / f".collector-ready-{time.monotonic_ns()}"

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
        "--start-gate",
        str(start_gate),
        "--gate-timeout-seconds",
        str(args.collector_ready_timeout + 5),
    ]
    memory_phase_seconds = args.memory_hold_seconds if args.memory_mb else 0.0
    workload: subprocess.Popen[str] | None = None
    collector: subprocess.Popen[str] | None = None
    started_ns = time.monotonic_ns()
    parameters = {
        "memory_mb": args.memory_mb,
        "memory_hold_seconds": args.memory_hold_seconds,
        "baseline_seconds": args.baseline_seconds,
        "spike_seconds": args.spike_seconds,
        "interval": args.interval,
        "collector_start_delay": args.collector_start_delay,
        "collector_ready_timeout": args.collector_ready_timeout,
        "grace_seconds": args.grace_seconds,
        "window_seconds": args.window_seconds,
        "baseline_rows": args.baseline_rows,
        "threshold": args.threshold,
    }
    partial_result: dict[str, Any] = {"parameters": parameters}
    try:
        sys.path.insert(0, str(root))
        events.write_text("", encoding="utf-8")
        events.chmod(0o600)
        workload = subprocess.Popen(workload_command, cwd=root, stdout=workload_log.open("w"), stderr=subprocess.STDOUT, text=True)
        time.sleep(args.collector_start_delay)
        collector_command = build_collector_command(
            collector_binary,
            workload_pid=workload.pid,
            events_path=events,
        )
        collector = spawn_collector(collector_command, root, collector_log)
        wait_for_collector(collector_log, collector, timeout=args.collector_ready_timeout)
        collector_ready_ns = time.monotonic_ns()
        start_gate.touch(exist_ok=False)
        workload_timeout = (
            args.collector_ready_timeout
            + args.baseline_seconds
            + memory_phase_seconds
            + args.spike_seconds
            + args.grace_seconds
        )
        workload_returncode = workload.wait(timeout=workload_timeout)
        if collector.poll() is None:
            if not signal_collector(collector_binary, workload.pid, events, "INT"):
                raise RuntimeError("collector process disappeared before shutdown")
        collector_returncode = collector.wait(timeout=args.grace_seconds + 5)
        if workload_returncode != 0:
            raise RuntimeError(f"workload exited with {workload_returncode}")
        if collector_returncode != 0:
            raise RuntimeError(f"collector wrapper exited with {collector_returncode}")

        marker_data = load_json(marker)
        collector_text = collector_log.read_text(encoding="utf-8", errors="replace")
        collector_data = parse_collector_log(collector_text)
        expected_write_calls = marker_data.get("expected_write_calls")
        accounted_write_calls = collector_data["events"] + collector_data["lost"]
        partial_result.update({
            "marker": marker_data,
            "collector": collector_data,
            "capture": {
                "expected_write_calls": expected_write_calls,
                "accounted_write_calls": accounted_write_calls,
                "coverage_ratio": (
                    accounted_write_calls / expected_write_calls
                    if isinstance(expected_write_calls, int) and expected_write_calls > 0
                    else None
                ),
            },
        })
        validate_capture_coverage(collector_data, marker_data)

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
        window_count = validate_window_count(windows, args.baseline_rows)
        run_command(
            [
                sys.executable,
                "-m",
                "detector.compare_detectors",
                "--input",
                str(windows),
                "--marker",
                str(marker),
                "--output-dir",
                str(out_dir),
                "--baseline-rows",
                str(args.baseline_rows),
                "--threshold",
                str(args.threshold),
            ],
            cwd=root,
            log_path=out_dir / "detector.log",
        )
        from detector.report import read_jsonl, summarize

        summary = summarize(read_jsonl(anomalies), marker_data)
        comparison_path = out_dir / "comparison.json"
        result = {
            "status": "completed",
            "started_ns": started_ns,
            "finished_ns": time.monotonic_ns(),
            "collector_ready_ns": collector_ready_ns,
            "workload_pid": workload.pid,
            "parameters": {
                **parameters,
                "window_count": window_count,
            },
            "marker": marker_data,
            "capture": partial_result["capture"],
            "comparison": load_json(comparison_path),
            "summary": summary,
            "collector": collector_data,
            "resources": parse_time_log(collector_text),
            "artifacts": {name: str(path) for name, path in {
                "events": events,
                "windows": windows,
                "anomalies": anomalies,
                "isolation_forest": out_dir / "isolation_forest.jsonl",
                "comparison": comparison_path,
                "marker": marker,
                "collector_log": collector_log,
            }.items()},
        }
    except Exception as error:
        if workload is not None and workload.poll() is None:
            workload.send_signal(signal.SIGTERM)
        if collector is not None and collector.poll() is None:
            try:
                if not signal_collector(collector_binary, workload.pid if workload else 0, events, "TERM"):
                    collector.send_signal(signal.SIGTERM)
                collector.wait(timeout=6)
            except subprocess.TimeoutExpired:
                collector.terminate()
                try:
                    collector.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    collector.kill()
                    collector.wait()
            except ProcessLookupError:
                pass
        result = {
            **partial_result,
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
    parser.add_argument("--baseline-seconds", type=float, default=100.0)
    parser.add_argument("--spike-seconds", type=float, default=8.0)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("--collector-start-delay", type=float, default=0.3)
    parser.add_argument("--collector-ready-timeout", type=float, default=30.0)
    parser.add_argument("--grace-seconds", type=float, default=4.0)
    parser.add_argument("--window-seconds", type=float, default=5.0)
    parser.add_argument("--baseline-rows", type=int, default=10)
    parser.add_argument("--threshold", type=float, default=6.0)
    args = parser.parse_args()
    if platform.system() != "Linux":
        raise SystemExit("run_experiment.py requires Linux and an eBPF-capable kernel")
    if any(value <= 0 for value in (args.memory_hold_seconds, args.baseline_seconds, args.spike_seconds, args.interval, args.collector_start_delay, args.collector_ready_timeout, args.grace_seconds, args.window_seconds, args.threshold)):
        raise SystemExit("duration, window, and threshold values must be positive")
    if args.memory_mb < 0 or args.baseline_rows < 1:
        raise SystemExit("memory-mb must be non-negative and baseline-rows must be positive")
    require_commands(["sudo"])
    if importlib.util.find_spec("sklearn") is None:
        raise SystemExit("scikit-learn is required for Isolation Forest; install requirements.txt first")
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
