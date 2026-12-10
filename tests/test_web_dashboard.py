import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from scripts.web_dashboard import create_server


@pytest.fixture
def dashboard(tmp_path):
    run = tmp_path / "run-0mb"
    run.mkdir()
    (run / "experiment.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "parameters": {"memory_mb": 0},
                "collector": {"events": 10, "lost": 0, "loss_rate": 0.0},
                "resources": {"max_rss_kb": 35000, "system_seconds": 0.01},
                "summary": {"detection_delay_ms": 125.0, "anomalies": 1},
            }
        ),
        encoding="utf-8",
    )
    (run / "windows.jsonl").write_text(
        json.dumps(
            {
                "window_start_ns": 0,
                "window_duration_ns": 5_000_000_000,
                "write_bytes_rate": 4096.0,
                "write_latency_p95_ns": 1000,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (run / "anomalies.jsonl").write_text('{"anomaly":false}\n', encoding="utf-8")
    (run / "isolation_forest.jsonl").write_text('{"anomaly":true}\n', encoding="utf-8")
    (run / "comparison.json").write_text(
        json.dumps({"models": {"mad": {"metrics": {"f1": 0.5}}}}),
        encoding="utf-8",
    )

    server = create_server(tmp_path, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def test_dashboard_serves_summary_and_selected_run_without_raw_events(dashboard):
    with urlopen(dashboard) as response:
        html = response.read().decode("utf-8")
        assert response.headers["Content-Security-Policy"].startswith("default-src 'self'")
    assert "检测结果概览" in html

    with urlopen(f"{dashboard}/api/runs") as response:
        runs = json.load(response)

    assert runs[0]["memory_mb"] == 0
    assert runs[0]["events"] == 10
    assert "events.jsonl" not in json.dumps(runs)

    with urlopen(f"{dashboard}/api/run/run-0mb") as response:
        detail = json.load(response)

    assert detail["windows"][0]["write_bytes_rate"] == 4096.0
    assert detail["mad"][0]["anomaly"] is False
    assert detail["isolation_forest"][0]["anomaly"] is True
    assert detail["models"]["mad"]["metrics"]["f1"] == 0.5


def test_dashboard_rejects_path_traversal_and_mutating_methods(dashboard):
    with pytest.raises(HTTPError) as traversal:
        urlopen(f"{dashboard}/api/run/%2e%2e%2fREADME.md")
    assert traversal.value.code in (400, 404)

    request = Request(f"{dashboard}/api/runs", method="POST")
    with pytest.raises(HTTPError) as mutation:
        urlopen(request)
    assert mutation.value.code == 405


def test_dashboard_binds_only_to_loopback(tmp_path):
    with pytest.raises(ValueError, match="loopback"):
        create_server(tmp_path, host="0.0.0.0", port=0)
