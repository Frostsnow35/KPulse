import pytest

from detector.evaluate import classification_metrics


def test_classification_metrics_counts_false_alerts_and_misses():
    result = classification_metrics([False, False, True, True], [False, True, True, False])
    assert result["tp"] == 1
    assert result["fp"] == 1
    assert result["fn"] == 1
    assert result["precision"] == pytest.approx(0.5)
    assert result["recall"] == pytest.approx(0.5)
    assert result["f1"] == pytest.approx(0.5)
