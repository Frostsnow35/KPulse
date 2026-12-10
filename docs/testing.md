# Testing

## Functional cases

| ID | Scenario | Evidence captured |
|---|---|---|
| T1 | Empty/invalid collector arguments | `--pid` or explicit `--all` required; invalid scope exits non-zero |
| T2 | Decode valid event | PID-scoped smoke emitted 1000 JSONL events; first record parsed by `python3 -m json.tool` |
| T3 | Negative return | Aggregator test keeps negative-return bytes at zero and increments error rate |
| T4 | Ring/map loss reporting | Runtime logs report `lost=0 loss_rate=0.00000000` |
| T5 | PID-scoped I/O | 1000 writes aggregated to 100.0 calls/s and 409600.0 bytes/s; P95 3007 ns in the captured window |
| T6 | Detector baseline | Unit test suite exercises normal rows and finite robust scores |
| T7 | Detector injection | Unit test detects the 10x read-rate spike and names `read_bytes_rate` as reason |
| T8 | JSON escaping | C JSON escape test is available when a native compiler is present; Ubuntu build includes the same writer |
| T9 | Capture completeness | Workload write count, tracepoint enter/exit counters, delivered events, and lost events reconcile |
| T10 | Detector comparison | MAD and Isolation Forest use identical baseline/scoring rows and spike labels |
| T11 | Dashboard boundary | Loopback-only GET dashboard rejects mutation, traversal, and raw event exposure |

## Captured environment

```text
Ubuntu 24.04.4 LTS
Linux 7.0.0-38-generic x86_64
4 CPUs, 7.7 GiB RAM
clang 18.1.3
Go 1.22.2
libbpf 1.3.0
bpftool 7.7.0
```

## Performance evidence

- `make test`: 8 passed in 0.07 s on Ubuntu.
- PID-scoped run: 1000 delivered events, 0 lost, loss rate 0.00000000.
- System-wide 0.5 s smoke after excluding the collector: 23 valid JSON events, 0 lost.
- `/usr/bin/time` sample: max RSS 35,284 KB; one low-rate run used 0.01 s system CPU over 5.71 s elapsed. CPU percentage was below the 10 ms tick resolution in the separate `/proc` sample and is therefore recorded as 0.000% lower-resolution observation, not as a claim of zero cost.

## Controlled experiment evidence

The experiment runner is available at `scripts/run_experiment.py`. On Ubuntu,
run the three pressure levels from [operations](operations.md), then retain
each `experiment.json` together with its artifact files. The runner records:

- normal, memory-pressure, and I/O-spike monotonic phase markers;
- first anomalous window and its window-level `detection_delay_ms`;
- collector delivered events, lost events, and `loss_rate`;
- GNU `time -v` maximum RSS, user CPU, system CPU, and elapsed time.
- collector-ready and workload-start markers ensure the normal baseline begins
  only after tracepoints are attached; the runner rejects captures without a
  scoring window after the baseline.

The repository does not claim measured memory-pressure or detection-delay
results until these commands have run on an eBPF-capable Ubuntu host and pass
the write-counter completeness check. A zero-loss result is specific to the
captured load and does not establish a system-wide guarantee.

The completeness check now compares four independent numbers against the
workload's own write count: tracepoint entries, tracepoint exits, delivered
events plus lost events, and unmatched exits (which must be zero). This matters
because the earlier version only reconciled delivered + lost against the
workload, so a capture that lost every entry event still passed: the exit events
were delivered with `duration_valid=false`, and `lost` stayed 0 because nothing
failed to reserve a ring-buffer record. The root cause of that failure was the
perf-event based tracepoint attachment (see [architecture](architecture.md));
the default build now uses `fentry`/`fexit` trampolines, and captures from
before the switch remain failed evidence.

