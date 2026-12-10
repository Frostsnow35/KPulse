.RECIPEPREFIX := >
CC ?= cc
CLANG ?= clang
BPFTOOL ?= bpftool
CFLAGS ?= -O2 -g -Wall -Wextra -Werror
BPF_CFLAGS = -O2 -g -target bpf -D__TARGET_ARCH_x86 -Iinclude -Wno-missing-declarations
ifeq ($(RAW_TP),1)
BPF_CFLAGS += -DKPULSE_RAW_TP
endif
ifeq ($(TRACEPOINT),1)
BPF_CFLAGS += -DKPULSE_TRACEPOINT
endif
LDLIBS = -lbpf -lelf -lz
.PHONY: all clean test
all: bin/kpulse-collector
include/vmlinux.h:
>mkdir -p include
>$(BPFTOOL) btf dump file /sys/kernel/btf/vmlinux format c > $@
ebpf/io.bpf.o: ebpf/io.bpf.c include/vmlinux.h include/kpulse_event.h
>$(CLANG) $(BPF_CFLAGS) -c $< -o $@
ebpf/io.skel.h: ebpf/io.bpf.o
>$(BPFTOOL) gen skeleton $< > $@
bin/kpulse-collector: collector/main.c collector/json.c collector/json.h ebpf/io.skel.h include/kpulse_event.h
>mkdir -p bin
>$(CC) $(CFLAGS) -Iebpf -Iinclude collector/main.c collector/json.c -o $@ $(LDLIBS)
clean:
>rm -f ebpf/io.bpf.o ebpf/io.skel.h include/vmlinux.h bin/kpulse-collector
test:
>python3 -m pytest -q tests
