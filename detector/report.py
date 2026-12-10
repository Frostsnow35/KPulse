"""Create a compact terminal report from KPulse detector output."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def read_jsonl(path: Path) -> list[dict[str, object]]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def summarize(anomalies: list[dict[str, object]], marker: dict[str, object] | None = None) -> dict[str, object]:
    flagged = [row for row in anomalies if row.get("anomaly") is True]
    result: dict[str, object] = {"rows": len(anomalies), "anomalies": len(flagged)}
    detection = None
    if marker and "spike_start_ns" in marker:
        spike_start = int(marker["spike_start_ns"])
        spike_end = int(marker.get("spike_end_ns", spike_start + 1))

        def overlaps_spike(row: dict[str, object]) -> bool:
            if isinstance(row.get("ground_truth_anomaly"), bool):
                return row["ground_truth_anomaly"] is True
            window_start = int(row["window_start_ns"])
            window_end = window_start + int(row["window_duration_ns"])
            return window_start < spike_end and window_end > spike_start

        true_alerts = [row for row in flagged if overlaps_spike(row)]
        result["false_alarms_before_or_outside_spike"] = len(flagged) - len(true_alerts)
        if true_alerts:
            detection = min(true_alerts, key=lambda row: int(row["window_start_ns"]))
        else:
            result["detection_delay_ms"] = None
    if flagged:
        first = min(flagged, key=lambda row: int(row["window_start_ns"]))
        result.update(
            {
                "pid": first.get("pid"),
                "reason": first.get("reason"),
                "score": first.get("anomaly_score"),
                "window_start_ns": first.get("window_start_ns"),
                "window_duration_ns": first.get("window_duration_ns"),
            }
        )
        if detection is not None and marker and "spike_start_ns" in marker:
            end_ns = int(detection["window_start_ns"]) + int(detection["window_duration_ns"])
            delay_ms = max(0.0, (end_ns - int(marker["spike_start_ns"])) / 1_000_000)
            result["detection_delay_ms"] = delay_ms
            result["first_detection_window_start_ns"] = int(detection["window_start_ns"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--marker", type=Path)
    args = parser.parse_args()
    marker = json.loads(args.marker.read_text(encoding="utf-8")) if args.marker else None
    result = summarize(read_jsonl(args.input), marker)
    print("KPulse terminal anomaly report")
    print(f"windows={result['rows']} anomalies={result['anomalies']}")
    if result["anomalies"]:
        print(f"pid={result['pid']} reason={result['reason']} score={result['score']}")
        if "detection_delay_ms" in result:
            print(f"detection_delay_ms={result['detection_delay_ms']:.3f}")
    else:
        print("status=normal-baseline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
