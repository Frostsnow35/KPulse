# Architecture

KernelPulse is a small local demo with a replaceable collection and detection path:

```text
Linux tracepoints
      |
      v
bpftrace scripts (disk I/O latency, TCP retransmits)
      |
      v
collector.collect -> newline-delimited JSON metrics
      |
      v
FastAPI POST /ingest -> per-metric IsolationForest
      |
      v
FastAPI GET /anomalies
```

The collector selects mock mode automatically when bpftrace or root privileges are
unavailable. The mock file uses the same `{ "metric": "...", "value": number }`
shape as live events. The detector keeps a bounded in-memory history per metric
and scores each new value against prior observations after its warm-up threshold.
This intentionally omits persistence and deployment integrations.
