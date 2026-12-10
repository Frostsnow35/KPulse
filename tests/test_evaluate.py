import pytest

from detector.evaluate import classification_metrics, label_spike_windows


def test_classification_metrics_counts_false_alerts_and_misses():
    result = classification_metrics([False, False, True, True], [False, True, True, False])
    assert result["tp"] == 1
    assert result["fp"] == 1
    assert result["fn"] == 1
    assert result["precision"] == pytest.approx(0.5)
    assert result["recall"] == pytest.approx(0.5)
    assert result["f1"] == pytest.approx(0.5)


def test_spike_labels_mark_only_windows_that_overlap_the_injected_interval():
    windows = [
        {"window_start_ns": start, "window_duration_ns": 10}
        for start in (0, 10, 20, 30)
    ]

    assert label_spike_windows(
        windows,
        {"spike_start_ns": 15, "spike_end_ns": 25},
    ) == [False, True, True, False]


def test_spike_labels_reject_invalid_or_missing_markers():
    with pytest.raises(ValueError, match="spike markers"):
        label_spike_windows([{"window_start_ns": 0, "window_duration_ns": 10}], {})

    with pytest.raises(ValueError, match="spike markers"):
        label_spike_windows(
            [{"window_start_ns": 0, "window_duration_ns": 10}],
            {"spike_start_ns": 20, "spike_end_ns": 10},
        )
