"""Compare MAD and Isolation Forest on identical time-ordered windows."""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

from detector.evaluate import classification_metrics, label_spike_windows
from detector.isolation_forest import IsolationForestDetector
from detector.mad_detector import MADDetector


def _ordered_windows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        raise ValueError("at least one aggregate window is required")
    ordered = sorted(
        rows,
        key=lambda row: (int(row.get("window_start_ns", -1)), int(row.get("pid", 0)), int(row.get("tgid", 0))),
    )
    pids = {(row.get("pid"), row.get("tgid")) for row in ordered}
    if len(pids) != 1:
        raise ValueError("comparison requires windows from exactly one PID/TGID")
    return ordered


def _detection_summary(
    predictions: list[dict[str, Any]],
    labels: list[bool],
    metrics: dict[str, int | float],
    spike_start_ns: int,
) -> dict[str, Any]:
    hits = [
        row
        for row, label in zip(predictions, labels)
        if label and row["anomaly"] is True
    ]
    first = min(hits, key=lambda row: int(row["window_start_ns"])) if hits else None
    delay_ms = None
    if first is not None:
        window_end = int(first["window_start_ns"]) + int(first["window_duration_ns"])
        delay_ms = max(0.0, (window_end - spike_start_ns) / 1_000_000)
    return {
        "metrics": metrics,
        "anomalies": sum(row["anomaly"] is True for row in predictions),
        "false_alarms_before_or_outside_spike": metrics["fp"],
        "detection_delay_ms": delay_ms,
        "first_detected_window_start_ns": (
            int(first["window_start_ns"]) if first is not None else None
        ),
    }


def compare_windows(
    windows: list[dict[str, Any]],
    marker: dict[str, Any],
    *,
    baseline_rows: int,
    threshold: float = 6.0,
    random_state: int = 42,
) -> dict[str, Any]:
    if baseline_rows < 2:
        raise ValueError("baseline_rows must be at least two for Isolation Forest")
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("threshold must be finite and positive")
    ordered = _ordered_windows(windows)
    if len(ordered) <= baseline_rows:
        raise ValueError("windows must contain baseline rows and at least one scoring row")

    baseline = ordered[:baseline_rows]
    scoring = ordered[baseline_rows:]
    spike_start_ns = marker.get("spike_start_ns")
    memory_start_ns = marker.get("memory_start_ns", spike_start_ns)
    if (
        not isinstance(spike_start_ns, int)
        or isinstance(spike_start_ns, bool)
        or not isinstance(memory_start_ns, int)
        or isinstance(memory_start_ns, bool)
    ):
        raise ValueError("spike markers must include integer start timestamps")
    baseline_end_ns = int(baseline[-1]["window_start_ns"]) + int(baseline[-1]["window_duration_ns"])
    if baseline_end_ns > memory_start_ns:
        raise ValueError("baseline must end before the memory or I/O spike injection")

    labels = label_spike_windows(scoring, marker)
    positive_rows = sum(labels)
    negative_rows = len(labels) - positive_rows
    if positive_rows == 0:
        raise ValueError("no labeled spike windows were captured")
    if negative_rows == 0:
        raise ValueError("comparison requires at least one negative scoring window")

    mad = MADDetector(threshold=threshold)
    start = time.perf_counter_ns()
    mad.fit(baseline)
    mad_fit_ns = time.perf_counter_ns() - start
    start = time.perf_counter_ns()
    mad_rows = [mad.score(row) for row in scoring]
    mad_score_ns = time.perf_counter_ns() - start

    isolation_forest = IsolationForestDetector(random_state=random_state)
    start = time.perf_counter_ns()
    isolation_forest.fit(baseline)
    isolation_forest_fit_ns = time.perf_counter_ns() - start
    start = time.perf_counter_ns()
    isolation_forest_rows = isolation_forest.score_rows(scoring)
    isolation_forest_score_ns = time.perf_counter_ns() - start

    mad_predictions = [row["anomaly"] is True for row in mad_rows]
    if_predictions = [row["anomaly"] is True for row in isolation_forest_rows]
    for row, label in zip(mad_rows, labels):
        row["ground_truth_anomaly"] = label
    for row, label in zip(isolation_forest_rows, labels):
        row["ground_truth_anomaly"] = label

    mad_metrics = classification_metrics(labels, mad_predictions)
    if_metrics = classification_metrics(labels, if_predictions)
    models = {
        "mad": {
            **_detection_summary(mad_rows, labels, mad_metrics, spike_start_ns),
            "fit_ms": mad_fit_ns / 1_000_000,
            "score_ms": mad_score_ns / 1_000_000,
            "threshold": threshold,
        },
        "isolation_forest": {
            **_detection_summary(isolation_forest_rows, labels, if_metrics, spike_start_ns),
            "fit_ms": isolation_forest_fit_ns / 1_000_000,
            "score_ms": isolation_forest_score_ns / 1_000_000,
            "random_state": random_state,
            "n_estimators": 100,
            "contamination": "auto",
        },
    }
    return {
        "evaluation": {
            "baseline_rows": baseline_rows,
            "scoring_rows": len(scoring),
            "positive_rows": positive_rows,
            "negative_rows": negative_rows,
            "spike_start_ns": spike_start_ns,
            "spike_end_ns": marker["spike_end_ns"],
        },
        "models": models,
        "rows": {
            "mad": mad_rows,
            "isolation_forest": isolation_forest_rows,
        },
    }


def write_comparison(result: dict[str, Any], output_dir: Path) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "mad": output_dir / "anomalies.jsonl",
        "isolation_forest": output_dir / "isolation_forest.jsonl",
        "comparison": output_dir / "comparison.json",
    }
    for key in ("mad", "isolation_forest"):
        with paths[key].open("w", encoding="utf-8") as stream:
            for row in result["rows"][key]:
                stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    summary = {
        "evaluation": result["evaluation"],
        "models": result["models"],
    }
    paths["comparison"].write_text(
        json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return paths


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"invalid JSON at {path}:{line_number}: {error}") from error
            if not isinstance(value, dict):
                raise ValueError(f"expected a JSON object at {path}:{line_number}")
            rows.append(value)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="aggregate window JSONL")
    parser.add_argument("--marker", type=Path, required=True, help="workload phase marker JSON")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--baseline-rows", type=int, required=True)
    parser.add_argument("--threshold", type=float, default=6.0)
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()
    if args.baseline_rows < 2:
        parser.error("baseline-rows must be at least two")
    try:
        marker = json.loads(args.marker.read_text(encoding="utf-8"))
        if not isinstance(marker, dict):
            raise ValueError("marker must be a JSON object")
        result = compare_windows(
            _read_jsonl(args.input),
            marker,
            baseline_rows=args.baseline_rows,
            threshold=args.threshold,
            random_state=args.random_state,
        )
        paths = write_comparison(result, args.output_dir)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps({key: str(path) for key, path in paths.items()}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
