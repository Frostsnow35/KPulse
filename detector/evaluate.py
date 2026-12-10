"""Small, dependency-free binary anomaly evaluation helpers."""
from __future__ import annotations
from typing import Iterable


def classification_metrics(expected: Iterable[bool], predicted: Iterable[bool]) -> dict[str, float | int]:
    expected_values = list(expected)
    predicted_values = list(predicted)
    if len(expected_values) != len(predicted_values) or not expected_values:
        raise ValueError("expected and predicted must be non-empty and equal length")
    if any(not isinstance(value, bool) for value in expected_values + predicted_values):
        raise ValueError("classification labels must be bool")
    tp = sum(actual and guess for actual, guess in zip(expected_values, predicted_values))
    fp = sum(not actual and guess for actual, guess in zip(expected_values, predicted_values))
    fn = sum(actual and not guess for actual, guess in zip(expected_values, predicted_values))
    tn = sum(not actual and not guess for actual, guess in zip(expected_values, predicted_values))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def label_spike_windows(
    windows: Iterable[dict[str, object]],
    marker: dict[str, object],
) -> list[bool]:
    """Label windows by time overlap with the measured I/O spike interval."""
    start = marker.get("spike_start_ns")
    end = marker.get("spike_end_ns")
    if (
        not isinstance(start, int)
        or isinstance(start, bool)
        or not isinstance(end, int)
        or isinstance(end, bool)
        or start < 0
        or end <= start
    ):
        raise ValueError("spike markers must be non-negative integer timestamps with end after start")

    labels = []
    for row in windows:
        window_start = row.get("window_start_ns")
        duration = row.get("window_duration_ns")
        if (
            not isinstance(window_start, int)
            or isinstance(window_start, bool)
            or not isinstance(duration, int)
            or isinstance(duration, bool)
            or window_start < 0
            or duration <= 0
        ):
            raise ValueError("window timestamps and durations must be valid positive integers")
        window_end = window_start + duration
        labels.append(window_start < end and window_end > start)
    return labels
