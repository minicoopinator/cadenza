#!/usr/bin/env python3
"""Smoke-test a built installer bundle and its frozen Python sidecar.

The script checks that the platform produced a real Tauri bundle, then drives the
sidecar over the same JSON-lines protocol as the desktop app: add a tiny generated
library, scan it, query it and read catalog stats. It never touches a user's real
library or configuration.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from rpc_probe import ROOT, CoreClient

sys.path.insert(0, str(ROOT / "tests"))
from make_test_library import build  # noqa: E402  (test helper, not a shipped module)


PATTERNS = {
    "linux": ("*.AppImage", "*.deb", "*.tar.gz"),
    "darwin": ("*.dmg", "*.app"),
    "win32": ("*.msi", "*.exe"),
}


def installer_files(bundle_dir: Path):
    """Return installer artifacts for the current platform."""
    patterns = PATTERNS[sys.platform]
    found = set()
    for pattern in patterns:
        found.update(path for path in bundle_dir.rglob(pattern) if path.is_file())
    return sorted(found)


def check_artifacts(bundle_dir: Path):
    if not bundle_dir.is_dir():
        raise SystemExit(f"bundle directory does not exist: {bundle_dir}")
    files = installer_files(bundle_dir)
    if not files:
        patterns = ", ".join(PATTERNS[sys.platform])
        raise SystemExit(f"no installer found in {bundle_dir} (expected {patterns})")
    for path in files:
        size = path.stat().st_size / (1024 * 1024)
        print(f"installer: {path.relative_to(bundle_dir)} ({size:.1f} MiB)")
    return files


def check_sidecar(path: Path):
    if not path.is_file():
        raise SystemExit(f"sidecar does not exist: {path}")
    if not path.name.startswith("cadenza-core-"):
        raise SystemExit(f"unexpected sidecar name: {path.name}")
    if os.name != "nt" and not os.access(path, os.X_OK):
        raise SystemExit(f"sidecar is not executable: {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-dir", required=True, type=Path,
                        help="Tauri release/bundle directory for this platform")
    parser.add_argument("--sidecar", required=True, type=Path,
                        help="frozen cadenza-core binary built for this host")
    parser.add_argument("--tracks", type=int, default=4,
                        help="tracks in the throwaway library (default: 4)")
    parser.add_argument("--timeout", type=float, default=180,
                        help="per-request timeout in seconds")
    args = parser.parse_args(argv)

    check_artifacts(args.bundle_dir)
    check_sidecar(args.sidecar)
    if args.tracks < 1:
        raise SystemExit("--tracks must be at least 1")

    with tempfile.TemporaryDirectory(prefix="cadenza-installer-smoke-") as raw:
        work = Path(raw)
        library = work / "music"
        build(library, args.tracks, tracks_per_album=2, covers=True)
        env = {"CADENZA_HOME": str(work / "data")}
        with CoreClient([str(args.sidecar), "serve"], env=env) as core:
            ping = core.call("ping", timeout=args.timeout)
            if ping.get("protocol") != 2:
                raise SystemExit(f"unexpected protocol from sidecar: {ping!r}")
            root = core.call("catalog_root_add", {
                "path": str(library), "kind": "music", "label": "Installer smoke",
            }, timeout=args.timeout)
            report = core.call("catalog_scan", {"root_id": root["id"]},
                               timeout=max(args.timeout, 300))
            if report["parsed"] != args.tracks or report["unreadable"]:
                raise SystemExit(f"sidecar scan failed: {report!r}")
            page = core.call("catalog_query", {"page_size": args.tracks},
                             timeout=args.timeout)
            stats = core.call("catalog_stats", timeout=args.timeout)
            if page["total"] != args.tracks or stats["tracks"] != args.tracks:
                raise SystemExit(f"sidecar catalog mismatch: {page['total']} / "
                                 f"{stats['tracks']} (expected {args.tracks})")
        print(f"sidecar: {args.sidecar.name} — ping/scan/query/stats ok "
              f"({args.tracks} tracks)")

    print("installer smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
