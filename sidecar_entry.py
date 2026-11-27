"""PyInstaller entrypoint for the Tauri sidecar (absolute imports)."""
import sys

from neopod_companion.cli import main

sys.exit(main())
