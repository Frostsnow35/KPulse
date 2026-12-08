#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${EUID}" -eq 0 ]]; then
    SUDO=()
else
    SUDO=(sudo)
fi

"${SUDO[@]}" apt-get update
"${SUDO[@]}" apt-get install -y \
    clang llvm libbpf-dev libelf-dev zlib1g-dev bpftool make python3-pytest

make clean
make
make test

printf '%s\n' 'KPulse Ubuntu dependencies and build are ready.'
