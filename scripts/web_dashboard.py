#!/usr/bin/env python3
"""Serve a read-only, loopback-only KPulse experiment dashboard."""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
import socket
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit


RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
WINDOW_FIELDS = (
    "window_start_ns",
    "window_duration_ns",
    "pid",
    "tgid",
    "read_bytes_rate",
    "write_bytes_rate",
    "read_latency_p95_ns",
    "write_latency_p95_ns",
    "anomaly",
    "anomaly_score",
    "reason",
    "ground_truth_anomaly",
)
MODEL_NAMES = ("mad", "isolation_forest")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}
MAX_JSONL_BYTES = 2 * 1024 * 1024
MAX_WINDOW_ROWS = 2000


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        return {}
    if path.stat().st_size > MAX_JSONL_BYTES:
        raise ValueError(f"{path.name} exceeds the dashboard size limit")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return value


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file() or path.is_symlink():
        return []
    if path.stat().st_size > MAX_JSONL_BYTES:
        raise ValueError(f"{path.name} exceeds the dashboard size limit")
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path.name}:{line_number} must be a JSON object")
            if len(rows) >= MAX_WINDOW_ROWS:
                raise ValueError(f"{path.name} exceeds the dashboard row limit")
            rows.append({key: row[key] for key in WINDOW_FIELDS if key in row})
    return rows


def _model_metrics(comparison: dict[str, Any], model: str) -> dict[str, Any]:
    return (comparison.get("models") or {}).get(model) or {}


def _failure_reason(experiment: dict[str, Any]) -> str | None:
    error = str(experiment.get("error") or "").lower()
    if "capture mismatch" in error:
        return "工作负载写调用与 tracepoint 计数不一致"
    if "no labeled spike windows" in error:
        return "采集窗口未覆盖 I/O 注入时段"
    if "baseline must end before" in error:
        return "基线窗口与注入阶段重叠"
    if "requires at least" in error and "windows" in error:
        return "有效窗口数量不足"
    if "collector exited before becoming ready" in error:
        return "采集器未就绪，实验未开始"
    return "实验或检测流程未完成" if error else None


def _run_path(data_dir: Path, run_id: str) -> Path:
    if not RUN_ID_RE.fullmatch(run_id) or run_id in (".", ".."):
        raise ValueError("invalid run identifier")
    run_dir = data_dir / run_id
    if run_dir.is_symlink() or not run_dir.is_dir():
        raise FileNotFoundError("run not found")
    resolved = run_dir.resolve(strict=True)
    if resolved.parent != data_dir:
        raise ValueError("run path escapes the data directory")
    return resolved


def _summary_row(data_dir: Path, run_id: str) -> dict[str, Any]:
    run_dir = _run_path(data_dir, run_id)
    experiment = _read_json(run_dir / "experiment.json")
    comparison = experiment.get("comparison") or _read_json(run_dir / "comparison.json")
    models = {name: _model_metrics(comparison, name) for name in MODEL_NAMES}
    collector = experiment.get("collector") or {}
    resources = experiment.get("resources") or {}
    capture = experiment.get("capture") or {}
    params = experiment.get("parameters") or {}
    return {
        "id": run_id,
        "status": experiment.get("status", "unknown"),
        "failure_reason": _failure_reason(experiment),
        "memory_mb": params.get("memory_mb"),
        "events": collector.get("events"),
        "lost": collector.get("lost"),
        "loss_rate": collector.get("loss_rate"),
        "capture_ratio": capture.get("coverage_ratio"),
        "max_rss_kb": resources.get("max_rss_kb"),
        "system_seconds": resources.get("system_seconds"),
        "mad_f1": (models["mad"].get("metrics") or {}).get("f1"),
        "isolation_forest_f1": (models["isolation_forest"].get("metrics") or {}).get("f1"),
        "mad_delay_ms": models["mad"].get("detection_delay_ms"),
        "isolation_forest_delay_ms": models["isolation_forest"].get("detection_delay_ms"),
    }


