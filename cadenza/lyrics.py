"""Lyrics: read/write embedded lyrics (ID3 USLT, Vorbis LYRICS, MP4 ©lyr) and .lrc sidecars.

Same safety model as the tag editor: work on a hidden temp copy, verify, swap in, back the
original up in the Cadenza data directory, undoable with editor.undo()."""
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import __version__, editor, operations, tag_io
from .editor import EditError, EditResult, EMBED_SUFFIXES
from .paths import PathEscape, safe_relative

LRC_STAMP = re.compile(r"\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]")
MODES = ("embed", "lrc", "both")


def sidecar_path(audio):
    return Path(audio).with_suffix(".lrc")


def is_synced(text):
    return bool(text and LRC_STAMP.search(text))


def _decode(data):
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            continue
    return data.decode("utf-8", "replace")


def normalise(text):
    """LF line endings, no trailing whitespace noise; empty means 'no lyrics'."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n")


def read_embedded(path):
    from mutagen import File
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        audio = File(path)
        if audio is None or audio.tags is None:
            return ""
        if suffix == ".mp3":
            frames = audio.tags.getall("USLT")
            return normalise(str(frames[0].text)) if frames else ""
        if suffix in (".m4a", ".mp4", ".m4b", ".aac"):
            found = audio.tags.get("\xa9lyr")
            return normalise(str(found[0])) if found else ""
        for key in ("lyrics", "unsyncedlyrics", "LYRICS", "UNSYNCEDLYRICS"):
            found = audio.tags.get(key)
            if found:
                return normalise(str(found[0]))
    except OSError as error:
        raise EditError(f"can't read {path.name}: {error}") from error
    except Exception:
        return ""
    return ""


def read_lyrics(root, relative):
    try:
        audio, _ = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    side = sidecar_path(audio)
    embedded = read_embedded(audio) if audio.suffix.lower() in EMBED_SUFFIXES | {".ogg"} else ""
    try:
        sidecar = normalise(_decode(side.read_bytes())) if side.is_file() else ""
    except OSError as error:
        raise EditError(f"can't read {side.name}: {error}") from error
    return {"embedded": embedded, "sidecar": sidecar, "has_sidecar": side.is_file(),
            "synced": is_synced(sidecar) or is_synced(embedded)}


def scan_lyrics(root):
    """{relative path: 'none' | 'embedded' | 'lrc' | 'both'} (cheap: no text returned)."""
    root = Path(root)
    out = {}
    for path in tag_io.visible_files(root):
        relative = path.relative_to(root).as_posix()
        try:
            has_embedded = bool(read_embedded(path)) if path.suffix.lower() in EMBED_SUFFIXES else False
        except Exception:
            has_embedded = False
        has_lrc = sidecar_path(path).is_file()
        out[relative] = ("both" if has_embedded and has_lrc else "embedded" if has_embedded
                         else "lrc" if has_lrc else "none")
    return out


def _write_embedded(path, text):
    from mutagen import File
    suffix = path.suffix.lower()
    if suffix == ".mp3":
        from mutagen.id3 import USLT
        from mutagen.mp3 import MP3
        audio = MP3(path)
        if audio.tags is None:
            audio.add_tags()
        audio.tags.delall("USLT")
        if text:
            audio.tags.add(USLT(encoding=3, lang="eng", desc="", text=text))
    elif suffix in (".m4a", ".mp4", ".m4b", ".aac"):
        audio = File(path)
        if audio.tags is None:
            audio.add_tags()
        if text:
            audio["\xa9lyr"] = [text]
        elif "\xa9lyr" in audio:
            del audio["\xa9lyr"]
    elif suffix in (".flac", ".ogg"):
        audio = File(path)
        if audio.tags is None:
            audio.add_tags()
        for key in ("lyrics", "unsyncedlyrics"):
            if key in audio.tags:
                del audio.tags[key]
        if text:
            audio.tags["LYRICS"] = [text]
    else:
        raise EditError(f"can't embed lyrics in {suffix} files; use an .lrc file")
    audio.save()


def _write_text_atomic(path, text):
    """Write a sidecar via a hidden temp file and verify it before swapping it in."""
    temporary = path.with_name(f".cadenza-tmp-{uuid.uuid4().hex[:8]}{path.suffix}")
    try:
        temporary.write_text(text + "\n", encoding="utf-8")
        if normalise(_decode(temporary.read_bytes())) != text:
            raise EditError("verification failed: lyrics didn't read back")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def apply_lyrics(root, changes, mode="both", backup_root=None):
    """changes: {relative audio path: lyrics text ('' removes)}. mode: embed | lrc | both."""
    if mode not in MODES:
        raise EditError(f"mode must be one of {MODES}")
    if not changes:
        raise EditError("no files selected")
    root = Path(root)
    backup_root = Path(backup_root) if backup_root else editor.default_backup_root()
    operation = operations.new_operation()
    backup_dir = backup_root / operation
    result = EditResult(operation, backup=backup_dir)
    manifest = {"root": str(root), "files": [], "created": [], "replaced_covers": []}

    try:
        checked = [(candidate, safe, raw)
                   for relative, raw in changes.items()
                   for candidate, safe in [safe_relative(root, relative, "track")]]
    except PathEscape as error:
        raise EditError(str(error)) from error

    for index, (original, relative, raw) in enumerate(checked):
        text = normalise(raw)
        temp = None
        try:
            if not original.is_file():
                raise EditError("file not found")
            if mode in ("embed", "both"):
                if original.suffix.lower() not in EMBED_SUFFIXES | {".ogg"}:
                    if mode == "embed":
                        raise EditError(f"can't embed lyrics in {original.suffix} files")
                else:
                    temp = original.with_name(f".cadenza-tmp-{uuid.uuid4().hex[:8]}{original.suffix}")
                    saved = editor._backup_file(original, backup_dir, f"{index:05d}")
                    manifest["files"].append({"path": relative,
                                              "backup": str(saved.relative_to(backup_dir))})
                    editor._write_manifest(backup_dir, manifest)
                    shutil.copy2(original, temp)
                    _write_embedded(temp, text)
                    if read_embedded(temp) != text:
                        raise EditError("verification failed: lyrics didn't read back")
                    if editor._open_easy(temp).info.length <= 0:
                        raise EditError("verification failed: audio no longer reads")
                    os.replace(temp, original)
            if mode in ("lrc", "both"):
                side = sidecar_path(original)
                try:
                    _, rel_side = safe_relative(root, side, "lyrics sidecar")
                except PathEscape as error:
                    raise EditError(str(error)) from error
                if side.is_file():
                    saved = editor._backup_file(side, backup_dir, f"lrc-{index:05d}")
                    manifest["replaced_covers"].append(
                        {"path": rel_side, "backup": str(saved.relative_to(backup_dir))})
                    editor._write_manifest(backup_dir, manifest)
                    if text:
                        _write_text_atomic(side, text)
                    else:
                        side.unlink()
                elif text:
                    _write_text_atomic(side, text)
                    manifest["created"].append(rel_side)
                    editor._write_manifest(backup_dir, manifest)
            result.changed.append(relative)
        except Exception as error:
            result.skipped[relative] = str(error)
        finally:
            if temp is not None and temp.exists():
                temp.unlink()

    return result


LRCLIB_BASE = "https://lrclib.net/api"
LRCLIB_UA = f"Cadenza/{__version__}"


def _lrclib_get(endpoint, params):
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    req = urllib.request.Request(
        f"{LRCLIB_BASE}/{endpoint}?{query}",
        headers={"User-Agent": LRCLIB_UA, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise EditError(f"LRCLIB returned HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise EditError(f"can't reach LRCLIB: {error}") from error


def fetch_lrclib(root, relative, title=None, artist=None, album=None, duration=None):
    """Look up synced/plain lyrics on LRCLIB using track tags and duration."""
    try:
        audio_path, relative = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    if title is None or artist is None or album is None:
        tags = editor.read_tags(root, relative)
        title = title if title is not None else tags.get("title", "")
        artist = artist if artist is not None else tags.get("artist", "")
        album = album if album is not None else tags.get("album", "")
    if duration is None:
        try:
            info = editor._open_easy(audio_path).info
            duration = round(info.length) if info and info.length else None
        except EditError:
            duration = None

    title = (title or audio_path.stem).strip()
    artist = (artist or "").strip()
    album = (album or "").strip()

    hit = None
    if title and artist and duration:
        hit = _lrclib_get("get", {
            "track_name": title,
            "artist_name": artist,
            "album_name": album,
            "duration": duration,
        })
    if hit is None:
        search_params = {"track_name": title, "artist_name": artist} if artist else {"q": title}
        candidates = _lrclib_get("search", search_params) or []
        if isinstance(candidates, list) and candidates:
            def score(item):
                has_synced = 1 if item.get("syncedLyrics") else 0
                has_plain = 1 if item.get("plainLyrics") else 0
                dur_diff = abs((item.get("duration") or 0) - (duration or 0)) if duration else 0
                return (-has_synced, -has_plain, dur_diff)
            hit = min(candidates, key=score)

    if not hit:
        return {"found": False, "synced": "", "plain": "", "track": title, "artist": artist,
                "album": album, "duration": duration, "instrumental": False}
    return {
        "found": True,
        "synced": normalise(hit.get("syncedLyrics") or ""),
        "plain": normalise(hit.get("plainLyrics") or ""),
        "track": hit.get("trackName") or title,
        "artist": hit.get("artistName") or artist,
        "album": hit.get("albumName") or album,
        "duration": hit.get("duration"),
        "instrumental": bool(hit.get("instrumental")),
    }


def import_album(root, tracks, mode="both", emit=None, only_missing=False):
    """Fetch lyrics from LRCLIB and save them in one undoable operation.

    tracks: [{path, title?, artist?, album?}, ...]. Lookup failures are reported per
    track so one bad match doesn't discard the rest of the batch. only_missing skips
    tracks that already have embedded or .lrc lyrics.
    """
    if mode not in MODES:
        raise EditError(f"mode must be one of {MODES}")
    if not tracks:
        raise EditError("no tracks selected")

    report = {"found": 0, "applied": 0, "instrumental": 0, "already_present": 0,
              "missing": [], "failed": {}, "operation": None, "changed": [], "skipped": {}}
    changes = {}
    total = len(tracks)

    for index, item in enumerate(tracks, 1):
        if isinstance(item, str):
            item = {"path": item}
        relative = item.get("path", "")
        name = Path(relative).name or relative
        if only_missing:
            try:
                current = read_lyrics(root, relative)
            except EditError as error:
                report["failed"][relative] = str(error)
                continue
            if current["embedded"].strip() or current["sidecar"].strip():
                report["already_present"] += 1
                if emit:
                    emit(f"Skipping {index}/{total}: already has lyrics — {name}")
                continue
        if emit:
            emit(f"Looking up {index}/{total}: {name}")
        try:
            hit = fetch_lrclib(
                root, relative,
                title=item.get("title"), artist=item.get("artist"),
                album=item.get("album"),
            )
        except EditError as error:
            report["failed"][relative] = str(error)
            continue
        if not hit["found"]:
            report["missing"].append(relative)
            continue
        if hit["instrumental"]:
            report["instrumental"] += 1
        text = hit["synced"] or hit["plain"]
        if not text:
            report["missing"].append(relative)
            continue
        changes[relative] = text
        report["found"] += 1

    if not changes:
        return report
    if emit:
        emit(f"Saving lyrics for {len(changes)} track{'s' if len(changes) != 1 else ''}…")
    result = apply_lyrics(root, changes, mode=mode)
    report.update({
        "operation": result.operation,
        "changed": result.changed,
        "applied": len(result.changed),
        "skipped": {**report["failed"], **result.skipped},
    })
    return report
