"""Read, edit and write .m3u8 playlists the way the player resolves them."""
import json
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import vendor  # noqa: F401
from . import editor
import library_index

from .core import CompanionError, write_playlist  # noqa: F401  (re-exported)


@dataclass
class PlaylistFile:
    relative: str                       # where the .m3u8 lives on the card
    name: str
    tracks: list = field(default_factory=list)      # resolved track paths, in order
    missing: list = field(default_factory=list)     # raw entries the library can't find


def list_playlists(root, track_paths):
    """Every playlist file on the card with its entries resolved against `track_paths`."""
    root = Path(root)
    track_paths = list(track_paths)
    index = library_index.PathIndex(track_paths)
    found = []
    for path in library_index.visible_files(root, library_index.PLAYLIST_SUFFIXES):
        raw = library_index.read_playlist(root, path)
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
    operation = (f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}-"
                 f"{uuid.uuid4().hex[:4]}")
    backup_dir = backup_root / operation
    (backup_dir / "files").mkdir(parents=True, exist_ok=True)
    saved = backup_dir / "files" / "00000"
    shutil.copy2(target, saved)

    card_root = Path(root).resolve() if root else target.parent
    try:
        relative = target.relative_to(card_root).as_posix()
    except ValueError:
        relative = target.name
    manifest = {"root": str(card_root), "files": [], "created": [],
                "replaced_covers": [{"path": relative, "backup": "files/00000"}]}
    # Write the manifest before the caller overwrites the playlist, so an interruption
    # between backup and replacement still leaves a recoverable operation.
    (backup_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return saved
