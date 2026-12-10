# Architecture

## Scope
KPulse observes a Linux host and attributes read/write syscall activity and latency to a process. Collection is PID/TGID-filtered by default; system-wide capture requires an explicit `--all` flag. The collector process is excluded in both modes to prevent its JSON output writes from feeding back into the captured syscall stream.

## Data flow

```text
sys_enter_read/write + sys_exit_read/write tracepoints
        -> per-thread start timestamp map
        -> fixed-size KPulse event in BPF ring buffer
        -> libbpf collector (PID scope, ABI validation, JSONL)
        -> 10-second per-process aggregation
        -> median/MAD anomaly scoring and feature explanation
```

## Kernel/user boundary

| Layer | Responsibility | Forbidden behavior |
|---|---|---|
| eBPF | Exclude collector TGID, check selected TGID, record bounded syscall metadata, count map/ring loss | No arbitrary kernel reads, file content, network input, unbounded loops |
| Collector | Load and attach CO-RE object, validate fixed-size ABI, escape JSON, count delivered/lost records | No shell execution, no implicit privilege escalation |
| Aggregator | Validate JSONL types/ranges and calculate PID windows | No kernel access |
| Detector | Fit finite median/MAD values and explain top feature | No kernel access |

## Event contract

`kp_io_event` contains `ts_ns`, `duration_ns`, `duration_valid`, `ret`, `pid`, `tgid`, `uid`, `cpu`, `op`, and `comm[16]`. The ABI is defined once in `include/kpulse_event.h`. `ret < 0` is an error; non-negative returns are byte counts. Durations use monotonic kernel time from syscall entry to exit when `duration_valid=true`. If an exit has no matching entry timestamp, the collector still emits the completion event with `duration_valid=false`; aggregation keeps its call and byte counts but excludes its latency from P95/mean. This preserves exit-side observability without presenting a fabricated latency.

## Design choices

- Tracepoints are preferred over kprobes because syscall tracepoints expose stable syscall metadata and avoid internal symbol coupling.
- Ring Buffer is used for a bounded event stream; an explicit BPF map counts reservation failures because ring-buffer APIs do not provide the perf-buffer lost callback.
- PID filtering is the safe default after measuring high host-wide syscall event volume. `--all` makes broad observation deliberate.
- JSONL is the inspectable evidence format; Prometheus export can be added without changing the kernel ABI.
- node_exporter complements host telemetry but cannot attribute syscall latency and bytes to the responsible process.

## Threat model

Kernel records are validated for exact ABI size before use. The output file is append-only, mode 0600, and opened with `O_NOFOLLOW`. Collector input is not network-facing. The recorded metadata excludes file paths, descriptors, contents, and command lines.
