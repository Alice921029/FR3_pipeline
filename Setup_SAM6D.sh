#!/usr/bin/env bash
# Linux setup: SAM-6D environment, checkpoints, Blender 3.3.1, GPU check, settings.local.json
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$ROOT/pipeline/linux/install.py" "$@"
