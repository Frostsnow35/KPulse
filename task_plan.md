# KPulse 项目实施计划

## 目标
构建一个可审计、可复现的单机 eBPF 系统可观测性与 AI 异常检测平台 MVP，并完成课程报告与工程文档。

## 架构
内核侧使用 libbpf CO-RE eBPF 程序，从稳定 tracepoint 采集进程 I/O 事件，经 Ring Buffer 传给用户态 Go collector；collector 负责权限边界、解码、窗口聚合和 JSONL 输出；Python 检测器读取窗口数据，使用 MAD 基线与 Isolation Forest 生成异常分数和解释。课程报告只引用真实执行结果。

## 阶段
- [x] 阶段 1：本地仓库、课程资料和远程连接确认
- [x] 阶段 2：Ubuntu 内核、BTF、bpftool、libbpf 环境确认
- [ ] 阶段 3：工程契约、目录结构和文档初始化
- [ ] 阶段 4：内核事件采集器与用户态 collector
- [ ] 阶段 5：窗口聚合、指标导出和异常检测基线
- [ ] 阶段 6：异常注入、性能与安全性验证
- [ ] 阶段 7：课程报告、README、部署脚本与最终验收

## MVP 范围
- 进程级 read/write 系统调用完成事件
- 每进程窗口级调用数、字节数、延迟均值/P95
- Ring Buffer 丢失计数
- JSONL 指标输出
- MAD 基线异常分数与进程定位
- 空载、I/O 压力、内存压力测试记录

## 安全边界
- eBPF 只使用 tracepoint，不读取任意内核地址，不执行危险 helper。
- 事件字段最小化：时间戳、PID/TGID、UID、CPU、操作类型、返回值、耗时、comm。
- 采集器默认需要 BPF/Perf 权限；不通过 setuid 提权。
- 用户态输入采用长度限制和结构化解析；输出不包含命令行、文件内容或凭据。

## 当前环境阻塞
- Ubuntu 缺 clang/Go/libbpf 开发头文件。
- sudo 需要在 SSH 交互终端输入密码，安装阶段会单独执行。
