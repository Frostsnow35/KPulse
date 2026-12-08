# KernelPulse

KernelPulse is a minimal eBPF-based observability and AI anomaly detection platform for AI infrastructure. It collects a small set of Linux signals, converts them to JSON metrics, and uses a Python API to flag unusual numeric values. The scaffold runs locally with sample data; live collection is optional and requires Linux, bpftrace, and root privileges.

## Architecture

```text
eBPF / bpftrace collector -> JSON metrics -> Python anomaly detector -> API / CLI
```

The collector emits newline-delimited JSON. The FastAPI service accepts metrics at `POST /ingest` and serves detected anomalies at `GET /anomalies`. IsolationForest scores a metric against its earlier observations; a metric is reported as warming up until it has enough history.

## Quickstart

Requires Python 3.10+ and `make`. From the repository root:

```sh
make setup
make test
make run-api
```

In another terminal, replay the bundled mock metrics into the API:

```sh
make replay
```

The replay script prints each API response. To inspect anomalies directly:

```sh
curl http://127.0.0.1:8000/anomalies
```

By default the collector uses mock mode if bpftrace or root privileges are unavailable. To run a live collector directly, use `sudo python -m collector.collect --mode bpftrace --script disk_io --duration 10`; choose `tcp_retransmits` for TCP events. `python -m collector.collect --mode mock` explicitly replays the sample metrics.

## Roadmap

1. **Starter (current):** bpftrace examples, mock replay, in-memory API, and basic anomaly scoring.
2. **Reliable collection:** enrich event schemas, add configurable collection and metric validation, and improve detector evaluation.
3. **AI infrastructure integrations:** add workload-aware signals and optional integrations for production deployment environments.

See [docs/architecture.md](docs/architecture.md) and [docs/roadmap.md](docs/roadmap.md) for details.
