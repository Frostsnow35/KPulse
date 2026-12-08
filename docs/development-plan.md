# Development Plan

## Milestone 1 — collection contract
- Define the C event ABI and Go decoder.
- Add unit tests for event decoding, negative return handling, and comm truncation.

## Milestone 2 — eBPF collection
- Attach to `tracepoint/syscalls/sys_enter_read`, `sys_exit_read`, `sys_enter_write`, and `sys_exit_write`.
- Keep a per-thread start timestamp map.
- Submit only bounded fixed-size records.

## Milestone 3 — aggregation
- Group events by PID/TGID into 10-second windows.
- Preserve actual window duration and lost-event count.
- Write JSONL atomically by append-only line records.

## Milestone 4 — anomaly detection
- Use robust z-score with median/MAD as the explainable baseline.
- Add Isolation Forest only after baseline output is validated.
- Evaluate by time-ordered split and report precision, recall, F1, detection delay, and false alerts/hour.

## Milestone 5 — verification
- Baseline, I/O stress, memory pressure, and mixed load.
- Measure collector CPU, RSS, event loss, and detection delay.
- Capture commands and outputs for the course report.
