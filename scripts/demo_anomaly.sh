#!/usr/bin/env bash
set -Eeuo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out_dir="${1:-$root_dir/var/demo}"
mkdir -p "$out_dir"
events="$out_dir/events.jsonl"
windows="$out_dir/windows.jsonl"
anomalies="$out_dir/anomalies.jsonl"
marker="$out_dir/spike.json"
workload_log="$out_dir/workload.log"
collector_log="$out_dir/collector.log"
: > "$events"
chmod 600 "$events"

python3 "$root_dir/scripts/demo_workload.py" --marker "$marker" > "$workload_log" 2>&1 &
workload_pid=$!
cleanup() {
    kill "$workload_pid" 2>/dev/null || true
}
trap cleanup EXIT

sleep 1
sudo timeout --signal=INT 28s "$root_dir/bin/kpulse-collector" \
    --pid "$workload_pid" --output "$events" > "$collector_log" 2>&1 || true
wait "$workload_pid" || true
python3 "$root_dir/detector/aggregate.py" --input "$events" --output "$windows" --window-seconds 5
python3 "$root_dir/detector/mad_detector.py" --input "$windows" --output "$anomalies" --baseline-rows 3 --threshold 6
python3 "$root_dir/detector/report.py" --input "$anomalies" --marker "$marker"
printf 'artifacts=%s\n' "$out_dir"
cat "$collector_log"
