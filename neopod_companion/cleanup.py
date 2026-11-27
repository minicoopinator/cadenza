"""Find and remove clutter from a card. Nothing is deleted outright: files move to a backup
folder outside the card and the operation can be undone with editor.undo()."""
import os
import shutil
import time
import uuid
from pathlib import Path

from . import vendor  # noqa: F401
import echo_sync
import library_index
from . import editor
from .paths import PathEscape, safe_relative

SYSTEM_NAMES = {".ds_store", "thumbs.db", "ehthumbs.db", "desktop.ini", ".directory",
                ".apdisk", ".volumeicon.icns", ".localized"}
SYSTEM_DIRS = {".spotlight-v100", ".trashes", ".fseventsd", ".temporaryitems", "__macosx",
               ".trash", ".trash-1000", "lost.dir", ".android_secure"}
CLUTTER_SUFFIXES = {".nfo", ".txt", ".url", ".log", ".cue", ".sfv", ".md5", ".ffp", ".accurip",
                    ".bak", ".tmp"}
KEEP_TEXT_STEMS = {"readme", "notes", "credits", "lyrics"}   # txt files named like this stay
PROTECTED_DIRS = {"system volume information", "$recycle.bin"}

CATEGORIES = {
    "system": "OS metadata (.DS_Store, Thumbs.db, ._ files…)",
    "temp": "Leftover temporary files",
    "clutter": "Rip logs, .nfo, .url and similar",
    "orphan_lyrics": ".lrc files with no matching song",
    "empty_dirs": "Empty folders",
}


def _is_appledouble(name):
    return name.startswith("._")


def scan(root, categories=None):
    """List removable items: [{path, kind: 'file'|'dir', category, size}]."""
    root = Path(root)
    wanted = set(categories) if categories else set(CATEGORIES)
    echo = echo_sync.ECHO_FOLDER.lower() if isinstance(echo_sync.ECHO_FOLDER, str) else None
    items = []
    audio_stems = set()
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in library_index.AUDIO_SUFFIXES:
            audio_stems.add(path.with_suffix("").as_posix().lower())

    def skip_dir(parts):
        return any(p.lower() in PROTECTED_DIRS for p in parts) or (
            echo is not None and parts and parts[0].lower() == echo)

    for current, dirs, files in os.walk(root, topdown=True):
        here = Path(current)
        rel_parts = here.relative_to(root).parts
        if skip_dir(rel_parts):
            dirs[:] = []
            continue
        for name in list(dirs):
            if name.lower() in SYSTEM_DIRS and "system" in wanted:
                full = here / name
                items.append({"path": full.relative_to(root).as_posix(), "kind": "dir",
                              "category": "system", "size": _tree_size(full)})
                dirs.remove(name)
            elif name.lower() in PROTECTED_DIRS:
                dirs.remove(name)
        for name in files:
            full = here / name
            lower = name.lower()
            suffix = full.suffix.lower()
            category = None
            if lower in SYSTEM_NAMES or _is_appledouble(name):
                category = "system"
            elif name.startswith(".neopod-tmp-"):
                category = "temp"
            elif suffix == ".lrc":
                if full.with_suffix("").as_posix().lower() not in audio_stems:
                    category = "orphan_lyrics"
            elif suffix in CLUTTER_SUFFIXES and not (suffix == ".txt" and full.stem.lower()
                                                     in KEEP_TEXT_STEMS):
                category = "clutter"
            if category and category in wanted:
                try:
                    size = full.stat().st_size
                except OSError:
                    size = 0
                items.append({"path": full.relative_to(root).as_posix(), "kind": "file",
                              "category": category, "size": size})
    if "empty_dirs" in wanted:
        removed = {i["path"] for i in items if i["kind"] == "dir"}
        gone = {i["path"] for i in items if i["kind"] == "file"}
        for current, dirs, files in os.walk(root, topdown=False):
            here = Path(current)
            if here == root:
                continue
            rel = here.relative_to(root)
            if skip_dir(rel.parts) or any(rel.as_posix().startswith(r + "/") or rel.as_posix() == r
                                          for r in removed):
                continue
            remaining = [f for f in files if (rel / f).as_posix() not in gone]
            kept_dirs = [d for d in dirs if (rel / d).as_posix() not in
                         {i["path"] for i in items if i["kind"] == "dir"}]
            if not remaining and not kept_dirs:
                items.append({"path": rel.as_posix(), "kind": "dir", "category": "empty_dirs",
                              "size": 0})
    return sorted(items, key=lambda i: (i["category"], i["path"]))


def _tree_size(path):
    total = 0
    for p in Path(path).rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def remove(root, paths, backup_root=None):
    """Move the given relative paths (from scan()) into a backup. Returns EditResult-like dict."""
    root = Path(root)
    if not paths:
        raise editor.EditError("nothing selected")
    backup_root = Path(backup_root) if backup_root else editor.default_backup_root()
    operation = (f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}-"
                 f"{uuid.uuid4().hex[:4]}")
    backup_dir = backup_root / operation
    manifest = {"root": str(root), "files": [], "created": [], "replaced_covers": [], "dirs": []}
    removed, skipped, freed = [], {}, 0
    n = 0
    # Only items produced by scan() may be deleted.  A caller must not be able to
    # send a music file, .echo database or arbitrary card path straight to remove().
    allowed = {item["path"] for item in scan(root)}
    # deepest first so folders empty out before their own turn
    for relative in sorted(set(paths), key=lambda p: -p.count("/")):
        try:
            target, normalised = safe_relative(root, relative, "cleanup path")
        except PathEscape:
            skipped[relative] = "outside the card"
            continue
        if relative not in allowed and normalised not in allowed:
            skipped[relative] = "not in the cleanup scan"
            continue
        if not os.path.lexists(target):
            skipped[relative] = "already gone"
            continue
        try:
            if target.is_dir() and not target.is_symlink():
                if relative.split("/")[0].lower() in PROTECTED_DIRS:
                    raise editor.EditError("protected folder")
                for sub in sorted(target.rglob("*")):
                    if sub.is_file():
                        rel = sub.relative_to(root).as_posix()
                        saved = editor._backup_file(sub, backup_dir, f"{n:05d}")
                        n += 1
                        manifest["files"].append({"path": rel,
                                                  "backup": str(saved.relative_to(backup_dir))})
                        freed += sub.stat().st_size
                manifest["dirs"].append(relative)
                editor._write_manifest(backup_dir, manifest)
                shutil.rmtree(target)
            else:
                saved = editor._backup_file(target, backup_dir, f"{n:05d}")
                n += 1
                freed += target.stat().st_size
                manifest["files"].append({"path": relative,
                                          "backup": str(saved.relative_to(backup_dir))})
                editor._write_manifest(backup_dir, manifest)
                target.unlink()
            removed.append(relative)
        except Exception as error:
            skipped[relative] = str(error)
    return {"operation": operation, "removed": removed, "skipped": skipped, "freed": freed}
