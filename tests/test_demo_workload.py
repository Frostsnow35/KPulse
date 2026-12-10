import json
import os
import threading
import time

from scripts.demo_workload import run


def test_workload_waits_for_collector_gate_before_phase_markers(tmp_path):
    gate = tmp_path / "collector-ready"
    marker = tmp_path / "marker.json"
    workload = threading.Thread(
        target=run,
        args=(tmp_path / "workload.bin", marker, 0.05, 0.05, 0.01),
        kwargs={"start_gate": gate, "gate_timeout_seconds": 2},
    )

    workload.start()
    time.sleep(0.1)
    assert not marker.exists()

    gate.touch()
    workload.join(timeout=2)

    assert not workload.is_alive()
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["workload_pid"] == os.getpid()
    assert data["workload_start_ns"] <= data["spike_start_ns"] < data["spike_end_ns"]
    assert data["baseline_write_calls"] > 0
    assert data["spike_write_calls"] > 0
    assert data["expected_write_calls"] == (
        data["baseline_write_calls"] + data["spike_write_calls"] + data["marker_write_calls"]
    )
