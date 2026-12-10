import pytest

pytest.importorskip("sklearn")

from detector.isolation_forest import IsolationForestDetector


def _row(window, write_rate):
    return {
        "window_start_ns": window * 1_000_000_000,
        "window_duration_ns": 1_000_000_000,
        "read_bytes_rate": 0.0,
        "write_bytes_rate": write_rate,
        "read_latency_p95_ns": 0.0,
        "write_latency_p95_ns": 100.0,
        "io_errors_rate": 0.0,
    }


def test_isolation_forest_scores_spike_as_anomaly_and_is_seeded():
    baseline = [_row(index, value) for index, value in enumerate((98, 100, 102, 99, 101, 97, 103, 100, 98, 102))]
    normal = _row(10, 101)
    spike = _row(11, 8192)

    first = IsolationForestDetector(random_state=17).fit(baseline)
    second = IsolationForestDetector(random_state=17).fit(baseline)

    first_results = first.score_rows([normal, spike])
    second_results = second.score_rows([normal, spike])

    assert first_results[1]["anomaly"] is True
    assert first_results[1]["anomaly_score"] > first_results[0]["anomaly_score"]
    assert [row["anomaly_score"] for row in first_results] == [
        row["anomaly_score"] for row in second_results
    ]


def test_isolation_forest_rejects_too_small_or_non_finite_baselines():
    detector = IsolationForestDetector()
    with pytest.raises(ValueError, match="at least two"):
        detector.fit([_row(0, 1.0)])

    bad = _row(1, float("nan"))
    with pytest.raises(ValueError, match="finite"):
        detector.fit([_row(0, 1.0), bad])
