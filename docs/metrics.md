# Metrics Dictionary

Window size: 10 seconds. Rates divide syscall counts or successful byte deltas by the configured window duration. PID/TGID scope is explicit. `comm` is truncated to 15 bytes by the kernel ABI.

| Metric | Type | Unit | Definition |
|---|---|---:|---|
| `read_calls_rate` | gauge | calls/s | Read syscall exits / window seconds |
| `write_calls_rate` | gauge | calls/s | Write syscall exits / window seconds |
| `read_bytes_rate` | gauge | bytes/s | Sum of non-negative read return values / seconds |
| `write_bytes_rate` | gauge | bytes/s | Sum of non-negative write return values / seconds |
| `read_latency_mean_ns` | gauge | ns | Arithmetic mean of completed read durations |
| `write_latency_mean_ns` | gauge | ns | Arithmetic mean of completed write durations |
| `read_latency_p95_ns` | gauge | ns | Nearest-rank P95 of completed read durations |
| `write_latency_p95_ns` | gauge | ns | Nearest-rank P95 of completed write durations |
| `duration_valid` | flag | bool | Whether the event had a matched syscall-entry timestamp; invalid durations are excluded from latency aggregates |
| `io_errors_rate` | gauge | errors/s | Negative syscall returns / seconds |
| `ebpf_events_lost_total` | counter | events | Unmatched exits, start-map insertion failures, plus ring-buffer reserve failures |
| `event_loss_rate` | gauge | ratio | Lost events / (delivered events + lost events), reported at shutdown |

Raw events use `ts_ns` from monotonic kernel time. Windows align to integer multiples of the configured duration in that same clock domain; `window_start_ns` is not wall-clock time. A detector row is keyed by `(window_start_ns, pid, tgid)`. Missing windows are not imputed as zero.