def _run_detail(data_dir: Path, run_id: str) -> dict[str, Any]:
    run_dir = _run_path(data_dir, run_id)
    experiment = _read_json(run_dir / "experiment.json")
    comparison = experiment.get("comparison") or _read_json(run_dir / "comparison.json")
    marker = experiment.get("marker") or _read_json(run_dir / "marker.json")
    windows = _read_jsonl(run_dir / "windows.jsonl")
    mad_rows = _read_jsonl(run_dir / "anomalies.jsonl")
    if_rows = _read_jsonl(run_dir / "isolation_forest.jsonl")
    start_ns = marker.get("workload_start_ns")
    for rows in (windows, mad_rows, if_rows):
        for row in rows:
            window_start = row.get("window_start_ns")
            if isinstance(start_ns, int) and isinstance(window_start, int):
                row["relative_seconds"] = (window_start - start_ns) / 1_000_000_000

    def phase_seconds(field: str) -> float | None:
        value = marker.get(field)
        if not isinstance(value, int) or not isinstance(start_ns, int):
            return None
        return (value - start_ns) / 1_000_000_000

    return {
        "run": _summary_row(data_dir, run_id),
        "parameters": experiment.get("parameters") or {},
        "capture": experiment.get("capture") or {},
        "collector": experiment.get("collector") or {},
        "resources": experiment.get("resources") or {},
        "evaluation": comparison.get("evaluation") or {},
        "models": {name: _model_metrics(comparison, name) for name in MODEL_NAMES},
        "phases": {
            "memory_start_seconds": phase_seconds("memory_start_ns"),
            "spike_start_seconds": phase_seconds("spike_start_ns"),
            "spike_end_seconds": phase_seconds("spike_end_ns"),
        },
        "windows": windows,
        "mad": mad_rows,
        "isolation_forest": if_rows,
    }


def create_server(data_dir: Path, *, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    try:
        address = ipaddress.ip_address("127.0.0.1" if host == "localhost" else host)
    except ValueError as error:
        raise ValueError("dashboard host must be a loopback address") from error
    if not address.is_loopback:
        raise ValueError("dashboard host must be a loopback address")
    if not 0 <= port <= 65535:
        raise ValueError("dashboard port must be between 0 and 65535")
    root = data_dir.resolve()
    if not root.is_dir():
        raise ValueError(f"data directory does not exist: {root}")
    web_root = Path(__file__).resolve().parents[1] / "web"

    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "KPulseDashboard/1"
        sys_version = ""

        def _headers(self, content_type: str, length: int) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; img-src 'self' data:; object-src 'none'; "
                "base-uri 'none'; frame-ancestors 'none'",
            )

        def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self._headers(content_type, len(body))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, value: Any, status: int = 200) -> None:
            body = json.dumps(value, sort_keys=True, allow_nan=False).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status)

        def do_GET(self) -> None:
            path = unquote(urlsplit(self.path).path)
            try:
                if path in STATIC_FILES:
                    name, content_type = STATIC_FILES[path]
                    self._send_bytes((web_root / name).read_bytes(), content_type)
                    return
                if path == "/api/runs":
                    runs = [
                        _summary_row(root, entry.name)
                        for entry in root.iterdir()
                        if entry.is_dir()
                        and not entry.is_symlink()
                        and (entry / "experiment.json").is_file()
                        and not (entry / "experiment.json").is_symlink()
                    ]
                    runs.sort(
                        key=lambda row: (
                            row["memory_mb"] is None,
                            row["memory_mb"] if isinstance(row["memory_mb"], int) else 0,
                            row["id"],
                        )
                    )
                    self._send_json(runs)
                    return
                prefix = "/api/run/"
                if path.startswith(prefix):
                    run_id = path[len(prefix):]
                    self._send_json(_run_detail(root, run_id))
                    return
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            except FileNotFoundError:
                self._send_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
            except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
                self._send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

        def _reject_write(self) -> None:
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = _reject_write
        do_PUT = _reject_write
        do_PATCH = _reject_write
        do_DELETE = _reject_write

        def log_message(self, format: str, *args: Any) -> None:
            return

    server_type = ThreadingHTTPServer
    if address.version == 6:
        class IPv6DashboardServer(ThreadingHTTPServer):
            address_family = socket.AF_INET6

        server_type = IPv6DashboardServer
    server = server_type((str(address), port), DashboardHandler)
    server.daemon_threads = True
    return server


def main() -> int:
    default_data_dir = Path(__file__).resolve().parents[1] / "var"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=default_data_dir)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        server = create_server(args.data_dir, host=args.host, port=args.port)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"KPulse dashboard listening at http://{args.host}:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
