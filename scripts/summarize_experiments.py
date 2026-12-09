#!/usr/bin/env python3
"""Summarize KPulse experiment.json files into JSON, CSV, and Markdown."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Iterable


CSV_FIELDS = (
    "memory_mb",
    "status",
    "detection_delay_ms",
    "max_rss_kb",
    "user_seconds",
    "system_seconds",
    "elapsed_seconds",
    "events",
    "lost_events",
    "loss_rate",
    "anomalies",
    "error",
)


def _optional(mapping: dict[str, Any], key: str) -> Any:
    return mapping.get(key)


def load_run(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        raw = json.load(stream)
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a JSON object")

    parameters = raw.get("parameters") or {}
    summary = raw.get("summary") or {}
    collector = raw.get("collector") or {}
    resources = raw.get("resources") or {}
    return {
        "memory_mb": parameters.get("memory_mb"),
        "status": raw.get("status", "unknown"),
        "detection_delay_ms": _optional(summary, "detection_delay_ms"),
        "max_rss_kb": _optional(resources, "max_rss_kb"),
        "user_seconds": _optional(resources, "user_seconds"),
        "system_seconds": _optional(resources, "system_seconds"),
        "elapsed_seconds": _optional(resources, "elapsed"),
        "events": _optional(collector, "events"),
        "lost_events": _optional(collector, "lost"),
        "loss_rate": _optional(collector, "loss_rate"),
        "anomalies": _optional(summary, "anomalies"),
        "error": raw.get("error"),
        "source": str(path),
    }


def build_summary(paths: Iterable[Path]) -> dict[str, Any]:
    runs = [load_run(path) for path in paths]
    if not runs:
        raise ValueError("at least one experiment.json is required")
    runs.sort(key=lambda row: (row["memory_mb"] is None, row["memory_mb"] or 0, row["source"]))
    return {"runs": runs}


def write_outputs(result: dict[str, Any], output_dir: Path) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "summary.json"
    csv_path = output_dir / "summary.csv"
    markdown_path = output_dir / "summary.md"
    json_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for run in result["runs"]:
            writer.writerow({field: run.get(field) for field in CSV_FIELDS})

    headers = (
        ("Memory (MiB)", "memory_mb"),
        ("Status", "status"),
        ("Delay (ms)", "detection_delay_ms"),
        ("Max RSS (KB)", "max_rss_kb"),
        ("User (s)", "user_seconds"),
        ("System (s)", "system_seconds"),
        ("Elapsed (s)", "elapsed_seconds"),
        ("Events", "events"),
        ("Lost", "lost_events"),
        ("Loss rate", "loss_rate"),
        ("Anomalies", "anomalies"),
    )
    lines = [
        "# KPulse Experiment Summary",
        "",
        "| " + " | ".join(header for header, _ in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for run in result["runs"]:
        lines.append("| " + " | ".join(str(run.get(field, "")) for _, field in headers) + " |")
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "csv": csv_path, "markdown": markdown_path}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path, help="experiment.json files")
    parser.add_argument("--output", type=Path, required=True, help="directory for summary files")
    args = parser.parse_args()
    try:
        result = build_summary(args.inputs)
        paths = write_outputs(result, args.output)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps({key: str(path) for key, path in paths.items()}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
