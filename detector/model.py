"""In-memory IsolationForest scoring for numeric metrics."""

from collections import defaultdict, deque
from datetime import datetime, timezone

from sklearn.ensemble import IsolationForest


class AnomalyDetector:
    def __init__(self, min_samples: int = 10, max_history: int = 1000) -> None:
        self.min_samples = min_samples
        self.history: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=max_history)
        )
        self.detected: deque[dict[str, str | float | bool]] = deque(maxlen=max_history)

    def ingest(
        self, metric: str, value: float, timestamp: datetime | None = None
    ) -> dict[str, str | float | bool]:
        observations = self.history[metric]
        anomaly = False
        if len(observations) >= self.min_samples:
            model = IsolationForest(random_state=42, contamination="auto")
            model.fit([[sample] for sample in observations])
            anomaly = bool(model.predict([[value]])[0] == -1)

        result: dict[str, str | float | bool] = {
            "metric": metric,
            "value": value,
            "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
            "anomaly": anomaly,
            "status": "scored" if len(observations) >= self.min_samples else "warming_up",
        }
        observations.append(value)
        if anomaly:
            self.detected.append(result)
        return result
