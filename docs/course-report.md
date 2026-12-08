# 课程设计报告：基于 eBPF 的系统可观测性平台与 AI 异常检测

## 提交信息

| 项目 | 内容 |
|---|---|
| 姓名 | 待补充 |
| 学号 | 待补充 |
| 班级 | 待补充 |
| 完成日期 | 2026-12-09 |

## 一、选题背景与需求分析

### 1.1 场景与痛点

Linux 主机出现 I/O 抖动时，仅查看主机总吞吐无法回答“哪个进程导致了问题”。传统日志记录应用层事件，粒度和时间精度不足；node_exporter 可以提供主机指标，但不能直接归因到 syscall、PID 和内核事件。KPulse 面向单机 Ubuntu 环境，使用 eBPF 在 syscall tracepoint 获取进程级读写次数、字节数和延迟，再由用户态按时间窗口聚合，并用可解释的统计基线识别偏离正常行为的异常。项目约束包括内核权限、BTF/编译链依赖、观测开销、事件丢失和报告证据必须可复现。

### 1.2 需求清单

| 编号 | 需求描述 | 类型 | 验收方式 | 优先级 |
|---|---|---|---|---|
| N1 | 按 PID/TGID 采集 read/write syscall 完成事件 | 功能 | 运行限定 PID 负载并解析 JSONL | P0 |
| N2 | 记录返回值、耗时、进程名、UID、CPU 和事件时间 | 功能 | 固定 ABI 结构测试与 JSON 校验 | P0 |
| N3 | 统计 Ring Buffer/map 事件丢失并输出比例 | 功能 | 退出日志检查 lost 与 loss_rate | P0 |
| N4 | 以 10 秒窗口生成进程级吞吐、调用率、P95 延迟 | 功能 | 聚合单元测试与 I/O 烟测 | P0 |
| N5 | 用正常基线检测异常并解释主要指标 | 功能 | MAD 单元测试和异常注入 | P0 |
| N6 | 默认采用最小权限、显式采集范围和可审计输出 | 非功能 | 参数、文件权限、O_NOFOLLOW、无 setuid 检查 | P0 |
| N7 | 工程能在干净 Ubuntu 环境按 README 构建 | 非功能 | `make && make test` | P1 |

### 1.3 现状量化与目标口径

本项目使用可核对的实机数据建立基线：Ubuntu 24.04.4、内核 7.0.0-38-generic、4 CPU、7.7 GiB 内存；PID 限定 I/O 烟测产生 1000 条事件，聚合得到 100.0 次写调用/秒和 409600.0 字节/秒，写延迟 P95 为 3007 ns；该轮丢失 0 条，loss_rate 为 0.00000000。采集器 `/usr/bin/time` 记录的最大 RSS 为 35284 KB。

### 1.4 可行性与范围边界

bpftrace 适合快速验证单一探针，但长期运行、固定 ABI、错误处理、测试和发布能力不足；本项目选择 libbpf CO-RE，代价是需要 clang、BTF 和 skeleton 生成步骤。首版不覆盖完整网络栈、容器多节点、分布式 Trace、在线深度学习训练和生产告警路由；先保证单机进程级 I/O 的采集、聚合、检测和证据闭环。

## 二、方案与架构设计

### 2.1 总体架构

```text
sys_enter/sys_exit read/write tracepoint
        -> eBPF per-thread timestamp map
        -> bounded Ring Buffer event
        -> libbpf collector
        -> 10-second PID/TGID aggregation
        -> median/MAD detector
        -> JSONL evidence and anomaly reason
```

内核态只负责选定 TGID、记录固定大小字段、写入 Ring Buffer 和统计丢失；用户态负责加载 CO-RE 对象、校验 ABI、转义 JSON、聚合窗口和模型推理。共享事件结构位于 `include/kpulse_event.h`，避免内核态与用户态结构漂移。输出文件使用 0600 权限并拒绝最终组件符号链接。

### 2.2 模块职责

| 模块 | 职责 | 输入 | 输出 |
|---|---|---|---|
| eBPF tracepoint | 捕获 read/write 完成与耗时 | syscall tracepoint | `kp_io_event` |
| libbpf collector | 加载、附加、解码、计数丢失 | BPF Ring Buffer | 原始 JSONL |
| aggregator | 类型/范围校验和 10 秒聚合 | 原始 JSONL | 窗口 JSONL |
| MAD detector | 训练中位数/MAD并解释偏离 | 窗口 JSONL | 异常 JSONL |

