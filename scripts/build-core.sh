#!/bin/sh
# Freeze the Python core into the external binary Tauri expects for this host.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYTHON=${PYTHON:-python}
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    PYTHON=python3
fi
exec "$PYTHON" "$ROOT/scripts/build_core.py" "$@"
