import json

from detector.report import summarize


def test_summary_reports_first_anomaly_and_delay():
    rows = [
        {"window_start_ns": 0, "window_duration_ns": 5_000_000_000, "anomaly": False},
        {"window_start_ns": 5_000_000_000, "window_duration_ns": 5_000_000_000, "anomaly": True,
         "pid": 9, "reason": "write_bytes_rate", "anomaly_score": 8.0},
    ]
    result = summarize(rows, {"spike_start_ns": 5_500_000_000})
    assert result["anomalies"] == 1
    assert result["pid"] == 9
    assert result["reason"] == "write_bytes_rate"
    assert result["detection_delay_ms"] == 4500.0


def test_summary_does_not_call_a_pre_spike_false_alarm_zero_delay():
    rows = [
        {"window_start_ns": 0, "window_duration_ns": 5_000_000_000, "anomaly": True,
         "ground_truth_anomaly": False, "pid": 9, "reason": "write_bytes_rate", "anomaly_score": 8.0},
        {"window_start_ns": 5_000_000_000, "window_duration_ns": 5_000_000_000, "anomaly": False,
         "ground_truth_anomaly": True},
    ]

    result = summarize(rows, {"spike_start_ns": 5_500_000_000})

    assert result["anomalies"] == 1
    assert result["false_alarms_before_or_outside_spike"] == 1
    assert result["detection_delay_ms"] is None
