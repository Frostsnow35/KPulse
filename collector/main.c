#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include <bpf/libbpf.h>
#include "io.skel.h"
#include "json.h"
#include "../include/kpulse_event.h"

static volatile sig_atomic_t exiting;
static FILE *output;
static unsigned long long events_seen;
#define MAX_SHUTDOWN_DRAIN_BATCHES 16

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

static void on_signal(int signo)
{
    (void)signo;
    exiting = 1;
}

static int handle_event(void *ctx, void *data, size_t size)
{
    (void)ctx;
    if (size != sizeof(struct kp_io_event)) {
        fprintf(stderr, "rejecting unexpected event size: %zu\n", size);
        return 0;
    }
    const struct kp_io_event *event = data;
    fprintf(output,
            "{\"ts_ns\":%llu,\"duration_ns\":%llu,\"duration_valid\":%s,\"ret\":%lld,\"pid\":%u,\"tgid\":%u,\"uid\":%u,\"cpu\":%u,\"op\":%u,\"comm\":",
            (unsigned long long)event->ts_ns,
            (unsigned long long)event->duration_ns,
            event->duration_valid ? "true" : "false",
            (long long)event->ret,
            (unsigned)event->pid,
            (unsigned)event->tgid,
            (unsigned)event->uid,
            (unsigned)event->cpu,
            (unsigned)event->op);
    write_json_string(output, event->comm);
    fputs("}\n", output);
    events_seen++;
    return 0;
}

static void report_tracepoint_counters(const struct io_bpf *skel)
{
    int possible_cpus = libbpf_num_possible_cpus();
    if (possible_cpus <= 0) {
        fprintf(stderr, "could not determine possible CPUs for tracepoint counters\n");
        return;
    }

    struct io_trace_stats *per_cpu = calloc((size_t)possible_cpus, sizeof(*per_cpu));
    if (!per_cpu) {
        fprintf(stderr, "could not allocate tracepoint counter buffer\n");
        return;
    }
    __u32 key = 0;
    int err = bpf_map__lookup_elem(
        skel->maps.trace_stats,
        &key,
        sizeof(key),
        per_cpu,
        sizeof(*per_cpu) * (size_t)possible_cpus,
        0
    );
    if (err) {
        fprintf(stderr, "could not read tracepoint counters: %d\n", err);
        free(per_cpu);
        return;
    }

    struct io_trace_stats total = {0};
    for (int cpu = 0; cpu < possible_cpus; cpu++) {
        total.read_enter += per_cpu[cpu].read_enter;
        total.write_enter += per_cpu[cpu].write_enter;
        total.read_exit += per_cpu[cpu].read_exit;
        total.write_exit += per_cpu[cpu].write_exit;
        total.unmatched_exit += per_cpu[cpu].unmatched_exit;
        total.map_update_fail += per_cpu[cpu].map_update_fail;
        total.ringbuf_reserve_fail += per_cpu[cpu].ringbuf_reserve_fail;
        total.read_enter_raw += per_cpu[cpu].read_enter_raw;
        total.write_enter_raw += per_cpu[cpu].write_enter_raw;
        total.read_exit_raw += per_cpu[cpu].read_exit_raw;
        total.write_exit_raw += per_cpu[cpu].write_exit_raw;
        total.unmatched_write_exit += per_cpu[cpu].unmatched_write_exit;
    }
    free(per_cpu);
    fprintf(stderr,
            "kpulse tracepoint counters; read_enter=%llu write_enter=%llu "
            "read_exit=%llu write_exit=%llu unmatched_exit=%llu "
            "map_update_fail=%llu ringbuf_reserve_fail=%llu "
            "write_enter_raw=%llu write_exit_raw=%llu unmatched_write_exit=%llu\n",
            (unsigned long long)total.read_enter,
            (unsigned long long)total.write_enter,
            (unsigned long long)total.read_exit,
            (unsigned long long)total.write_exit,
            (unsigned long long)total.unmatched_exit,
            (unsigned long long)total.map_update_fail,
            (unsigned long long)total.ringbuf_reserve_fail,
            (unsigned long long)total.write_enter_raw,
            (unsigned long long)total.write_exit_raw,
            (unsigned long long)total.unmatched_write_exit);
}

static void report_probe_counts(const struct io_bpf *skel)
{
    struct {
        __u64 read_enter_hits;
        __u64 write_enter_hits;
        __u64 read_exit_hits;
        __u64 write_exit_hits;
    } counts = {0};
    __u32 key = 0;
    if (bpf_map__lookup_elem(skel->maps.probe_counts, &key, sizeof(key), &counts, sizeof(counts), 0) != 0) {
        fprintf(stderr, "kpulse probe counts; read failed\n");
        return;
    }
    fprintf(stderr,
            "kpulse probe counts; write_enter_hits=%llu write_exit_hits=%llu\n",
            (unsigned long long)counts.write_enter_hits,
            (unsigned long long)counts.write_exit_hits);
}

