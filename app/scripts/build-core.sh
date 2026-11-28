#!/bin/sh
# Kept for older instructions; the real build script lives at the project root.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
exec sh "$ROOT/scripts/build-core.sh" "$@"
