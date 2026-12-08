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