### 2.3 事件与窗口格式

`kp_io_event` 字段为 `ts_ns`、`duration_ns`、`ret`、`pid`、`tgid`、`uid`、`cpu`、`op`、`comm[16]`。窗口键为 `(window_start_ns, pid, tgid)`；指标包括 read/write 调用率、字节率、均值/P95 延迟和错误率。时间使用单调时钟，窗口大小为 10 秒。

### 2.4 技术选型与取舍

选择 libbpf CO-RE 而不是 bpftrace，是因为本项目需要固定事件 ABI、加载失败可诊断、最小权限说明、自动化测试和可复现部署。选择 tracepoint 而不是 kprobe，是为了减少内核内部符号耦合。选择 Ring Buffer 而不是 perf buffer，是为了简化单流事件所有权；用独立 BPF map 统计 reserve 失败。node_exporter 继续作为主机级补充，但不能替代进程级 syscall 归因。

## 三、实现与部署

### 3.1 环境与前置条件

实际验证环境为 Ubuntu 24.04.4、Linux 7.0.0-38-generic、x86_64、4 CPU、7.7 GiB RAM，BTF 文件 `/sys/kernel/btf/vmlinux` 存在。工具链版本为 clang 18.1.3、Go 1.22.2、libbpf 1.3.0、bpftool 7.7.0。

### 3.2 关键命令与配置

```bash
sudo apt install -y clang llvm libbpf-dev libelf-dev zlib1g-dev bpftool make python3-pytest
bpftool btf dump file /sys/kernel/btf/vmlinux format c > include/vmlinux.h
make clean && make
make test
sudo ./bin/kpulse-collector --pid <PID> --output ./var/events.jsonl
python3 detector/aggregate.py --input ./var/events.jsonl --output ./var/windows.jsonl
```

采集器默认必须指定 `--pid`；只有明确 `--all` 才进入系统级采集。输出文件使用 0600，打开时使用 `O_NOFOLLOW`，不读取文件内容、路径或命令行。

### 3.3 部署步骤

1. 安装 clang/LLVM、libbpf-dev、libelf-dev、bpftool、make 和 pytest。
2. 从当前内核 BTF 生成 `include/vmlinux.h`。
3. 使用 clang 编译 BPF 对象并用 bpftool 生成 libbpf skeleton。
4. 编译 C loader 和 JSON writer。
5. 运行 `make test`，确认 7 个测试通过。
6. 启动限定 PID 的 collector，停止后运行窗口聚合和检测器。

### 3.4 关键输出

执行结果一：Ubuntu 构建和测试输出为：

```text
python3 -m pytest -q tests
......                                                                   [100%]
7 passed in 0.06s
```

执行结果二：限定 PID 的 I/O 烟测输出为：

```text
kpulse collector stopped; events=1000 lost=0 loss_rate=0.00000000
1000 var/verified-events.jsonl
event_json=valid
write_bytes_rate=409600.0
write_calls_rate=100.0
write_latency_p95_ns=3007
```

## 四、测试与验证

### 4.1 测试方法

功能测试覆盖参数校验、事件 ABI、JSON 转义、负返回值和聚合范围校验。运行测试覆盖 BTF 生成、BPF 编译、skeleton 生成、loader 链接和用户态单元测试。运行验证使用一个延迟启动的 Python 写入进程，collector 只选择该 TGID，避免把采集器自身的输出写入反馈到观测结果。系统级短测只在显式 `--all` 下执行。

### 4.2 测试用例

| 编号 | 场景 | 输入/操作 | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| T1 | 构建 | `make clean && make` | 生成 loader | 成功 | 通过 |
| T2 | 单元测试 | `make test` | 全部通过 | 7 passed | 通过 |
| T3 | PID I/O | 目标进程写 1000 次 4096 字节 | 归因到目标 PID | 1000 条、100.0 calls/s | 通过 |
| T4 | JSON | `python3 -m json.tool` | 首事件可解析 | valid | 通过 |
| T5 | 丢失 | 查看退出日志 | loss 可见 | lost=0 | 通过 |
| T6 | 系统级烟测 | `--all` 0.5 秒 | 明确范围并输出事件 | 23 条、JSON valid | 通过 |
| T7 | 异常检测 | 10 倍读速率注入 | 报异常并解释 | reason=read_bytes_rate | 通过 |

