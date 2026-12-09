# Controlled KPulse Experiment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide a reproducible Ubuntu experiment for memory pressure and I/O anomaly detection delay, with collector resource and event-loss measurements.

**Architecture:** Extend the existing Python workload to support a bounded memory phase and monotonic markers. Add a Python experiment runner that starts the PID-scoped collector under GNU `time`, runs the offline pipeline, parses measurements, and writes a machine-readable result per run. Update operations and testing documentation with commands and interpretation limits.

**Tech Stack:** Python 3 standard library, existing KPulse collector, GNU coreutils `timeout` and `/usr/bin/time`, existing JSONL aggregation and MAD detector.

---

### Task 1: Add bounded memory pressure and phase markers

**Files:**
- Modify: `scripts/demo_workload.py`

- [x] Add arguments for memory MiB and memory hold duration, validate them, allocate a bytearray, and touch one byte per page.
- [x] Emit monotonic memory phase and spike phase timestamps in the marker JSON.
- [x] Preserve existing defaults when memory pressure is disabled.

### Task 2: Add the experiment runner

**Files:**
- Create: `scripts/run_experiment.py`

- [x] Validate Linux dependencies and numeric arguments before starting processes.
- [x] Start the collector in explicit PID scope under `sudo timeout` and GNU `time -v`.
- [x] Start the workload, wait for collector readiness, then wait for both processes and run aggregation and MAD scoring.
- [x] Parse event loss and GNU time resource fields; write all artifacts and `experiment.json`.
- [x] Return nonzero and record a failed state when collection or analysis fails.

### Task 3: Document experiment operation and evidence

**Files:**
- Modify: `docs/operations.md`
- Modify: `docs/testing.md`
- Modify: `docs/development-plan.md`

- [x] Document reproducible commands for 0, 128, and 512 MiB runs.
- [x] Explain detection delay calculation, RSS/CPU fields, event loss, and host-specific measurement limits.
- [x] Mark Ubuntu execution as required before reporting measured results.
