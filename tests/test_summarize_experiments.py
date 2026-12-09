import json
from pathlib import Path

from scripts.summarize_experiments import build_summary, write_outputs


def _write_result(root: Path, name: str, memory_mb: int, delay_ms: float) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "experiment.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "parameters": {"memory_mb": memory_mb},
                "summary": {"detection_delay_ms": delay_ms, "anomalies": 1},
                "collector": {"events": 10, "lost": memory_mb // 128, "loss_rate": 0.1 if memory_mb else 0.0},
                "resources": {
                    "max_rss_kb": 1000 + memory_mb,
                    "user_seconds": 0.2,
                    "system_seconds": 0.1,
                    "elapsed": 2.5,
                },
            }
        ),
        encoding="utf-8",
    )


def test_build_summary_orders_pressure_levels_and_keeps_metrics(tmp_path):
    root = tmp_path / "fixture"
    _write_result(root, "512mb", 512, 500.0)
    _write_result(root, "0mb", 0, 250.0)

    result = build_summary([root / "512mb" / "experiment.json", root / "0mb" / "experiment.json"])

    assert [row["memory_mb"] for row in result["runs"]] == [0, 512]
    assert result["runs"][1]["detection_delay_ms"] == 500.0
    assert result["runs"][1]["lost_events"] == 4


def test_write_outputs_emits_csv_json_and_markdown(tmp_path):
    result = {
        "runs": [
            {
                "memory_mb": 0,
                "status": "completed",
                "detection_delay_ms": 250.0,
                "max_rss_kb": 1000,
                "user_seconds": 0.2,
                "system_seconds": 0.1,
                "elapsed_seconds": 2.5,
                "events": 10,
                "lost_events": 0,
                "loss_rate": 0.0,
                "anomalies": 1,
            }
        ]
    }

    paths = write_outputs(result, tmp_path)

    assert set(paths) == {"json", "csv", "markdown"}
    assert "detection_delay_ms" in paths["csv"].read_text(encoding="utf-8")
    assert paths["json"].exists()
    assert "| Memory (MiB) |" in paths["markdown"].read_text(encoding="utf-8")
