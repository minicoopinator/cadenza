"""Tag and cover editing with backup, verification and undo.

Every edit works on a hidden temporary copy next to the original, verifies the copy by
re-reading it, and only then swaps it in. Originals are copied to a backup folder in the
Cadenza data directory first, so any operation can be undone."""
import io
import json
import os
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import art, operations, tag_io
from .paths import PathEscape, safe_operation, safe_relative

BASE_FIELDS = ("title", "artist", "albumartist", "album", "genre", "date", "discnumber",
               "tracknumber")
VOICE_FIELDS = ("narrator", "series", "series_part", "volume", "rating")
FIELDS = BASE_FIELDS + VOICE_FIELDS
FIELD_LABELS = {"title": "Title", "artist": "Artist", "albumartist": "Album artist",
                "album": "Album", "genre": "Genre", "date": "Year", "discnumber": "Disc",
                "tracknumber": "Track", "narrator": "Narrator", "series": "Series",
                "series_part": "Series part", "volume": "Volume", "rating": "Rating"}
VOICE_ALIASES = {"narrator": ("narrator", "composer"),
                 "series": ("series", "movementname", "mvnm"),
                 "series_part": ("series_part", "series-part", "seriespart", "mvin"),
                 "volume": ("volume",),
                 "rating": ("rating", "rtng")}
EMBED_SUFFIXES = {".mp3", ".flac", ".m4a", ".mp4", ".m4b", ".aac"}
FOLDER_COVER = "cover.jpg"
MAX_COVER_SIDE = 1000
PREVIEW_SIZE = 128
MAX_SMALL_INT = 65535


class EditError(Exception):
    pass


def default_backup_root():
    return Path(os.environ.get("CADENZA_HOME", Path.home() / ".cadenza")) / "backups"


@dataclass
class EditResult:
    operation: str
    changed: list = field(default_factory=list)
    skipped: dict = field(default_factory=dict)   # relative path -> reason
    covers_written: list = field(default_factory=list)
    backup: Path = None


def _open_easy(path):
    from mutagen import File, MutagenError
    try:
        audio = File(path, easy=True)
    except (MutagenError, OSError) as error:
        raise EditError(f"can't read {path.name}: {error}") from error
    if audio is None:
        raise EditError(f"{path.name} isn't a supported audio file")
    return audio


def _first_alias(values, keys):
    for key in keys:
        for value in values.get(key, []):
            if str(value).strip():
                return str(value).strip()
    return ""


def _read_all_tags(path):
    """All editable fields, using the same tag keys the indexer understands."""
    audio = _open_easy(path)
    values = {}
    for key in BASE_FIELDS:
        try:
            found = audio.tags.get(key) if audio.tags is not None else None
        except Exception:
            found = None
        values[key] = str(found[0]) if found else ""
    try:
        raw = tag_io.read_values(path)
    except Exception:
        raw = {}
    for key in VOICE_FIELDS:
        values[key] = _first_alias(raw, VOICE_ALIASES[key])
    return values


def read_tags(root, relative):
    """Plain strings for the editable fields (first value of each tag)."""
    try:
        audio_path, _ = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    return _read_all_tags(audio_path)


def scan_tracks(root):
    """[(relative path, tags dict)] for every audio file the player would index."""
    root = Path(root)
    rows = []
    for path in tag_io.visible_files(root):
        relative = path.relative_to(root).as_posix()
        try:
            rows.append((relative, read_tags(root, relative)))
        except EditError:
            rows.append((relative, {key: "" for key in FIELDS}))
    return rows


def _image_info(data):
    from PIL import Image, UnidentifiedImageError
    try:
        image = Image.open(io.BytesIO(data))
        width, height = image.size
        return {"width": width, "height": height, "bytes": len(data)}
    except (UnidentifiedImageError, OSError):
        return {"width": None, "height": None, "bytes": len(data)}


def current_cover(root, relative):
    """Bytes of the art the player would use for this track, or None."""
    try:
        _, relative = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    found = art.locate_art(Path(root), [relative])
    return found.data if found is not None else None


