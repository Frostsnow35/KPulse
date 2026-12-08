# Architecture

## Scope
KPulse observes a single Ubuntu host and answers three questions: which process generated I/O, how its latency changed, and whether the change is anomalous relative to a recent normal baseline.

## Data flow

```text
tracepoint/syscalls/sys_exit_read|write
        -> eBPF event struct
        -> BPF ring buffer
        -> Go collector
        -> 10-second per-process windows
        -> JSONL metrics
        -> Python detector
        -> anomaly score + reason
```

## Kernel/user boundary

| Layer | Responsibility | Forbidden behavior |
|---|---|---|
| eBPF | Capture bounded event fields and reserve/submit ring-buffer records | No arbitrary kernel memory reads, no file content, no unbounded loops |
| Collector | Decode, validate, aggregate, count lost records, write structured output | No shell execution, no implicit privilege escalation |
| Detector | Train/evaluate baseline models and explain top contributing features | No access to kernel interfaces |

## Event contract

`io_event` contains `ts_ns`, `pid`, `tgid`, `uid`, `cpu`, `op`, `ret`, `duration_ns`, and `comm[16]`. `ret < 0` is an error return; successful byte counts are non-negative. `duration_ns` is measured from syscall entry to exit using a per-thread map.

## Design choices

- Tracepoints are preferred over kprobes because syscall tracepoints expose stable arguments and reduce symbol-version coupling.
- Ring Buffer is preferred over perf buffer for a single event stream with simpler memory ownership.
- JSONL is the first evidence format because it is inspectable, append-only, and easy to feed into Python; Prometheus export can be added without changing the kernel contract.
- node_exporter is complementary host telemetry, but cannot attribute syscall latency and I/O bytes to the responsible process.

## Threat model

The collector is trusted local software. Inputs from the kernel are treated as untrusted records and validated before aggregation. The process does not accept network input in the MVP. Output paths are explicit command-line arguments and are created with user permissions.
