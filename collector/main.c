#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include <bpf/libbpf.h>
#include "io.skel.h"
#include "json.h"
#include "../include/kpulse_event.h"

static volatile sig_atomic_t exiting;
static FILE *output;
static unsigned long long events_seen;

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
            "{\"ts_ns\":%llu,\"duration_ns\":%llu,\"ret\":%lld,\"pid\":%u,\"tgid\":%u,\"uid\":%u,\"cpu\":%u,\"op\":%u,\"comm\":",
            event->ts_ns, event->duration_ns, event->ret, event->pid,
            event->tgid, event->uid, event->cpu, event->op);
    write_json_string(output, event->comm);
    fputs("}\n", output);
    events_seen++;
    return 0;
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
    }
    __u32 key = 0;
    __u64 lost = 0;
    if (bpf_map__lookup_elem(skel->maps.lost_events, &key, sizeof(key), &lost, sizeof(lost), 0) != 0)
        fprintf(stderr, "could not read lost-event counter: %s\n", strerror(errno));
    double loss_rate = events_seen + lost ? (double)lost / (double)(events_seen + lost) : 0.0;
    fprintf(stderr, "kpulse collector stopped; events=%llu lost=%llu loss_rate=%.8f\n",
            events_seen, lost, loss_rate);
    ring_buffer__free(ring);
    io_bpf__destroy(skel);
    fclose(output);
    return err < 0 ? EXIT_FAILURE : EXIT_SUCCESS;
}