def cover_details(root, relative):
    """Inspect active, embedded, and folder cover art (dimensions and byte sizes)."""
    try:
        track, relative = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    embedded = art.chosen_picture(art.embedded_pictures(track))
    folder_file = art.folder_image(track.parent)
    has_cover_jpg = (track.parent / FOLDER_COVER).is_file()
    folder_info = None
    folder_data = None
    if folder_file is not None:
        try:
            folder_data = folder_file.read_bytes()
            folder_info = {
                "filename": folder_file.name,
                "is_cover_jpg": folder_file.name.lower() == FOLDER_COVER,
                **_image_info(folder_data),
            }
        except OSError:
            folder_info = None
    if embedded is not None:
        active_data, source = embedded, "embedded"
    elif folder_data is not None:
        active_data, source = folder_data, "folder"
    else:
        active_data, source = None, None
    return {
        "data": active_data,
        "source": source,
        "active": _image_info(active_data) if active_data is not None else None,
        "embedded": _image_info(embedded) if embedded is not None else None,
        "folder": folder_info,
        "has_cover_jpg": has_cover_jpg,
    }


def prepare_cover(data, max_side=MAX_COVER_SIDE, square_crop=False):
    """Normalise any image to a reasonably sized RGB JPEG; returns bytes."""
    from PIL import Image, UnidentifiedImageError
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise EditError(f"that isn't an image PIL can read: {error}") from error
    image = image.convert("RGB")
    if square_crop:
        image = art.square_crop(image)
    if square_crop and max_side:
        # A square crop at a fixed side keeps every track's art visually consistent.
        image = image.resize((max_side, max_side), Image.Resampling.LANCZOS)
    elif max_side and max(image.size) > max_side:
        image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90, optimize=True)
    return out.getvalue()


def device_preview(data, size=PREVIEW_SIZE):
    """RGB888 preview of a centre-cropped, dithered square thumbnail."""
    from PIL import Image
    image = Image.open(io.BytesIO(data))
    pixels = art.cover_pixels(image, size)
    out = bytearray()
    for value in pixels:
        r, g, b = (value >> 11) & 31, (value >> 5) & 63, value & 31
        out += bytes((r * 255 // 31, g * 255 // 63, b * 255 // 31))
    return bytes(out), size


def _embed_cover(audio_path, jpeg):
    from mutagen import File
    suffix = audio_path.suffix.lower()
    audio = File(audio_path)
    if audio is None:
        raise EditError(f"{audio_path.name} isn't a supported audio file")
    if suffix == ".mp3":
        from mutagen.id3 import APIC, ID3NoHeaderError
        from mutagen.mp3 import MP3
        audio = MP3(audio_path)
        if audio.tags is None:
            audio.add_tags()
        audio.tags.delall("APIC")
        audio.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=jpeg))
    elif suffix == ".flac":
        from mutagen.flac import Picture
        picture = Picture()
        picture.type, picture.mime, picture.data = 3, "image/jpeg", jpeg
        audio.clear_pictures()
        audio.add_picture(picture)
    elif suffix in (".m4a", ".mp4", ".m4b", ".aac"):
        from mutagen.mp4 import MP4Cover
        audio["covr"] = [MP4Cover(jpeg, imageformat=MP4Cover.FORMAT_JPEG)]
    else:
        raise EditError(f"embedding art isn't supported for {suffix} files; use a folder cover")
    audio.save()


def _normalise_edit(key, value):
    value = str(value).strip()
    if key in ("series_part", "volume") and value:
        try:
            number = int(value)
        except ValueError as error:
            raise EditError(f"{FIELD_LABELS[key]} must be a whole number") from error
        if not 0 <= number <= MAX_SMALL_INT:
            raise EditError(f"{FIELD_LABELS[key]} must be between 0 and {MAX_SMALL_INT}")
        return str(number)
    if key == "rating" and value:
        try:
            rating = float(value)
        except ValueError as error:
            raise EditError("Rating must be a number from 0 to 5") from error
        if not 0 <= rating <= 5:
            raise EditError("Rating must be between 0 and 5")
        return f"{rating:g}"
    return value


