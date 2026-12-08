# Metrics Dictionary

Window size: 10 seconds. All rates are computed from per-window deltas divided by the actual window duration. PID/TGID labels are numeric; `comm` is truncated to 15 bytes by the kernel ABI.

| Metric | Type | Unit | Definition |
|---|---|---:|---|
| `io_read_calls_total` | counter | calls | Successful and failed read syscall exits counted by process |
| `io_write_calls_total` | counter | calls | Successful and failed write syscall exits counted by process |
| `io_read_bytes_total` | counter | bytes | Sum of non-negative read return values |
| `io_write_bytes_total` | counter | bytes | Sum of non-negative write return values |
| `io_latency_mean_ns` | gauge | ns | Arithmetic mean of completed syscall durations in the window |
| `io_latency_p95_ns` | gauge | ns | Nearest-rank P95 of completed syscall durations |
| `io_errors_total` | counter | calls | Exits with negative return values |
| `ebpf_events_lost_total` | counter | events | Ring-buffer reserve/submit loss callback count |
| `window_duration_ns` | gauge | ns | Actual wall-clock duration represented by the window |

A detector feature row is keyed by `(window_start_ns, pid, tgid)`. Missing windows are not imputed as zero unless the experiment explicitly states that the process was alive and idle.
