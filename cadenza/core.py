"""Small shared helpers for the Python core. No printing: callers get data back."""
from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path

from .catalog import Catalog
from .paths import PathEscape, safe_relative


class CompanionError(Exception):
    pass


def browse_dirs(path=None):
    """List directories for the dedicated UI folder picker."""
    if not path:
        roots = []
        home = Path.home()
        if home.is_dir():
            roots.append({"name": "Home", "path": str(home)})
        if os.name == "nt":
            import string
            for letter in string.ascii_uppercase:
                drive = Path(f"{letter}:\\")
                if drive.is_dir() and str(drive) not in {item["path"] for item in roots}:
                    roots.append({"name": f"{letter}:\\", "path": str(drive)})
        else:
            for base in (Path("/run/media") / os.environ.get("USER", ""),
                         Path("/media") / os.environ.get("USER", ""),
                         Path("/media"), Path("/mnt")):
                if base.is_dir():
                    for child in sorted(base.iterdir()):
                        if child.is_dir() and str(child) not in {item["path"] for item in roots}:
                            roots.append({"name": child.name, "path": str(child)})
        return {"current": "", "parent": None, "roots": roots, "dirs": roots}

    target = Path(path).expanduser().resolve()
    if not target.is_dir():
        raise CompanionError(f"{target} is not a folder")
    dirs = []
    try:
        for entry in sorted(target.iterdir(), key=lambda item: item.name.casefold()):
            if entry.is_dir() and not entry.name.startswith("."):
                dirs.append({"name": entry.name, "path": str(entry)})
    except OSError as error:
        raise CompanionError(f"can't read {target}: {error}") from error
    parent = str(target.parent) if target.parent != target else None
    return {"current": str(target), "parent": parent, "roots": [], "dirs": dirs}


def write_playlist(root, name, track_paths, folder="", overwrite=False, backup_root=None):
    """Write a UTF-8 .m3u8 with paths relative to its own folder."""
    root = Path(root)
    try:
        target_dir, _ = safe_relative(root, folder, "folder") if folder else (root.resolve(), "")
        tracks = [safe_relative(root, track, "track")[0] for track in track_paths]
    except PathEscape as error:
        raise CompanionError(str(error)) from error
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip()
    if not safe:
        raise CompanionError("playlist name is empty")
    target = target_dir / f"{safe}.m3u8"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if not overwrite:
                raise CompanionError(f"{target.name} already exists")
            from .playlists import backup_existing
            backup_existing(target, backup_root, root=root)
        lines = ["#EXTM3U"]
        for track in tracks:
            lines.append(Path(os.path.relpath(track, target_dir)).as_posix())
        temporary = target.with_name(f".cadenza-tmp-{uuid.uuid4().hex}-{target.name}")
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    except OSError as error:
        raise CompanionError(f"can't write {target}: {error}") from error
    return target


def tracks_matching(items, artist=None, album=None, genre=None):
    paths = []
    for track in items:
        if artist and str(track.get("artist", "")).casefold() != artist.casefold():
            continue
        if album and str(track.get("album", "")).casefold() != album.casefold():
            continue
        if genre and str(track.get("genre", "")).casefold() != genre.casefold():
            continue
        paths.append(track["path"])
    return paths


def safe_copy(source, destination):
    """Copy a file next to its target before replacing it."""
    shutil.copy2(source, destination)
    return destination
