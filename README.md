# KPulse

KPulse 是一个面向 Linux 的 eBPF 系统可观测性与 AI 异常检测平台。当前 MVP 以显式进程范围采集构建可信闭环：内核 tracepoint 记录 read/write 返回值、延迟与进程元数据；libbpf collector 经 Ring Buffer 输出 JSONL；离线聚合生成 10 秒进程窗口；median/MAD 基线给出异常分数与贡献特征。

## Components

- `ebpf/io.bpf.c`: CO-RE `fentry`/`fexit` programs on `__x64_sys_read`/`__x64_sys_write` (BPF trampolines), bounded maps, process filter, lost-event counter, pre-filter cross-check counters.
- `include/kpulse_event.h`: shared fixed-size kernel/user event ABI.
- `collector/`: libbpf loader, safe JSONL writer, strict PID scope.
- `detector/aggregate.py`: validates raw events and builds per-process time windows.
- `detector/mad_detector.py`: finite-valued, explainable robust-z detector.
- `detector/compare_detectors.py`: fair MAD/Isolation Forest evaluation.
- `scripts/web_dashboard.py` + `web/`: loopback-only read-only experiment dashboard.
- `docs/`: architecture, metrics, operations, testing, and course-facing engineering documentation.

## Build on Ubuntu

```bash
sudo apt install clang llvm libbpf-dev libelf-dev zlib1g-dev bpftool make python3-pytest python3-sklearn
make                 # default: fentry/fexit trampolines
make RAW_TP=1        # alternative: raw_tracepoint/sys_enter|sys_exit
make TRACEPOINT=1    # legacy perf-event tracepoints, kept for comparison only
```

The legacy `SEC("tracepoint/...")` build attaches one `perf_event` per CPU and
loses entry events under write bursts; see [architecture](docs/architecture.md).

## Run a scoped capture

```bash
PID=<target-process-tgid>
sudo ./bin/kpulse-collector --pid "$PID" --output ./var/events.jsonl
python3 detector/aggregate.py --input ./var/events.jsonl --output ./var/windows.jsonl
python3 detector/mad_detector.py --input ./var/windows.jsonl --output ./var/anomalies.jsonl --baseline-rows 20
```

System-wide collection requires an explicit `--all`. The collector uses a 0600 output file, refuses a final-component symlink, does not capture file contents or command lines, and reports event loss on shutdown. Never run the collector setuid.

## Verification

```bash
make test
```

Runtime eBPF loading requires BTF and kernel permission for BPF/perf monitoring. See [operations](docs/operations.md), [metrics](docs/metrics.md), and [testing](docs/testing.md).

## Dashboard

```bash
python3 scripts/web_dashboard.py --data-dir ./var
```

The local dashboard presents aggregate windows, collection completeness, and
the MAD/Isolation Forest comparison. Raw events remain in the evidence
directory and are not served by the panel.
