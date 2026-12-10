#include "vmlinux.h"
#include "../include/kpulse_event.h"
#include <bpf/bpf_helpers.h>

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
    if (!is_target())
        return 0;
    struct io_trace_stats *stats = get_trace_stats();
    if (stats) {
        if (op == IO_READ)
            __sync_fetch_and_add(&stats->read_enter, 1);
        else
            __sync_fetch_and_add(&stats->write_enter, 1);
    }
    __u64 pid_tgid = bpf_get_current_pid_tgid();
    struct io_key key = { .pid = (__u32)pid_tgid, .tgid = (__u32)(pid_tgid >> 32), .op = op };
    __u64 now = bpf_ktime_get_ns();
    if (bpf_map_update_elem(&starts, &key, &now, BPF_ANY) != 0 && stats)
        __sync_fetch_and_add(&stats->map_update_fail, 1);
    return 0;
}

static __always_inline int io_exit(__s64 ret, __u8 op)
{
    if (!is_target())
        return 0;
    struct io_trace_stats *stats = get_trace_stats();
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
        if (stats)
            __sync_fetch_and_add(&stats->unmatched_exit, 1);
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

SEC("tracepoint/syscalls/sys_enter_read")
int trace_enter_read(void *ctx) { return io_enter(IO_READ); }
SEC("tracepoint/syscalls/sys_exit_read")
int trace_exit_read(struct trace_event_raw_sys_exit *ctx) { return io_exit(ctx->ret, IO_READ); }
SEC("tracepoint/syscalls/sys_enter_write")
int trace_enter_write(void *ctx) { return io_enter(IO_WRITE); }
SEC("tracepoint/syscalls/sys_exit_write")
int trace_exit_write(struct trace_event_raw_sys_exit *ctx) { return io_exit(ctx->ret, IO_WRITE); }
