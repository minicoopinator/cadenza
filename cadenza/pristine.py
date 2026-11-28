"""Pristine tags: preview and remove downloader, website and spam frames.

Like library hygiene, this never deletes outright: a scan only reports frames,
and an apply copies the original file into the Cadenza backup directory before
writing a verified temporary copy. The whole batch is undoable with
:func:`cadenza.editor.undo`.
"""
from __future__ import annotations

import os
import re
import shutil
import uuid
from collections import defaultdict
from pathlib import Path

from mutagen import File
from mutagen.apev2 import APEv2
from mutagen.asf import ASFTags
from mutagen.id3 import ID3
from mutagen.mp4 import MP4Tags

from . import editor, operations, tag_io
from .paths import PathEscape, safe_relative

CATEGORIES = {
    "source": "Download source (SOURCE, SOURCEID, provider)",
    "website": "Website and link frames",
    "downloader": "Downloader and ripper names",
    "spam": "Promotional text in custom tags",
    "empty": "Empty custom frames",
}

_SOURCE_KEYS = ("source", "sourceid", "source_id", "provider", "origin",
                "downloaded from", "download from", "downloaded", "from")
_DOWNLOADERS = ("deezer", "spotify", "youtube", "soundcloud", "mp3skull", "rutracker",
                "torrent", "mediafire", "rapidshare", "zippyshare", "4shared", "mixcloud",
                "vkontakte", "download")
_SPAM = re.compile(r"visit\s+us|free\s+mp3|more\s+music|download\s+more|"
                   r"proudly|official\s+download|get\s+the\s+app", re.I)
_URL = re.compile(r"https?://|www\.", re.I)
_ID3_URL = re.compile(r"^W(XXX|OAR|COM|ORS|PAY|PUB)", re.I)


def _text(value):
    if isinstance(value, (list, tuple)):
        return " / ".join(_text(item) for item in value)
    if hasattr(value, "text"):
        return " / ".join(str(item) for item in value.text)
    if hasattr(value, "value"):
        return str(value.value)
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _frames(path):
    """Yield ``(frame key, readable value)`` pairs from one audio file."""
    try:
        audio = File(path)
    except Exception:
        return
    if audio is None or audio.tags is None:
        return
    tags = audio.tags
    try:
        if isinstance(tags, ID3):
            for key, frame in tags.items():
                if key.startswith("APIC") or key.startswith("GEOB"):
                    continue
                yield key, _text(getattr(frame, "text", frame))
        elif isinstance(tags, MP4Tags):
            for key, value in tags.items():
                if key == "covr":
                    continue
                yield str(key), _text(value)
        elif isinstance(tags, APEv2):
            for key, value in tags.items():
                if getattr(value, "kind", 0) != 0:
                    continue
                yield str(key), _text(value)
        elif isinstance(tags, ASFTags):
            for key, value in tags.items():
                yield str(key), _text(value)
        else:
            for key, value in tags.items():
                yield str(key).strip().lower(), _text(value)
    except Exception:  # one malformed frame must not lose the rest of the library
        return


def classify(key, value):
    """Return a hygiene category for a raw tag frame, or ``None`` to keep it."""
    lowered = key.casefold()
    description = lowered.split(":", 1)[1] if ":" in lowered else lowered
    text = value.strip()
    if any(term in description for term in _SOURCE_KEYS):
        return "source"
    if _ID3_URL.match(key) or description in ("url", "website", "homepage", "link"):
        return "website"
    if _URL.search(text):
        return "website"
    if any(word in description or word in text.casefold() for word in _DOWNLOADERS):
        return "downloader"
    if _SPAM.search(text):
        return "spam"
    if not text and (":" in key or description.startswith("txxx")):
        return "empty"
    return None


def scan(root, categories=None):
    """List removable frames: ``{path, frame, category, value}`` dictionaries."""
    root = Path(root)
    wanted = set(categories) if categories else set(CATEGORIES)
    items = []
    for path in tag_io.visible_files(root):
        relative = path.relative_to(root).as_posix()
        for key, value in _frames(path):
            category = classify(key, value)
            if category in wanted:
                items.append({"path": relative, "frame": key, "category": category,
                              "value": value[:240]})
    return sorted(items, key=lambda item: (item["path"], item["frame"]))


def _delete_frames(path, frames):
    audio = File(path)
    if audio is None:
        raise editor.EditError(f"{path.name} isn't a supported audio file")
    tags = audio.tags
    if tags is None:
        raise editor.EditError(f"{path.name} has no tags to clean")
    for frame in frames:
        if isinstance(tags, ID3):
            tags.delall(frame)
        else:
            try:
                del tags[frame]
            except KeyError:
                pass
    audio.save()


def _verify(path, frames):
    audio = File(path)
    if audio is None:
        raise editor.EditError("verification failed: the file no longer reads")
    tags = audio.tags
    for frame in frames:
        if tags is not None and frame in tags:
            raise editor.EditError(f"verification failed: {frame} is still present")
    if getattr(audio.info, "length", 0) <= 0:
        raise editor.EditError("verification failed: the audio stream no longer reads")


def apply(root, items, categories=None, backup_root=None):
    """Remove only frames present in a fresh scan. One operation, fully undoable."""
    if not items:
        raise editor.EditError("no frames selected")
    allowed = {(item["path"], item["frame"]) for item in scan(root, categories)}
    grouped = defaultdict(set)
    for item in items:
        if not isinstance(item, dict):
            continue
        key = (str(item.get("path", "")), str(item.get("frame", "")))
        if key in allowed:
            grouped[key[0]].add(key[1])
    if not grouped:
        raise editor.EditError("none of the selected frames are in the current scan")
    root = Path(root)
    backup_root = Path(backup_root) if backup_root else editor.default_backup_root()
    operation = operations.new_operation()
    backup_dir = backup_root / operation
    manifest = {"root": str(root), "files": [], "created": [], "replaced_covers": []}
    result = {"operation": operation, "changed": [], "removed": [], "skipped": {}}

    for index, (relative, frames) in enumerate(sorted(grouped.items())):
        try:
            original, safe = safe_relative(root, relative, "track")
        except PathEscape:
            result["skipped"][relative] = "outside the library"
            continue
        temp = original.with_name(f".cadenza-tmp-{uuid.uuid4().hex[:8]}{original.suffix}")
        try:
            saved = editor._backup_file(original, backup_dir, f"{index:05d}")
            manifest["files"].append({"path": safe, "backup": str(saved.relative_to(backup_dir))})
            editor._write_manifest(backup_dir, manifest)
            shutil.copy2(original, temp)
            _delete_frames(temp, frames)
            _verify(temp, frames)
            os.replace(temp, original)
            result["changed"].append(relative)
            result["removed"].extend({"path": relative, "frame": frame}
                                     for frame in sorted(frames))
        except Exception as error:
            result["skipped"][relative] = str(error)
        finally:
            if temp.exists():
                temp.unlink()
    return result
