#!/usr/bin/env sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python -m collector.collect --mode mock | while IFS= read -r metric; do
  curl --fail --silent --show-error \
    --header 'Content-Type: application/json' \
    --data "$metric" \
    http://127.0.0.1:8000/ingest
  printf '\n'
done