def _write_voice_tags(path, edits):
    """Write fields mutagen's easy interface doesn't know, in format-native frames."""
    from mutagen import File
    from mutagen.id3 import ID3, MVIN, MVNM, TPRO, TXXX
    from mutagen.mp4 import MP4FreeForm, MP4Tags
    try:
        audio = File(path)
    except Exception as error:
        raise EditError(f"can't read {path.name}: {error}") from error
    if audio is None:
        raise EditError(f"{path.name} isn't a supported audio file")
    tags = audio.tags
    if tags is None:
        try:
            audio.add_tags()
        except Exception as error:
            raise EditError(f"can't add tags to {path.name}: {error}") from error
        tags = audio.tags
    if isinstance(tags, ID3):
        # Narrator uses a TXXX frame so it never collides with composer; volume uses
        # TPRO as a clean numeric home.
        frames = {"series": MVNM, "series_part": MVIN, "volume": TPRO}
        frame_ids = {"series": "MVNM", "series_part": "MVIN", "volume": "TPRO"}
        for key, value in edits.items():
            if key == "narrator":
                tags.delall("TXXX:narrator")
                if value:
                    tags.add(TXXX(encoding=3, desc="narrator", text=[value]))
                continue
            if key == "rating":
                tags.delall("TXXX:rating")
                if value:
                    tags.add(TXXX(encoding=3, desc="rating", text=[value]))
                continue
            frame_id = frame_ids[key]
            if value == "":
                if frame_id in tags:
                    del tags[frame_id]
            else:
                tags.add(frames[key](encoding=3, text=[value]))
        audio.save()
        return
    if isinstance(tags, MP4Tags):
        names = {"narrator": "\xa9wrt", "series": "mvnm", "series_part": "mvin",
                 "volume": "volm"}
        for key, value in edits.items():
            if key == "rating":
                name = "----:com.apple.itunes:rating"
                if value == "":
                    if name in tags:
                        del tags[name]
                else:
                    tags[name] = [MP4FreeForm(value.encode("utf-8"))]
                continue
            name = names[key]
            if value == "":
                if name in tags:
                    del tags[name]
            else:
                tags[name] = [value]
        audio.save()
        return
    from mutagen.apev2 import APEv2
    from mutagen.asf import ASFUnicodeAttribute, ASFTags
    if isinstance(tags, APEv2):
        names = {"narrator": "Narrator", "series": "Series", "series_part": "Series-Part",
                 "volume": "Volume", "rating": "Rating"}
        wrap = lambda value: value
    elif isinstance(tags, ASFTags):
        names = {"narrator": "Narrator", "series": "Series", "series_part": "WM/SeriesPart",
                 "volume": "WM/Volume", "rating": "Rating"}
        wrap = ASFUnicodeAttribute
    else:
        names = {"narrator": "Narrator", "series": "Series", "series_part": "Series-Part",
                 "volume": "Volume", "rating": "rating"}
        wrap = lambda value: [value]
    for key, value in edits.items():
        name = names[key]
        if value == "":
            if name in tags:
                del tags[name]
        else:
            tags[name] = wrap(value)
    audio.save()


def _verify(temp, changes, cover):
    audio = _open_easy(temp)
    found_values = _read_all_tags(temp)
    for key, value in changes.items():
        got = found_values.get(key, "")
        if got != value:
            raise EditError(f"verification failed for {key}: wrote {value!r}, read {got!r}")
    if audio.info is None or audio.info.length <= 0:
        raise EditError("verification failed: the audio stream no longer reads")
    if cover is not None and art.chosen_picture(art.embedded_pictures(temp)) is None:
        raise EditError("verification failed: the embedded cover can't be read back")


def _backup_file(source, backup_dir, tag):
    target = backup_dir / "files" / tag
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