### 4.3 量化指标

| 指标 | 实测值 | 口径 |
|---|---:|---|
| 构建测试 | 7 passed / 0 failed | Ubuntu pytest |
| PID 事件数 | 1000 | JSONL 行数 |
| 写调用率 | 100.0 calls/s | 10 秒窗口 |
| 写吞吐 | 409600.0 bytes/s | 非负 ret 求和 / 秒 |
| 写延迟 P95 | 3007 ns | 最近秩 P95 |
| 事件丢失率 | 0.00000000 | lost/(delivered+lost) |
| 最大 RSS | 35284 KB | `/usr/bin/time -f %M` |
| 低负载 system CPU | 0.01 s / 5.71 s | `/usr/bin/time` |

### 4.4 结论

当前 MVP 已证明从 eBPF tracepoint 到用户态 JSONL、窗口聚合和可解释检测的闭环可运行，且在两轮限定 PID 测试中未发生事件丢失。CPU 采样受内核 tick 分辨率影响，不能解释为零开销；正式性能结论还需要更长时间、多种负载和独立基线。内存压力测试、检测延迟和跨内核版本迁移应在下一轮实验中补齐。

## 五、总结、问题与展望

### 5.1 完成情况

已完成 eBPF read/write tracepoint 采集、共享事件 ABI、Ring Buffer 传输、PID 默认过滤、collector 自身排除、JSONL 输出、10 秒窗口聚合、MAD 异常检测、Ubuntu 编译和自动化测试。课程交付中最关键的“制造 I/O 变化并定位进程”已用 Python 写入负载验证：目标进程 `python3` 的 PID 被准确保留，窗口输出给出 409600.0 bytes/s 和 3007 ns P95。尚未完成的是内存压力实验、完整检测延迟测量、Isolation Forest 对比和 Web 面板。

### 5.2 问题与解决

问题：第一次系统级短测产生大量事件，并且 JSON 输出出现引号错误。

原因：collector 未排除自身 PID，且 JSON 字符串函数把开头引号写到了 stdout；系统级 read/write 事件量远大于单进程负载，容易污染实验。

解决：增加 `collector_tgid` 只读配置并在 eBPF 入口过滤；将 JSON writer 拆为可测试的 `collector/json.c`，所有字符写入同一个 FILE；默认要求 `--pid`，系统级模式必须显式 `--all`。修复后 PID 测试得到 1000 条有效 JSON 事件、丢失 0 条。

问题：首次编译时 `struct io_event` 与当前内核 `vmlinux.h` 的同名类型冲突。

原因：CO-RE 生成头包含内核已有类型。

解决：项目事件改为 `kp_io_event`，并抽取到共享 `include/kpulse_event.h`，内核态和用户态使用同一 ABI。

思考题：没有 root 权限怎么办？

回答：需要检查内核是否允许非 root 使用 BPF、进程是否获得 `CAP_BPF` 和 `CAP_PERFMON`，并由管理员配置最小权限服务账号；不应通过 setuid 或关闭安全策略解决。

思考题：eBPF 在旧内核上跑不起来怎么办？

回答：先检查 BTF、tracepoint 是否存在和 libbpf verifier 日志；若缺少 BTF，应提供匹配的内核 BTF 或升级内核。本项目不会静默退回更脆弱的 kprobe。

### 5.3 局限与改进

当前覆盖边界是单机 read/write syscall，不含块设备完整请求链、网络栈、容器多节点和分布式 Trace。采样频率过高、Ring Buffer 太小或内核版本不匹配都会污染结果。下一阶段应加入内存压力和调度等待 tracepoint，记录检测时间戳并计算 detection delay；随后用时间顺序切分评测 Isolation Forest，与 MAD 基线比较 Precision、Recall、F1、误报/小时。最后增加 Prometheus/Grafana 展示和一键部署脚本，同时保留 JSONL 作为可审计证据源。

