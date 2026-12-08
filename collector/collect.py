"""Run a bpftrace collector or replay mock metrics as JSON lines."""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = {
    "disk_io": ROOT / "collector" / "disk_io.bt",
    "tcp_retransmits": ROOT / "collector" / "tcp_retransmits.bt",
}
MOCK_METRICS = ROOT / "examples" / "mock_metrics.jsonl"


def parse_metrics(output: str) -> list[dict[str, Any]]:
    metrics = []
    for line in output.splitlines():
        if not line.strip():
            continue
        metric = json.loads(line)
        if (
            not isinstance(metric, dict)
            or not isinstance(metric.get("metric"), str)
            or not metric["metric"]
            or isinstance(metric.get("value"), bool)
            or not isinstance(metric.get("value"), (int, float))
            or not math.isfinite(metric["value"])
        ):
            raise ValueError(f"Invalid metric JSON line: {line}")
        metrics.append({"metric": metric["metric"], "value": metric["value"]})
    return metrics


def run_bpftrace(script: Path, duration: float) -> str:
    try:
        result = subprocess.run(
            ["bpftrace", "-q", str(script)],
            capture_output=True,
            text=True,
            timeout=duration,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        return output.decode() if isinstance(output, bytes) else output
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "bpftrace exited unsuccessfully")
    return result.stdout


def read_mock(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("auto", "mock", "bpftrace"), default="auto")
    parser.add_argument("--script", choices=tuple(SCRIPTS), default="disk_io")
    parser.add_argument("--duration", type=float, default=10)
    parser.add_argument("--mock-file", type=Path, default=MOCK_METRICS)
    args = parser.parse_args()

    use_bpftrace = args.mode == "bpftrace" or (
        args.mode == "auto" and shutil.which("bpftrace") and os.geteuid() == 0
    )
    try:
        output = (
            run_bpftrace(SCRIPTS[args.script], args.duration)
            if use_bpftrace
            else read_mock(args.mock_file)
        )
    except (OSError, RuntimeError) as error:
        if args.mode != "auto":
            parser.error(str(error))
        print(f"bpftrace unavailable ({error}); using mock metrics", file=sys.stderr)
        output = read_mock(args.mock_file)

    try:
        for metric in parse_metrics(output):
            print(json.dumps(metric, separators=(",", ":")))
    except (json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
