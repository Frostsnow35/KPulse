import pytest

from detector.aggregate import aggregate_events


def test_aggregates_pid_io_rates_and_latency_percentiles():
    events = [
        {"ts_ns": 1_000_000_000, "duration_ns": 100, "ret": 10, "pid": 7, "tgid": 7, "op": 0, "comm": "worker"},
        {"ts_ns": 2_000_000_000, "duration_ns": 300, "ret": 20, "pid": 7, "tgid": 7, "op": 0, "comm": "worker"},
        {"ts_ns": 3_000_000_000, "duration_ns": 500, "ret": -5, "pid": 7, "tgid": 7, "op": 1, "comm": "worker"},
    ]
    rows = aggregate_events(events, window_ns=10_000_000_000)
    assert len(rows) == 1
    row = rows[0]
    assert row["pid"] == 7
    assert row["read_bytes_rate"] == 3.0
    assert row["write_bytes_rate"] == 0.0
    assert row["io_errors_rate"] == 0.1
    assert row["read_latency_p95_ns"] == 300


def test_aggregator_rejects_malformed_event_fields():
    with pytest.raises(ValueError, match="invalid event"):
        aggregate_events([{"pid": -1}], window_ns=10)
