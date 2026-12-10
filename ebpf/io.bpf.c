#include "vmlinux.h"
#include "../include/kpulse_event.h"
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>

char LICENSE[] SEC("license") = "GPL";
const volatile __u32 target_tgid;
const volatile __u32 collector_tgid;
enum io_op { IO_READ = 0, IO_WRITE = 1 };

struct io_key { __u32 pid; __u32 tgid; __u8 op; __u8 pad[3]; };
struct io_trace_stats {
    __u64 read_enter;
    __u64 write_enter;
    __u64 read_exit;
    __u64 write_exit;
    __u64 unmatched_exit;
    __u64 map_update_fail;
    __u64 ringbuf_reserve_fail;
    __u64 read_enter_raw;
    __u64 write_enter_raw;
    __u64 read_exit_raw;
    __u64 write_exit_raw;
    __u64 unmatched_write_exit;
};
struct {
    __uint(type, BPF_MAP_TYPE_HASH);
    __uint(max_entries, 16384);
    __type(key, struct io_key);
    __type(value, __u64);
} starts SEC(".maps");
struct {
    __uint(type, BPF_MAP_TYPE_RINGBUF);
    __uint(max_entries, 1 << 24);
} events SEC(".maps");
struct {
    __uint(type, BPF_MAP_TYPE_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, __u64);
} lost_events SEC(".maps");
struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct io_trace_stats);
} trace_stats SEC(".maps");

/* Cross-check counters kept in a plain (shared) array map. Increments here are
 * atomic across CPUs, so they must agree with the per-CPU sums if both the
 * programs and the per-CPU accounting are healthy. */
struct io_probe_counts {
    __u64 read_enter_hits;
    __u64 write_enter_hits;
    __u64 read_exit_hits;
    __u64 write_exit_hits;
};
struct {
    __uint(type, BPF_MAP_TYPE_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct io_probe_counts);
} probe_counts SEC(".maps");

static __always_inline void probe_enter(__u8 op)
{
    __u32 key = 0;
    struct io_probe_counts *probe = bpf_map_lookup_elem(&probe_counts, &key);
    if (!probe)
        return;
    if (op == IO_READ)
        __sync_fetch_and_add(&probe->read_enter_hits, 1);
    else
        __sync_fetch_and_add(&probe->write_enter_hits, 1);
}

static __always_inline void probe_exit(__u8 op)
{
    __u32 key = 0;
    struct io_probe_counts *probe = bpf_map_lookup_elem(&probe_counts, &key);
    if (!probe)
        return;
    if (op == IO_READ)
        __sync_fetch_and_add(&probe->read_exit_hits, 1);
    else
        __sync_fetch_and_add(&probe->write_exit_hits, 1);
}

static __always_inline void count_lost_event(void)
{
    __u32 key = 0;
    __u64 *count = bpf_map_lookup_elem(&lost_events, &key);
    if (count)
        __sync_fetch_and_add(count, 1);
}

static __always_inline struct io_trace_stats *get_trace_stats(void)
{
    __u32 key = 0;
    return bpf_map_lookup_elem(&trace_stats, &key);
}

static __always_inline bool is_target(void)
{
    __u32 tgid = (__u32)(bpf_get_current_pid_tgid() >> 32);
    if (tgid == collector_tgid)
        return false;
    return !target_tgid || tgid == target_tgid;
}

static __always_inline int io_enter(__u8 op)
{
    probe_enter(op);
    struct io_trace_stats *stats = get_trace_stats();
    if (stats) {
        if (op == IO_READ)
            __sync_fetch_and_add(&stats->read_enter_raw, 1);
        else
            __sync_fetch_and_add(&stats->write_enter_raw, 1);
    }
    if (!is_target())
        return 0;
    if (stats) {
        if (op == IO_READ)
            __sync_fetch_and_add(&stats->read_enter, 1);
        else
            __sync_fetch_and_add(&stats->write_enter, 1);
    }
    __u64 pid_tgid = bpf_get_current_pid_tgid();
    struct io_key key = { .pid = (__u32)pid_tgid, .tgid = (__u32)(pid_tgid >> 32), .op = op };
    __u64 now = bpf_ktime_get_ns();
    if (bpf_map_update_elem(&starts, &key, &now, BPF_ANY) != 0) {
        if (stats)
            __sync_fetch_and_add(&stats->map_update_fail, 1);
        count_lost_event();
    }
    return 0;
}

