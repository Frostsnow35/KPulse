# Terminal Demo

The course-facing demo uses a terminal pipeline so every result remains inspectable.

```bash
make
bash scripts/demo_anomaly.sh ./var/demo
```

The demo creates a delayed Python I/O workload, attaches the collector only to that PID, writes raw events to `events.jsonl`, aggregates fixed windows into `windows.jsonl`, and scores the windows into `anomalies.jsonl`. `detector/report.py` prints the first anomalous window, the responsible PID, the top feature, the score, and an approximate detection delay when the workload marker is available.

The demo is intentionally bounded to one process and one host. It does not claim a production dashboard or distributed monitoring feature.
