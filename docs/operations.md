# Operations

## Prerequisites
Ubuntu 24.04 or newer with BTF at `/sys/kernel/btf/vmlinux`, clang/LLVM, libbpf development headers, bpftool, make, Go, and Python 3.

## Privilege model
The collector needs BPF loading and perf-monitor capabilities. Development may use `sudo`; production deployment should use a dedicated service account with only `CAP_BPF,CAP_PERFMON` where the kernel and service manager support it. Do not make the binary setuid.

## Run modes
- `make` builds the eBPF object and collector.
- `sudo ./bin/kpulse-collector --output ./var/events.jsonl` runs the collector.
- `python3 detector/mad_detector.py --input ./var/windows.jsonl --output ./var/anomalies.jsonl` evaluates windows.

## Failure handling
Missing BTF, unsupported tracepoints, verifier rejection, ring-buffer loss, and permission errors must be reported as actionable errors. The collector must not silently downgrade to a less auditable hook.
