import json

import pytest

from detector.compare_detectors import compare_windows, write_comparison


def _row(index, rate):
    return {
        "window_start_ns": index * 5_000_000_000,
        "window_duration_ns": 5_000_000_000,
        "pid": 41,
        "tgid": 41,
        "comm": "worker",
        "read_bytes_rate": 0.0,
        "write_bytes_rate": rate,
        "read_latency_p95_ns": 100.0,
        "write_latency_p95_ns": 100.0,
        "io_errors_rate": 0.0,
    }


def test_comparison_uses_shared_baseline_and_true_spike_window_labels():
    windows = [_row(index, rate) for index, rate in enumerate(
        (98, 100, 102, 99, 101, 97, 103, 100, 98, 102, 100, 8192, 100)
    )]
    marker = {
        "spike_start_ns": 55_000_000_000,
        "spike_end_ns": 60_000_000_000,
    }

    result = compare_windows(windows, marker, baseline_rows=10, random_state=17)

    assert result["evaluation"]["baseline_rows"] == 10
    assert result["evaluation"]["scoring_rows"] == 3
    assert result["evaluation"]["positive_rows"] == 1
    assert result["evaluation"]["negative_rows"] == 2
    assert result["models"]["isolation_forest"]["metrics"]["tp"] == 1
    assert result["models"]["isolation_forest"]["metrics"]["fn"] == 0
    assert result["models"]["isolation_forest"]["detection_delay_ms"] == 5000.0
    assert len(result["rows"]["mad"]) == len(result["rows"]["isolation_forest"]) == 3


def test_comparison_rejects_baseline_containing_or_missing_spike_windows():
    windows = [_row(index, 100.0) for index in range(12)]
    with pytest.raises(ValueError, match="baseline must end before"):
        compare_windows(
            windows,
            {"spike_start_ns": 20_000_000_000, "spike_end_ns": 30_000_000_000},
            baseline_rows=5,
        )

    with pytest.raises(ValueError, match="no labeled spike windows"):
        compare_windows(
            windows[:10],
            {"spike_start_ns": 100_000_000_000, "spike_end_ns": 110_000_000_000},
            baseline_rows=5,
        )


def test_write_comparison_emits_model_rows_and_summary(tmp_path):
    rows = [_row(index, rate) for index, rate in enumerate(
        (98, 100, 102, 99, 101, 97, 103, 100, 98, 102, 100, 8192)
    )]
    marker = {"spike_start_ns": 55_000_000_000, "spike_end_ns": 60_000_000_000}
    result = compare_windows(rows, marker, baseline_rows=10)

    paths = write_comparison(result, tmp_path)

    assert set(paths) == {"mad", "isolation_forest", "comparison"}
    assert len(paths["mad"].read_text(encoding="utf-8").splitlines()) == 2
    assert json.loads(paths["comparison"].read_text(encoding="utf-8"))["evaluation"]["positive_rows"] == 1
