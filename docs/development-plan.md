# Development Plan

## Milestone 1 — collection contract — complete
- Define the fixed C event ABI in `include/kpulse_event.h`.
- Validate raw event fields in `detector/aggregate.py`.
- Add tests for negative returns, malformed records, aggregation, detector scoring, and JSON escaping.

## Milestone 2 — eBPF collection — complete
- Attach to read/write syscall enter/exit tracepoints.
- Keep a per-thread start timestamp map.
- Submit bounded fixed-size records through a Ring Buffer.
- Filter by target TGID by default and exclude collector TGID.
- Count map insertion and ring reservation losses.

## Milestone 3 — aggregation — complete
- Group events by PID/TGID into 10-second windows.
- Preserve monotonic window start and actual configured duration.
- Write validated JSONL records.

## Milestone 4 — anomaly detection — baseline complete
- Use finite robust z-score with median/MAD.
- Keep the detector dependency-free and explain the top contributing metric.
- Add binary classification metrics for future time-ordered evaluations.
- Isolation Forest remains a follow-up after enough normal/incident windows are collected.

## Milestone 5 — verification — course MVP complete
- Completed build, unit tests, PID-scoped I/O smoke test, system-wide smoke test, JSON parsing, aggregation, and loss-rate checks.
- Record CPU/RSS with `/usr/bin/time` and `/proc` sampling. The collector's measured max RSS was 35,284 KB; a low-rate run consumed 0.01 s system CPU over 5.71 s elapsed and observed 0 losses.
- `scripts/run_experiment.py` now provides repeatable 0/128/512 MiB memory-pressure runs and records window-level detection delay, RSS/CPU, and collector loss metrics. Ubuntu execution is still required before reporting measured results.
- `scripts/summarize_experiments.py` consolidates completed or failed experiment results into sorted JSON, CSV, and Markdown comparison artifacts.

## Milestone 6 — course delivery
- Complete the five-chapter report and split chapter files using real Ubuntu evidence.
- Add deployment script, security notes, terminal demo, and reproducible evidence instructions.
- Keep unmeasured memory-pressure and formal detection-delay results explicitly marked as follow-up work.

