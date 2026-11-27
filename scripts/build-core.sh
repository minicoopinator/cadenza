#!/bin/sh
# Freeze the Python core into the external binary Tauri expects for this host.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

TARGET=$(rustc -vV | sed -n 's/^host:[[:space:]]*//p')
if [ -z "$TARGET" ]; then
    echo "rustc is required to determine the sidecar target triple" >&2
    exit 1
fi

BIN_DIR="$ROOT/app/src-tauri/binaries"
mkdir -p "$BIN_DIR"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT HUP INT TERM

# The vendored tools import each other by bare name, so make that folder visible
# to PyInstaller and include them explicitly.
python -m PyInstaller --noconfirm --clean --onefile \
    --name neopod-core \
    --paths "$ROOT" \
    --paths "$ROOT/neopod_companion/vendor" \
    --add-data "$ROOT/neopod_companion/vendor:neopod_companion/vendor" \
    --hidden-import cover_export \
    --hidden-import echo_sync \
    --hidden-import library_index \
    --hidden-import tag_skim \
    --distpath "$WORK/dist" \
    --workpath "$WORK/build" \
    --specpath "$WORK" \
    "$ROOT/sidecar_entry.py"

DEST="$BIN_DIR/neopod-core-$TARGET"
if ! install -m 755 "$WORK/dist/neopod-core" "$DEST"; then
    # Updating an existing sidecar on a nearly full disk needs the old blocks
    # freed before the new bytes are written.
    : > "$DEST"
    cat "$WORK/dist/neopod-core" > "$DEST"
    chmod 755 "$DEST"
fi
echo "Built $DEST"
