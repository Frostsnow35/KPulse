#ifndef KPULSE_EVENT_H
#define KPULSE_EVENT_H

typedef unsigned long long kp_u64;
typedef long long kp_s64;
typedef unsigned int kp_u32;
typedef unsigned char kp_u8;

struct kp_io_event {
    kp_u64 ts_ns;
    kp_u64 duration_ns;
    kp_s64 ret;
    kp_u32 pid;
    kp_u32 tgid;
    kp_u32 uid;
    kp_u32 cpu;
    kp_u8 op;
    kp_u8 duration_valid;
    char comm[16];
};

#endif
