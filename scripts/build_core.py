#!/usr/bin/env python3
"""Freeze the Python core into the Tauri sidecar for the host platform.

Tauri expects ``binaries/neopod-core-<rustc host target>`` and adds ``.exe`` on
Windows. PyInstaller builds for the Python interpreter that runs this script, so
a native Windows sidecar has to be built on Windows.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "app" / "src-tauri" / "binaries"
NAME = "neopod-core"
VENDOR = ROOT / "neopod_companion" / "vendor"


def target_triple():
    """Return rustc's host target triple, e.g. x86_64-pc-windows-msvc."""
    try:
        result = subprocess.run(
            ["rustc", "-vV"], cwd=ROOT, check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit("rustc is required to determine the sidecar target triple") from error
    match = re.search(r"^host:\s*(\S+)$", result.stdout, re.MULTILINE)
    if not match:
        raise SystemExit("could not determine rustc's host target")
    return match.group(1)


def install_file(source: Path, destination: Path):
    """Copy the frozen core into place, replacing any older sidecar."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.with_name(destination.name + ".new")
    try:
        with source.open("rb") as reader, staged.open("wb") as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
        shutil.copystat(source, staged)
        os.replace(staged, destination)
    except OSError:
        staged.unlink(missing_ok=True)
        # No room for a staged copy: free the old blocks before writing in place.
        destination.unlink(missing_ok=True)
        with source.open("rb") as reader, destination.open("wb") as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
        shutil.copystat(source, destination)
    if os.name != "nt":
        mode = destination.stat().st_mode
        destination.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main():
    target = target_triple()
    suffix = ".exe" if "windows" in target else ""
    source_name = f"{NAME}{suffix}"
    destination = BIN_DIR / f"{NAME}-{target}{suffix}"

    with tempfile.TemporaryDirectory(prefix="neopod-core-") as raw_work:
        work = Path(raw_work)
        dist = work / "dist"
        command = [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm", "--clean", "--onefile",
            "--name", NAME,
            "--paths", str(ROOT),
            "--paths", str(VENDOR),
            "--add-data", f"{VENDOR}{os.pathsep}neopod_companion/vendor",
            "--hidden-import", "cover_export",
            "--hidden-import", "echo_sync",
            "--hidden-import", "library_index",
            "--hidden-import", "tag_skim",
            "--distpath", str(dist),
            "--workpath", str(work / "build"),
            "--specpath", str(work),
            str(ROOT / "sidecar_entry.py"),
        ]
        subprocess.run(command, cwd=ROOT, check=True)
        source = dist / source_name
        if not source.is_file():
            raise SystemExit(f"PyInstaller did not produce {source}")
        install_file(source, destination)

    print(f"Built {destination}")


if __name__ == "__main__":
    main()
