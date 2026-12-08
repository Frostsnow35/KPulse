"""FastAPI endpoints for metric ingestion and anomaly retrieval."""

from datetime import datetime

from fastapi import FastAPI
from pydantic import BaseModel, Field

from detector.model import AnomalyDetector

app = FastAPI(title="KernelPulse API")
detector = AnomalyDetector()


class Metric(BaseModel):
    metric: str = Field(min_length=1)
    value: float = Field(allow_inf_nan=False)
    timestamp: datetime | None = None


@app.post("/ingest")
def ingest(metric: Metric) -> dict[str, str | float | bool]:
    return detector.ingest(metric.metric, metric.value, metric.timestamp)


@app.get("/anomalies")
def anomalies() -> list[dict[str, str | float | bool]]:
    return list(detector.detected)
