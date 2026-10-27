#!/usr/bin/env bash
set -euo pipefail
FR3_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$FR3_ROOT/internal/linux/entry.py" setup "$@"
