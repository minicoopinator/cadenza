"""Library hygiene: find clutter without deleting anything outright.

Every removal is backed up under the Cadenza data directory and can be undone
with :func:`cadenza.editor.undo`. Only items returned by :func:`scan` may be
removed, so a caller cannot send a music file straight to ``remove()``.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import editor, operations, tag_io
from .paths import PathEscape, safe_relative

SYSTEM_NAMES = {".ds_store", "thumbs.db", "ehthumbs.db", "desktop.ini", ".directory",
                ".apdisk", ".volumeicon.icns", ".localized"}
SYSTEM_DIRS = {".spotlight-v100", ".trashes", ".fseventsd", ".temporaryitems", "__macosx",
               ".trash", ".trash-1000", "lost.dir", ".android_secure"}
CLUTTER_SUFFIXES = {".nfo", ".txt", ".url", ".log", ".cue", ".sfv", ".md5", ".ffp", ".accurip",
                    ".bak", ".tmp"}
KEEP_TEXT_STEMS = {"readme", "notes", "credits", "lyrics"}
PROTECTED_DIRS = {"system volume information", "$recycle.bin", ".cadenza"}

CATEGORIES = {
    "system": "OS metadata (.DS_Store, Thumbs.db, ._ files…)",
    "temp": "Leftover temporary files",
    "clutter": "Rip logs, .nfo, .url and similar",
    "orphan_lyrics": ".lrc files with no matching song",
    "empty_dirs": "Empty folders",
}


def _tree_size(path):
    total = 0
    for item in Path(path).rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            pass
    return total


def scan(root, categories=None):
    """List removable items as ``{path, kind, category, size}`` dictionaries."""
    root = Path(root)
    wanted = set(categories) if categories else set(CATEGORIES)
    audio_stems = set()
    for path in tag_io.visible_files(root):
        audio_stems.add(path.with_suffix("").as_posix().casefold())

    items = []
    for current, dirs, files in os.walk(root, topdown=True):
        here = Path(current)
        rel_parts = here.relative_to(root).parts
        if any(part.casefold() in PROTECTED_DIRS for part in rel_parts):
            dirs[:] = []
            continue
        for name in list(dirs):
            full = here / name
            if name.casefold() in SYSTEM_DIRS and "system" in wanted:
                items.append({"path": full.relative_to(root).as_posix(), "kind": "dir",
                              "category": "system", "size": _tree_size(full)})
                dirs.remove(name)
            elif name.casefold() in PROTECTED_DIRS:
                dirs.remove(name)
        for name in files:
            full = here / name
            lower = name.casefold()
            suffix = full.suffix.casefold()
            category = None
            if lower in {n.casefold() for n in SYSTEM_NAMES} or name.startswith("._"):
                category = "system"
            elif name.startswith(".cadenza-tmp-"):
                category = "temp"
            elif suffix == ".lrc":
                if full.with_suffix("").as_posix().casefold() not in audio_stems:
                    category = "orphan_lyrics"
            elif suffix in CLUTTER_SUFFIXES and not (
                    suffix == ".txt" and full.stem.casefold() in KEEP_TEXT_STEMS):
                category = "clutter"
            if category and category in wanted:
                try:
                    size = full.stat().st_size
                except OSError:
                    size = 0
                items.append({"path": full.relative_to(root).as_posix(), "kind": "file",
                              "category": category, "size": size})
    if "empty_dirs" in wanted:
        candidates = []
        for current, dirs, files in os.walk(root, topdown=False):
            here = Path(current)
            if here == root:
                continue
            relative = here.relative_to(root)
            parts = relative.parts
            if any(part.casefold() in PROTECTED_DIRS for part in parts):
                continue
            if not dirs and not files:
                candidates.append(relative.as_posix())
        listed = {item["path"] for item in items}
        for relative in candidates:
            if relative not in listed:
                items.append({"path": relative, "kind": "dir", "category": "empty_dirs",
                              "size": 0})
    return sorted(items, key=lambda item: (item["category"], item["path"]))


def remove(root, paths, backup_root=None):
    """Back up and remove the scanned paths. Never touches unscanned files."""
    root = Path(root)
    if not paths:
        raise editor.EditError("nothing selected")
    backup_root = Path(backup_root) if backup_root else editor.default_backup_root()
    operation = operations.new_operation()
    backup_dir = backup_root / operation
    manifest = {"root": str(root), "files": [], "created": [], "dirs": []}
    removed, skipped, freed = [], {}, 0
    number = 0
    allowed = {item["path"] for item in scan(root)}
    for relative in sorted(set(paths), key=lambda path: -path.count("/")):
        try:
            target, normalised = safe_relative(root, relative, "cleanup path")
        except PathEscape:
            skipped[relative] = "outside the library"
            continue
        if relative not in allowed and normalised not in allowed:
            skipped[relative] = "not in the hygiene scan"
            continue
        if not os.path.lexists(target):
            skipped[relative] = "already gone"
            continue
        try:
            if target.is_dir() and not target.is_symlink():
                if relative.split("/")[0].casefold() in PROTECTED_DIRS:
                    raise editor.EditError("protected folder")
                for sub in sorted(target.rglob("*")):
                    if sub.is_file():
                        name = f"{number:05d}"
                        number += 1
                        saved = editor._backup_file(sub, backup_dir, name)
                        manifest["files"].append({"path": sub.relative_to(root).as_posix(),
                                                  "backup": str(saved.relative_to(backup_dir))})
                        freed += sub.stat().st_size
                manifest["dirs"].append(relative)
                editor._write_manifest(backup_dir, manifest)
                shutil.rmtree(target)
            else:
                name = f"{number:05d}"
                number += 1
                saved = editor._backup_file(target, backup_dir, name)
                freed += target.stat().st_size
                manifest["files"].append({"path": normalised,
                                          "backup": str(saved.relative_to(backup_dir))})
                editor._write_manifest(backup_dir, manifest)
                target.unlink()
            removed.append(relative)
        except Exception as error:
            skipped[relative] = str(error)
    return {"operation": operation, "removed": removed, "skipped": skipped, "freed": freed}
