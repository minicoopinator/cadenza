#!/bin/sh
# Build the Python core into the Tauri sidecar binary for this machine.
set -e
cd "$(dirname "$0")/../.."
python3 -m pip install --quiet pyinstaller mutagen pillow
TRIPLE=$(rustc -vV | sed -n 's/host: //p')
python3 -m PyInstaller --onefile --name neopod-core --paths . \
  --collect-submodules neopod_companion --add-data "$PWD/neopod_companion/vendor:neopod_companion/vendor" \
  --distpath app/src-tauri/binaries --workpath /tmp/pyi-work --specpath /tmp/pyi-work \
  sidecar_entry.py
mv app/src-tauri/binaries/neopod-core app/src-tauri/binaries/neopod-core-$TRIPLE
echo "built app/src-tauri/binaries/neopod-core-$TRIPLE"
