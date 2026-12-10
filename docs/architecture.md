# Architecture

## Scope
KPulse observes a Linux host and attributes read/write syscall activity and latency to a process. Collection is PID/TGID-filtered by default; system-wide capture requires an explicit `--all` flag. The collector process is excluded in both modes to prevent its JSON output writes from feeding back into the captured syscall stream.

## Data flow

```text
fentry/__x64_sys_read|write + fexit/__x64_sys_read|write (BPF trampoline)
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

- Creation and completion are captured with `fentry`/`fexit` on `__x64_sys_read` / `__x64_sys_write`. These attach through BPF trampolines (`bpf_link`, one link per program). The classic `SEC("tracepoint/syscalls/...")` form was abandoned as the default because libbpf attaches it through one `perf_event` per CPU, and under write bursts those perf events stop invoking the program while the kernel keeps firing the tracepoint. Measured on the Ubuntu 24.04 VM: a 6 s burst of 258k writes delivered 224,559 exits but only 83,430 entries to the programs, and a 10-minute capture lost ~13 s worth of entries; `write_exit` stayed exact, so the capture looked complete while entry timestamps (and therefore durations) were missing. A `BPF_MAP_TYPE_ARRAY` cross-check counter (`probe_counts`) proved the increments never reached the program, not that the per-CPU read was wrong. `make TRACEPOINT=1` still builds the old path for comparison, `make RAW_TP=1` builds a `raw_tracepoint/sys_enter|sys_exit` variant; both alternatives were verified to give exact enter/exit parity.
- Ring Buffer is used for a bounded event stream; an explicit BPF map counts reservation failures because ring-buffer APIs do not provide the perf-buffer lost callback.
- PID filtering is the safe default after measuring high host-wide syscall event volume. `--all` makes broad observation deliberate.
- JSONL is the inspectable evidence format; Prometheus export can be added without changing the kernel ABI.
- node_exporter complements host telemetry but cannot attribute syscall latency and bytes to the responsible process.

## Threat model

Kernel records are validated for exact ABI size before use. The output file is append-only, mode 0600, and opened with `O_NOFOLLOW`. Collector input is not network-facing. The recorded metadata excludes file paths, descriptors, contents, and command lines.
