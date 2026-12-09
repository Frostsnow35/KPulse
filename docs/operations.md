# Operations

## Prerequisites

Ubuntu 24.04+ with BTF at `/sys/kernel/btf/vmlinux`, clang/LLVM, libbpf development headers, bpftool, make, and Python 3 with pytest. The verified development host is Ubuntu 24.04.4, kernel 7.0.0-38-generic, x86_64.

```bash
sudo apt update
sudo apt install -y clang llvm libbpf-dev libelf-dev zlib1g-dev bpftool make python3-pytest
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

Missing BTF, unsupported tracepoints, verifier rejection, ring-buffer exhaustion, map insertion failures, and permission errors must be visible. The collector reports aggregate event losses and loss rate on exit; it never silently switches to kprobes.

## Controlled memory and detection-delay experiment

Run this experiment on Ubuntu after `make` has produced
`bin/kpulse-collector`. The runner uses PID-scoped collection, GNU `timeout`,
and non-interactive `sudo -n`; configure cached credentials or an equivalent
permitted execution environment before starting it.

```bash
make
python3 scripts/run_experiment.py --output ./var/experiment-0mb --memory-mb 0
python3 scripts/run_experiment.py --output ./var/experiment-128mb --memory-mb 128
python3 scripts/run_experiment.py --output ./var/experiment-512mb --memory-mb 512
```

Each output directory contains raw events, aggregate windows, detector rows,
workload phase markers, the collector log, and `experiment.json`. The workload
first establishes a normal baseline, optionally allocates and touches the
requested memory for the hold interval, and then increases its write frequency
for the anomaly phase. Memory is bounded by the explicit `--memory-mb`
argument; choose a value that leaves headroom for the host.

`detection_delay_ms` is the end of the first anomalous detector window minus
the monotonic `spike_start_ns` marker. It is a window-level upper-bound
estimate, not kernel-to-alert latency. `resources.max_rss_kb`,
`user_seconds`, `system_seconds`, and `elapsed` come from GNU `/usr/bin/time
-v` around the collector. `collector.loss_rate` is read from the collector's
shutdown summary. Do not copy these values into the course report until the
corresponding Ubuntu run and its `experiment.json` have been archived.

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
cannot be mistaken for a successful zero-valued measurement.