static int parse_args(int argc, char **argv, const char **path, __u32 *target_tgid)
{
    int selection_seen = 0;
    *path = "./var/events.jsonl";
    *target_tgid = 0;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--output") == 0 && i + 1 < argc) {
            *path = argv[++i];
        } else if (strcmp(argv[i], "--pid") == 0 && i + 1 < argc) {
            char *end = NULL;
            errno = 0;
            unsigned long value = strtoul(argv[++i], &end, 10);
            if (errno || !end || *end || value == 0 || value > UINT32_MAX) {
                fprintf(stderr, "invalid PID\n");
                return -1;
            }
            *target_tgid = (__u32)value;
            if (selection_seen++) {
                fprintf(stderr, "choose exactly one of --pid or --all\n");
                return -1;
            }
        } else if (strcmp(argv[i], "--all") == 0) {
            if (selection_seen++) {
                fprintf(stderr, "choose exactly one of --pid or --all\n");
                return -1;
            }
        } else {
            fprintf(stderr, "usage: %s (--pid PID | --all) [--output PATH]\n", argv[0]);
            return -1;
        }
    }
    if (!selection_seen) {
        fprintf(stderr, "select a process with --pid PID or explicitly request system-wide capture with --all\n");
        return -1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    const char *path;
    __u32 target_tgid;
    if (parse_args(argc, argv, &path, &target_tgid) != 0)
        return EXIT_FAILURE;

    umask(0077);
    int fd = open(path, O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) {
        fprintf(stderr, "open %s: %s\n", path, strerror(errno));
        return EXIT_FAILURE;
    }
    output = fdopen(fd, "a");
    if (!output) {
        fprintf(stderr, "fdopen %s: %s\n", path, strerror(errno));
        close(fd);
        return EXIT_FAILURE;
    }

    struct sigaction action = { .sa_handler = on_signal };
    sigemptyset(&action.sa_mask);
    sigaction(SIGINT, &action, NULL);
    sigaction(SIGTERM, &action, NULL);
    libbpf_set_strict_mode(LIBBPF_STRICT_ALL);

    struct io_bpf *skel = io_bpf__open();
    if (!skel) {
        fprintf(stderr, "failed to open BPF skeleton\n");
        fclose(output);
        return EXIT_FAILURE;
    }
    skel->rodata->target_tgid = target_tgid;
    skel->rodata->collector_tgid = (__u32)getpid();
    int err = io_bpf__load(skel);
    if (err) {
        fprintf(stderr, "failed to load BPF; inspect verifier output (error=%d)\n", err);
        io_bpf__destroy(skel);
        fclose(output);
        return EXIT_FAILURE;
    }
    err = io_bpf__attach(skel);
    if (err) {
        fprintf(stderr, "failed to attach syscall tracepoints (error=%d)\n", err);
        io_bpf__destroy(skel);
        fclose(output);
        return EXIT_FAILURE;
    }
    struct ring_buffer *ring = ring_buffer__new(bpf_map__fd(skel->maps.events), handle_event, NULL, NULL);
    if (!ring) {
        fprintf(stderr, "failed to create ring buffer\n");
        io_bpf__destroy(skel);
        fclose(output);
        return EXIT_FAILURE;
    }

    fprintf(stderr, "kpulse collector running; scope=%s; output=%s\n",
            target_tgid ? "pid-filtered" : "system-wide", path);
    struct timespec started;
    clock_gettime(CLOCK_MONOTONIC, &started);
    double next_report = 5.0;
    while (!exiting) {
        err = ring_buffer__poll(ring, 250);
        if (err == -EINTR) {
            err = 0;
            break;
        }
        if (err < 0) {
            fprintf(stderr, "ring buffer poll failed: %d\n", err);
            break;
        }
        if (fflush(output) != 0) {
            fprintf(stderr, "output flush failed: %s\n", strerror(errno));
            err = -errno;
            break;
        }
        struct timespec now_ts;
        clock_gettime(CLOCK_MONOTONIC, &now_ts);
        double elapsed = (double)(now_ts.tv_sec - started.tv_sec) +
                         (double)(now_ts.tv_nsec - started.tv_nsec) / 1e9;
        if (elapsed >= next_report) {
            fprintf(stderr, "kpulse progress t=%.1fs events=%llu\n",
                    elapsed, (unsigned long long)events_seen);
            report_tracepoint_counters(skel);
            report_probe_counts(skel);
            next_report += 5.0;
        }
    }
    for (int batch = 0; batch < MAX_SHUTDOWN_DRAIN_BATCHES; batch++) {
        int consumed = ring_buffer__consume(ring);
        if (consumed <= 0) {
            if (consumed < 0)
                fprintf(stderr, "ring buffer shutdown drain failed: %d\n", consumed);
            break;
        }
    }
    if (fflush(output) != 0)
        fprintf(stderr, "final output flush failed: %s\n", strerror(errno));
    __u32 key = 0;
    __u64 lost = 0;
    if (bpf_map__lookup_elem(skel->maps.lost_events, &key, sizeof(key), &lost, sizeof(lost), 0) != 0)
        fprintf(stderr, "could not read lost-event counter: %s\n", strerror(errno));
    double loss_rate = events_seen + lost ? (double)lost / (double)(events_seen + lost) : 0.0;
    fprintf(stderr, "kpulse collector stopped; events=%llu lost=%llu loss_rate=%.8f\n",
            events_seen, lost, loss_rate);
    report_tracepoint_counters(skel);
    report_probe_counts(skel);
    ring_buffer__free(ring);
    io_bpf__destroy(skel);
    fclose(output);
    return err < 0 ? EXIT_FAILURE : EXIT_SUCCESS;
}

