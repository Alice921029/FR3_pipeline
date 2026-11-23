#!/usr/bin/env bash
# Run SAM-6D: bash Run_SAM6D.sh <job.json> [--check] | --samples | --doctor
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$ROOT/pipeline/linux/launch.py" "$@"
