"""Isolation Forest scoring for KPulse aggregate windows."""
from __future__ import annotations

import math
import statistics
from typing import Any, Iterable

from sklearn.ensemble import IsolationForest

from detector.mad_detector import FEATURES


class IsolationForestDetector:
    """A seeded Isolation Forest using the same numeric features as the MAD model."""

    def __init__(
        self,
        *,
        n_estimators: int = 100,
        contamination: str | float = "auto",
        random_state: int = 42,
    ) -> None:
        if n_estimators < 1:
            raise ValueError("n_estimators must be positive")
        if contamination != "auto" and (
            isinstance(contamination, bool)
            or not isinstance(contamination, (int, float))
            or not 0 < contamination <= 0.5
        ):
            raise ValueError("contamination must be 'auto' or a number in (0, 0.5]")
        self._model = IsolationForest(
            n_estimators=n_estimators,
            contamination=contamination,
            random_state=random_state,
            n_jobs=1,
        )
        self._features: tuple[str, ...] = ()
        self._medians: dict[str, float] = {}

    @staticmethod
    def _read_value(row: dict[str, Any], feature: str) -> float | None:
        value = row.get(feature)
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError(f"{feature} must be a finite number")
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{feature} must be a finite number") from error
        if not math.isfinite(number):
            raise ValueError(f"{feature} must be a finite number")
        return number

    def fit(self, rows: Iterable[dict[str, Any]]) -> "IsolationForestDetector":
        baseline = list(rows)
        if len(baseline) < 2:
            raise ValueError("Isolation Forest baseline must contain at least two rows")

        medians: dict[str, float] = {}
        for feature in FEATURES:
            values = [
                value
                for row in baseline
                if (value := self._read_value(row, feature)) is not None
            ]
            if values:
                medians[feature] = statistics.median(values)
        if not medians:
            raise ValueError("baseline has no supported numeric features")

        self._features = tuple(medians)
        self._medians = medians
        self._model.fit(self._matrix(baseline))
        return self

    def _matrix(self, rows: list[dict[str, Any]]) -> list[list[float]]:
        matrix: list[list[float]] = []
        for row in rows:
            values = [self._read_value(row, feature) for feature in self._features]
            if all(value is None for value in values):
                raise ValueError("row has no supported numeric features")
            matrix.append(
                [
                    self._medians[feature] if value is None else value
                    for feature, value in zip(self._features, values)
                ]
            )
        return matrix

    def score_rows(self, rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self._features:
            raise RuntimeError("detector must be fitted before scoring")
        values = list(rows)
        if not values:
            return []
        matrix = self._matrix(values)
        predictions = self._model.predict(matrix)
        scores = -self._model.decision_function(matrix)
        return [
            {
                **row,
                "anomaly": bool(prediction == -1),
                "anomaly_score": float(score),
                "detector": "isolation_forest",
            }
            for row, prediction, score in zip(values, predictions, scores)
        ]
