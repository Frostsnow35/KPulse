import pytest

from scripts.run_experiment import (
    build_collector_command,
    parse_collector_log,
    spawn_collector,
    validate_capture_coverage,
    validate_window_count,
)


def test_collector_command_measures_collector_without_timeout_wrapper(tmp_path):
    command = build_collector_command(
        tmp_path / "kpulse-collector",
        workload_pid=42,
        events_path=tmp_path / "events.jsonl",
    )

    assert command == [
        "sudo",
        "-n",
        "/usr/bin/time",
        "-v",
        str(tmp_path / "kpulse-collector"),
        "--pid",
        "42",
        "--output",
        str(tmp_path / "events.jsonl"),
    ]


def test_spawn_collector_keeps_current_session(monkeypatch, tmp_path):
    captured = {}

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("scripts.run_experiment.subprocess.Popen", fake_popen)

    process = spawn_collector(["sudo", "-n", "collector"], tmp_path, tmp_path / "collector.log")

    assert process is not None
    assert captured["start_new_session"] is False
    assert captured["env"]["LC_ALL"] == "C"
    captured["stdout"].close()


def test_window_validation_requires_at_least_one_scoring_row(tmp_path):
    windows = tmp_path / "windows.jsonl"
    windows.write_text('{"window": 1}\n{"window": 2}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="requires at least 3 windows"):
        validate_window_count(windows, baseline_rows=2)


def test_capture_coverage_matches_collector_accounting_to_workload_syscalls():
    coverage = validate_capture_coverage(
        {
            "events": 99,
            "lost": 1,
            "loss_rate": 0.01,
            "write_enters": 100,
            "write_exits": 100,
            "unmatched_exits": 0,
            "unmatched_write_exits": 0,
        },
        {"expected_write_calls": 100},
    )

    assert coverage == 1.0


def test_capture_coverage_rejects_missing_tracepoint_entries():
    with pytest.raises(ValueError, match="tracepoint entries"):
        validate_capture_coverage(
            {
                "events": 99,
                "lost": 1,
                "loss_rate": 0.01,
                "write_enters": 80,
                "write_exits": 100,
                "unmatched_exits": 20,
            },
            {"expected_write_calls": 100},
        )


def test_capture_coverage_rejects_unmatched_write_exits():
    with pytest.raises(ValueError, match="no matching entry"):
        validate_capture_coverage(
            {
                "events": 99,
                "lost": 1,
                "loss_rate": 0.01,
                "write_enters": 100,
                "write_exits": 100,
                "unmatched_exits": 0,
                "unmatched_write_exits": 3,
            },
            {"expected_write_calls": 100},
        )


def test_capture_coverage_rejects_unaccounted_workload_syscalls():
    with pytest.raises(ValueError, match="expected 100"):
        validate_capture_coverage(
            {"events": 80, "lost": 0, "loss_rate": 0.0},
            {"expected_write_calls": 100},
        )


def test_capture_coverage_rejects_missing_tracepoint_exits_even_when_loss_total_matches():
    with pytest.raises(ValueError, match="tracepoint exits"):
        validate_capture_coverage(
            {"events": 99, "lost": 1, "loss_rate": 0.01, "write_exits": 80},
            {"expected_write_calls": 100},
        )


def test_collector_log_parses_target_tracepoint_counters():
    parsed = parse_collector_log(
        "kpulse collector stopped; events=99 lost=1 loss_rate=0.01000000\n"
        "kpulse tracepoint counters; read_enter=2 write_enter=100 read_exit=2 "
        "write_exit=100 unmatched_exit=0 map_update_fail=0 ringbuf_reserve_fail=1\n"
    )

    assert parsed["write_exits"] == 100
    assert parsed["ringbuf_reserve_failures"] == 1