static __always_inline int io_exit(__s64 ret, __u8 op)
{
    probe_exit(op);
    struct io_trace_stats *stats = get_trace_stats();
    if (stats) {
        if (op == IO_READ)
            __sync_fetch_and_add(&stats->read_exit_raw, 1);
        else
            __sync_fetch_and_add(&stats->write_exit_raw, 1);
    }
    if (!is_target())
        return 0;
    if (stats) {
        if (op == IO_READ)
            __sync_fetch_and_add(&stats->read_exit, 1);
        else
            __sync_fetch_and_add(&stats->write_exit, 1);
    }
    __u64 pid_tgid = bpf_get_current_pid_tgid();
    struct io_key key = { .pid = (__u32)pid_tgid, .tgid = (__u32)(pid_tgid >> 32), .op = op };
    __u64 now = bpf_ktime_get_ns();
    __u64 *start = bpf_map_lookup_elem(&starts, &key);
    bool matched = start != NULL;
    __u64 start_ns = matched ? *start : now;
    if (!matched) {
        if (stats) {
            __sync_fetch_and_add(&stats->unmatched_exit, 1);
            if (op == IO_WRITE)
                __sync_fetch_and_add(&stats->unmatched_write_exit, 1);
        }
    }
    struct kp_io_event *event = bpf_ringbuf_reserve(&events, sizeof(*event), 0);
    if (matched)
        bpf_map_delete_elem(&starts, &key);
    if (!event) {
        if (stats)
            __sync_fetch_and_add(&stats->ringbuf_reserve_fail, 1);
        count_lost_event();
        return 0;
    }
    event->ts_ns = now;
    event->duration_ns = matched ? now - start_ns : 0;
    event->duration_valid = matched;
    event->ret = ret;
    event->pid = (__u32)pid_tgid;
    event->tgid = (__u32)(pid_tgid >> 32);
    event->uid = (__u32)bpf_get_current_uid_gid();
    event->cpu = bpf_get_smp_processor_id();
    event->op = op;
    bpf_get_current_comm(event->comm, sizeof(event->comm));
    bpf_ringbuf_submit(event, 0);
    return 0;
}

#if !defined(KPULSE_TRACEPOINT) && !defined(KPULSE_RAW_TP)
/* Default: fentry/fexit on the syscall wrappers. They attach through BPF
 * trampolines (one bpf_link per program), so there are no per-CPU perf events
 * to throttle or silently drop. */
SEC("fentry/__x64_sys_read")
int BPF_PROG(trace_read_entry) { return io_enter(IO_READ); }
SEC("fexit/__x64_sys_read")
int BPF_PROG(trace_read_exit, struct pt_regs *regs, long ret) { return io_exit(ret, IO_READ); }
SEC("fentry/__x64_sys_write")
int BPF_PROG(trace_write_entry) { return io_enter(IO_WRITE); }
SEC("fexit/__x64_sys_write")
int BPF_PROG(trace_write_exit, struct pt_regs *regs, long ret) { return io_exit(ret, IO_WRITE); }
#elif defined(KPULSE_RAW_TP)
/* Raw tracepoints attach through a single bpf_link each: no per-CPU perf
 * events, no perf ring buffer, so a slow/overflowing consumer can never
 * throttle the probes. Cost: every syscall passes through the filter. */
#define KP_NR_READ 0
#define KP_NR_WRITE 1

SEC("raw_tracepoint/sys_enter")
int trace_sys_enter(struct bpf_raw_tracepoint_args *ctx)
{
    long id = (long)ctx->args[1];
    if (id == KP_NR_WRITE)
        return io_enter(IO_WRITE);
    if (id == KP_NR_READ)
        return io_enter(IO_READ);
    return 0;
}

SEC("raw_tracepoint/sys_exit")
int trace_sys_exit(struct bpf_raw_tracepoint_args *ctx)
{
    /* raw tracepoint args are scalars, so the syscall id has to be copied out
     * of the saved pt_regs by hand. */
    unsigned long regs = (unsigned long)ctx->args[0];
    long id = 0;
    long ret = (long)ctx->args[1];
    bpf_probe_read_kernel(&id, sizeof(id),
                          (void *)(regs + __builtin_offsetof(struct pt_regs, orig_ax)));
    if (id == KP_NR_WRITE)
        return io_exit(ret, IO_WRITE);
    if (id == KP_NR_READ)
        return io_exit(ret, IO_READ);
    return 0;
}
#elif defined(KPULSE_TRACEPOINT)
/* Legacy path: SEC("tracepoint/...") is attached by libbpf through one
 * perf_event per CPU. Under write bursts those perf events stop invoking the
 * program (measured: 63% of entries lost) while the kernel keeps firing the
 * tracepoint, which is what made long captures look "complete but empty".
 * Keep it only for comparison. */
SEC("tracepoint/syscalls/sys_enter_read")
int trace_enter_read(void *ctx) { return io_enter(IO_READ); }
SEC("tracepoint/syscalls/sys_exit_read")
int trace_exit_read(struct trace_event_raw_sys_exit *ctx) { return io_exit(ctx->ret, IO_READ); }
SEC("tracepoint/syscalls/sys_enter_write")
int trace_enter_write(void *ctx) { return io_enter(IO_WRITE); }
SEC("tracepoint/syscalls/sys_exit_write")
int trace_exit_write(struct trace_event_raw_sys_exit *ctx) { return io_exit(ctx->ret, IO_WRITE); }
#endif
