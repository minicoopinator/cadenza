"""PyInstaller entrypoint for the Tauri sidecar (absolute imports)."""
import sys

from cadenza.cli import main

sys.exit(main())
