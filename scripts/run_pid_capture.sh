#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -lt 1 || $# -gt 2 ]]; then
    printf 'usage: %s PID [OUTPUT_DIR]\n' "$0" >&2
    exit 64
fi

pid="$1"
output_dir="${2:-./var}"
[[ "$pid" =~ ^[1-9][0-9]*$ ]] || {
    printf 'PID must be a positive decimal integer\n' >&2
    exit 64
}
kill -0 "$pid" 2>/dev/null || {
    printf 'PID %s is not running or is not visible\n' "$pid" >&2
    exit 1
}

mkdir -p "$output_dir"
events="$output_dir/events.jsonl"
windows="$output_dir/windows.jsonl"
anomalies="$output_dir/anomalies.jsonl"
: > "$events"
chmod 600 "$events"

sudo ./bin/kpulse-collector --pid "$pid" --output "$events"
python3 detector/aggregate.py --input "$events" --output "$windows"
python3 detector/mad_detector.py --input "$windows" --output "$anomalies"

printf 'events=%s\nwindows=%s\nanomalies=%s\n' "$events" "$windows" "$anomalies"
