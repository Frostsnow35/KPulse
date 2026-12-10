# Operations

## Prerequisites

Ubuntu 24.04+ with BTF at `/sys/kernel/btf/vmlinux`, clang/LLVM, libbpf development headers, bpftool, make, Python 3 with pytest, and scikit-learn for the Isolation Forest comparison. The verified development host is Ubuntu 24.04.4, kernel 7.0.0-38-generic, x86_64.

```bash
sudo apt update
sudo apt install -y clang llvm libbpf-dev libelf-dev zlib1g-dev bpftool make python3-pytest python3-sklearn
make clean && make
make test
```

## Scope and privilege

The collector requires BPF loading and perf-monitor capability. Development may run it with `sudo`; production deployment should use a dedicated service account with only `CAP_BPF,CAP_PERFMON` where supported. Do not grant setuid. By default a PID/TGID must be specified. `--all` opts into system-wide capture explicitly.

```bash
sudo ./bin/kpulse-collector --pid 1234 --output ./var/events.jsonl
# Explicit system-wide mode:
sudo ./bin/kpulse-collector --all --output ./var/events.jsonl
```

The output is opened append-only with mode 0600 and `O_NOFOLLOW`. Event records include timestamps, numeric process identifiers, UID, CPU, operation, return value, duration, and truncated `comm`; they exclude file descriptors, paths, payloads, and command lines.

## Offline pipeline

```bash
python3 detector/aggregate.py --input ./var/events.jsonl --output ./var/windows.jsonl --window-seconds 10
python3 detector/mad_detector.py --input ./var/windows.jsonl --output ./var/anomalies.jsonl --baseline-rows 20 --threshold 6
```

The detector consumes the first N rows as baseline and scores the remaining rows. For meaningful evaluation, keep one process scope and collect normal windows before injecting an anomaly.

## Failure handling

Missing BTF, unsupported programs, verifier rejection, ring-buffer exhaustion, map insertion failures, and permission errors must be visible. The collector reports aggregate event losses and loss rate on exit; it never silently switches to kprobes.
It also reports `write_enter`, `write_exit`, `unmatched_exit`,
`map_update_fail`, `ringbuf_reserve_fail`, and the raw (pre-filter) counters.
The controlled runner compares the workload's own write-call counter with
write entries, write exits, delivered events, and lost events. A run with any
mismatch, or with a non-zero `unmatched_write_exit`, is marked failed even when
the Ring Buffer loss rate alone is zero. Unmatched exits remain visible in the
event stream with `duration_valid=false`; they are not silently discarded.

`write_enters << write_exits` is the signature of a probe that silently stopped
running rather than of ring-buffer pressure. Since the default build attaches
with `fentry`/`fexit` trampolines this should not happen; if it does, check
`write_enter_raw` against `write_exit_raw`, and compare with the legacy build
(`make TRACEPOINT=1`) to tell an attachment problem from a filtering bug.

## Controlled memory and detection-delay experiment

Run this experiment on Ubuntu after `make` has produced
`bin/kpulse-collector`. The runner uses PID-scoped collection, GNU `time -v`,
and non-interactive `sudo -n`; configure cached credentials or an equivalent
permitted execution environment before starting it. The workload waits behind
a start gate until the collector confirms that its tracepoints are attached.
The runner then signals the exact collector PID after the workload finishes.

```bash
make
python3 scripts/run_experiment.py --output ./var/experiment-0mb --memory-mb 0 --baseline-seconds 100 --baseline-rows 10
python3 scripts/run_experiment.py --output ./var/experiment-128mb --memory-mb 128 --baseline-seconds 100 --baseline-rows 10
python3 scripts/run_experiment.py --output ./var/experiment-512mb --memory-mb 512 --baseline-seconds 100 --baseline-rows 10
```

Each output directory contains raw events, aggregate windows, detector rows,
workload phase markers, the collector log, and `experiment.json`. The workload
first establishes a normal baseline, optionally allocates and touches the
requested memory for the hold interval, and then increases its write frequency
for the anomaly phase. Memory is bounded by the explicit `--memory-mb`
argument; choose a value that leaves headroom for the host. The default matrix
uses 100 seconds of normal load and 10 baseline windows; the runner validates
that scoring windows remain after the baseline.

`detection_delay_ms` is the end of the first anomalous detector window minus
the monotonic `spike_start_ns` marker. It is a window-level upper-bound
estimate, not kernel-to-alert latency. `resources.max_rss_kb`,
`user_seconds`, `system_seconds`, and `elapsed` come from GNU `/usr/bin/time
-v` around the collector. `collector.loss_rate` is read from the collector's
shutdown summary. The runner requires `events + lost == expected_write_calls`
and matching write enter/exit counters. Do not copy values into the course
report until the corresponding Ubuntu run passes this completeness check.

After all three runs, generate a comparison table:

```bash
python3 scripts/summarize_experiments.py \
  --output ./var/experiment-summary \
  ./var/experiment-0mb/experiment.json \
  ./var/experiment-128mb/experiment.json \
  ./var/experiment-512mb/experiment.json
```

The command writes `summary.json`, `summary.csv`, and `summary.md`. Failed
runs remain in the table with their status and error so missing evidence
cannot be mistaken for a successful zero-valued measurement. The runner
requires at least one scoring window beyond the selected baseline count and
reports a clear error if the capture produced too few windows.

## Isolation Forest comparison

Use the same aggregate windows, baseline rows, feature set, and spike markers
for both detectors:

```bash
python3 -m detector.compare_detectors \
  --input ./var/experiment-0mb/windows.jsonl \
  --marker ./var/experiment-0mb/marker.json \
  --output-dir ./var/experiment-0mb \
  --baseline-rows 10 --random-state 42
```

`comparison.json` records Precision, Recall, F1, false positives, false
negatives, window-level detection delay, and fit/score time. A scoring window
is positive only when it overlaps the measured spike interval.

## Read-only dashboard

```bash
python3 scripts/web_dashboard.py --data-dir ./var --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765/`. The panel shows experiment summaries, window
trends, model metrics, collection completeness, and flagged windows. It does
not expose raw `events.jsonl`, command lines, file paths, or payloads. Write
methods are rejected and non-loopback bind addresses are refused.