def _write_manifest(backup_dir, manifest):
    """Write the undo record atomically, before and during destructive work."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    temporary = backup_dir / f".manifest-{uuid.uuid4().hex[:8]}"
    temporary.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    os.replace(temporary, backup_dir / "manifest.json")


def apply(root, changes=None, cover=None, embed=True, folder=False, backup_root=None,
          max_side=MAX_COVER_SIDE, square_crop=False, cover_for=None):
    """changes: {relative path: {field: new value}}. cover: image bytes for the *same set of
    files* (the keys of `changes`, or pass `files=` via changes with empty dicts).
    cover_for: optional {relative path: image bytes} when each file needs its own art.
    Returns EditResult. Nothing is replaced unless its copy verified."""
    root = Path(root)
    changes = changes or {}
    if not changes:
        raise EditError("no files selected")
    # Several relative strings can name the same file ("./track.mp3", symlinks, repeated
    # RPC entries). Edit it once with all requested fields, so one undo restores it fully.
    merged = {}
    try:
        for relative, fields in changes.items():
            candidate, safe = safe_relative(root, relative, "track")
            entry = merged.setdefault(str(candidate), (candidate, safe, {}))
            entry[2].update(fields)
    except PathEscape as error:
        raise EditError(str(error)) from error
    checked = list(merged.values())
    jpeg = prepare_cover(cover, max_side=max_side, square_crop=square_crop) if cover is not None else None
    per_cover = None
    if cover_for is not None:
        per_cover = {}
        for relative, data in cover_for.items():
            try:
                candidate, _ = safe_relative(root, relative, "track")
            except PathEscape as error:
                raise EditError(str(error)) from error
            per_cover[str(candidate)] = (prepare_cover(data, max_side=max_side,
                                                       square_crop=square_crop)
                                         if data is not None else None)
    backup_root = Path(backup_root) if backup_root else default_backup_root()
    operation = operations.new_operation()
    backup_dir = backup_root / operation
    result = EditResult(operation, backup=backup_dir)
    manifest = {"root": str(root), "files": [], "created": [], "replaced_covers": []}

    for index, (original, relative, fields) in enumerate(checked):
        try:
            edits = {k: _normalise_edit(k, v) for k, v in fields.items() if k in FIELDS}
        except EditError as error:
            result.skipped[relative] = str(error)
            continue
        base_edits = {k: v for k, v in edits.items() if k in BASE_FIELDS}
        voice_edits = {k: v for k, v in edits.items() if k in VOICE_FIELDS}
        if per_cover is not None and str(original) not in per_cover:
            result.skipped[relative] = "no current cover art to resize"
            continue
        file_jpeg = per_cover[str(original)] if per_cover is not None else jpeg
        if per_cover is not None and file_jpeg is None and not edits:
            result.skipped[relative] = "no current cover art to resize"
            continue
        embeds = file_jpeg is not None and embed
        if not edits and not embeds:
            continue
        if embeds and original.suffix.lower() not in EMBED_SUFFIXES:
            result.skipped[relative] = f"can't embed art in {original.suffix} (folder cover still applies)"
            embeds = False
            if not edits:
                continue
        temp = original.with_name(f".cadenza-tmp-{uuid.uuid4().hex[:8]}{original.suffix}")
        try:
            saved = _backup_file(original, backup_dir, f"{index:05d}")
            manifest["files"].append({"path": relative, "backup": str(saved.relative_to(backup_dir))})
            _write_manifest(backup_dir, manifest)
            shutil.copy2(original, temp)
            if base_edits:
                audio = _open_easy(temp)
                if audio.tags is None:
                    audio.add_tags()
                for key, value in base_edits.items():
                    if value == "":
                        if key in audio.tags:
                            del audio.tags[key]
                    else:
                        audio.tags[key] = [value]
                audio.save()
            if voice_edits:
                _write_voice_tags(temp, voice_edits)
            if embeds:
                _embed_cover(temp, file_jpeg)
            _verify(temp, edits, file_jpeg if embeds else None)
            os.replace(temp, original)
            result.changed.append(relative)
        except Exception as error:
            result.skipped[relative] = str(error)
        finally:
            if temp.exists():
                temp.unlink()

    if jpeg is not None and folder:
        for folder_index, directory in enumerate(dict.fromkeys(Path(r).parent for _, r, _ in checked)):
            relative_cover = (directory / FOLDER_COVER).as_posix()
            try:
                folder_path = root / directory
                old_covers = [old for old in sorted(folder_path.iterdir())
                              if old.is_file() and old.stem.lower() == "cover"
                              and old.suffix.lower() in (".jpg", ".jpeg", ".png")]
                saved_covers = []
                for old in old_covers:
                    # The counter must be unique across the whole operation, not per album:
                    # backups from different folders shared cover-000 and undo restored the
                    # last album's art into every album.
                    tag = f"cover-{folder_index:03d}-{len(saved_covers):03d}"
                    saved = _backup_file(old, backup_dir, tag)
                    saved_covers.append((old, saved))
                    manifest["replaced_covers"].append(
                        {"path": (directory / old.name).as_posix(),
                         "backup": str(saved.relative_to(backup_dir))})
                if saved_covers:
                    _write_manifest(backup_dir, manifest)

                # Write the new cover as a hidden sibling and swap it in; the old art is
                # only removed once the replacement is in place.
                target = folder_path / FOLDER_COVER
                temporary = folder_path / f".cadenza-tmp-{uuid.uuid4().hex[:8]}.jpg"
                try:
                    temporary.write_bytes(jpeg)
                    os.replace(temporary, target)
                finally:
                    if temporary.exists():
                        temporary.unlink()
                for old, _ in saved_covers:
                    if old.name.casefold() == target.name.casefold():
                        continue
                    try:
                        if old.exists() and os.path.samefile(old, target):
                            continue
                    except OSError:
                        pass
                    if old.exists():
                        old.unlink()
                manifest["created"].append(relative_cover)
                result.covers_written.append(relative_cover)
                _write_manifest(backup_dir, manifest)
            except OSError as error:
                result.skipped[relative_cover] = f"can't write folder cover: {error}"

    return result


def bulk_resize_covers(root, relatives, max_side=PREVIEW_SIZE, backup_root=None):
    """Re-embed each track's own active artwork as an exact square, in one undo.

    Music in different folders often has different cover art, so the shared `cover`
    argument of apply() would copy the first album's image to every selected track.
    """
    root = Path(root)
    cover_for = {}
    seen = set()
    for relative in relatives or []:
        try:
            candidate, _ = safe_relative(root, relative, "track")
        except PathEscape as error:
            raise EditError(str(error)) from error
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        cover_for[relative] = current_cover(root, relative)
    if not cover_for:
        raise EditError("no tracks selected")
    if not any(cover_for.values()):
        raise EditError("no current cover art to resize")
    return apply(root, {relative: {} for relative in cover_for}, embed=True, folder=False,
                 backup_root=backup_root, max_side=max_side, square_crop=True,
                 cover_for=cover_for)


def list_operations(backup_root=None):
    backup_root = Path(backup_root) if backup_root else default_backup_root()
    if not backup_root.is_dir():
        return []
    return sorted((p.name for p in backup_root.iterdir() if (p / "manifest.json").exists()),
                  key=operations.operation_sort_key)


def operation_details(backup_root=None):
    """Undoable operations with a short description, for the UI history panel."""
    backup_root = Path(backup_root) if backup_root else default_backup_root()
    return operations.operation_details(backup_root)


def operation_paths(operation=None, backup_root=None):
    """Absolute paths an operation can restore, for a targeted catalog refresh."""
    backup_root = Path(backup_root) if backup_root else default_backup_root()
    try:
        operation = safe_operation(operation) if operation is not None else None
    except PathEscape:
        return []
    operations = list_operations(backup_root)
    operation = operation or (operations[-1] if operations else None)
    if not operation:
        return []
    try:
        manifest = json.loads((backup_root / operation / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    root = Path(manifest["root"])
    paths = []
    for item in manifest["files"] + manifest.get("replaced_covers", []):
        try:
            target, _ = safe_relative(root, item["path"], "backup path")
        except PathEscape:
            continue
        paths.append(str(target))
    return paths


def undo(operation=None, backup_root=None):
    """Restore the files an operation changed. Defaults to the most recent one."""
    backup_root = Path(backup_root) if backup_root else default_backup_root()
    try:
        operation = safe_operation(operation) if operation is not None else None
    except PathEscape as error:
        raise EditError(str(error)) from error
    operations = list_operations(backup_root)
    if not operations:
        raise EditError("nothing to undo")
    operation = operation or operations[-1]
    backup_dir = backup_root / operation
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    root = Path(manifest["root"])

    def restore_target(relative):
        try:
            target, _ = safe_relative(root, relative, "backup path")
        except PathEscape as error:
            raise EditError(str(error)) from error
        return target

    restored = 0
    for item in manifest["files"] + manifest.get("replaced_covers", []):
        try:
            source, _ = safe_relative(backup_dir, item["backup"], "backup file")
        except PathEscape as error:
            raise EditError(str(error)) from error
        target = restore_target(item["path"])
        if source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            restored += 1
    for relative in manifest.get("dirs", []):
        restore_target(relative).mkdir(parents=True, exist_ok=True)
    for relative in manifest["created"]:
        replaced = any(r["path"] == relative for r in manifest["replaced_covers"])
        target = restore_target(relative)
        if target.exists() and not replaced:
            target.unlink()
    shutil.rmtree(backup_dir)
    return restored
