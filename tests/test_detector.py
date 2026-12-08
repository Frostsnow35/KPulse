from detector.model import AnomalyDetector


def test_ingest_warms_up_then_scores_outlier() -> None:
    detector = AnomalyDetector(min_samples=10)

    for value in range(10):
        result = detector.ingest("latency", float(value))

    assert result["status"] == "warming_up"
    assert result["anomaly"] is False

    result = detector.ingest("latency", 1000.0)

    assert result["status"] == "scored"
    assert result["anomaly"] is True
    assert len(detector.detected) == 1


def test_metrics_have_independent_history() -> None:
    detector = AnomalyDetector(min_samples=2)

    detector.ingest("latency", 10.0)
    result = detector.ingest("throughput", 20.0)

    assert result["status"] == "warming_up"
