# Testing

## Functional cases

| ID | Scenario | Expected evidence |
|---|---|---|
| T1 | Empty output path parent | Clear error and non-zero exit |
| T2 | Decode valid event | Exact PID/op/return/duration preserved |
| T3 | Decode negative return | Counted as error and bytes remain zero |
| T4 | Ring-buffer loss callback | Lost counter increments |
| T5 | I/O stress | Process-level rates and latency change |
| T6 | Detector baseline | Normal rows remain below threshold |
| T7 | Detector injection | Injected spike is detected and explained |

## Performance evidence
Record collector CPU%, RSS, event loss rate, and detector latency. Do not claim a target until measured on the Ubuntu VM. Use the same workload for baseline and treatment and keep the window size fixed at 10 seconds.
