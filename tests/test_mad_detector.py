import pytest

from detector.mad_detector import MADDetector, median_absolute_deviation, robust_z_score


def test_mad_is_zero_for_constant_baseline():
    assert median_absolute_deviation([3, 3, 3]) == 0


def test_robust_z_score_uses_median_and_mad():
    assert robust_z_score(5, [1, 2, 3, 4, 5]) == pytest.approx(1.349)


def test_detector_explains_a_large_io_spike():
    baseline = [
        {
            "read_bytes_rate": 100.0,
            "write_bytes_rate": 20.0,
            "read_latency_p95_ns": 1000.0,
            "write_latency_p95_ns": 1000.0,
            "io_errors_rate": 0.0,
        }
        for _ in range(5)
    ]
    result = MADDetector(threshold=6).fit(baseline).score(
        {
            "pid": 42,
            "read_bytes_rate": 1000.0,
            "write_bytes_rate": 20.0,
            "read_latency_p95_ns": 1000.0,
            "write_latency_p95_ns": 1000.0,
            "io_errors_rate": 0.0,
        }
    )
    assert result["anomaly"] is True
    assert result["reason"] == "read_bytes_rate"
    assert result["anomaly_score"] > 6

