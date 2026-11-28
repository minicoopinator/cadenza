"""Read, edit and write portable .m3u8 playlists."""
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import editor, operations, tag_io

from .core import CompanionError, write_playlist  # noqa: F401  (re-exported)


@dataclass
class PlaylistFile:
    relative: str                       # where the .m3u8 lives in the library
    name: str
    tracks: list = field(default_factory=list)      # resolved track paths, in order
    missing: list = field(default_factory=list)     # raw entries the library can't find


def list_playlists(root, track_paths):
    """Every playlist file in the library with entries resolved against ``track_paths``."""
    root = Path(root)
    track_paths = list(track_paths)
    index = tag_io.PathIndex(track_paths)
    found = []
    for path in tag_io.visible_files(root, tag_io.PLAYLIST_SUFFIXES):
        raw = tag_io.read_playlist(root, path)
        playlist = PlaylistFile(path.relative_to(root).as_posix(), raw.name)
        for entry in raw.entries:
            hit = index.resolve(entry, raw.folder)
            if hit is None:
                playlist.missing.append(entry)
            else:
                playlist.tracks.append(track_paths[hit])
        found.append(playlist)
    return sorted(found, key=lambda p: p.name.casefold())


def backup_existing(target, backup_root=None, root=None):
    """Back up a playlist being replaced as a normal, undoable editor operation."""
    target = Path(target).resolve()
    backup_root = Path(backup_root) if backup_root else editor.default_backup_root()
    operation = operations.new_operation()
    backup_dir = backup_root / operation
    (backup_dir / "files").mkdir(parents=True, exist_ok=True)
    saved = backup_dir / "files" / "00000"
    shutil.copy2(target, saved)

    library_root = Path(root).resolve() if root else target.parent
    try:
        relative = target.relative_to(library_root).as_posix()
    except ValueError:
        relative = target.name
    manifest = {"root": str(library_root), "files": [], "created": [],
                "replaced_covers": [{"path": relative, "backup": "files/00000"}]}
    # Write the manifest before the caller overwrites the playlist, so an interruption
    # between backup and replacement still leaves a recoverable operation.
    (backup_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return saved
