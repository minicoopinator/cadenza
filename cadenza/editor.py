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

from . import art, fields as registry, operations, tag_io
from .paths import PathEscape, safe_operation, safe_relative

# The registry is the single source of truth for what can be edited.  CLI, MCP,
# RPC and the UI all import FIELDS/FIELD_LABELS from here.
FIELDS = registry.WRITE_FIELDS
FIELD_LABELS = registry.FIELD_LABELS
EMBED_SUFFIXES = {".mp3", ".flac", ".m4a", ".mp4", ".m4b", ".aac"}
FOLDER_COVER = "cover.jpg"
MAX_COVER_SIDE = 1000
PREVIEW_SIZE = 128
MAX_SMALL_INT = 65535

# ID3 and MP4 keep track/disc numbers and totals in one physical value.
PAIRS = {
    "tracknumber": ("tracktotal", "TRCK", "trkn"),
    "tracktotal": ("tracknumber", "TRCK", "trkn"),
    "discnumber": ("disctotal", "TPOS", "disk"),
    "disctotal": ("discnumber", "TPOS", "disk"),
}
INTEGER_ATOMS = {"tmpo", "cpil", "pcst", "rtng"}


class EditError(Exception):
    pass


def default_backup_root():
    return Path(os.environ.get("CADENZA_HOME", Path.home() / ".cadenza")) / "backups"


@dataclass
class EditResult:
    operation: str
    changed: list = field(default_factory=list)
    raw_changes: list = field(default_factory=list)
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


def _read_all_tags(path):
    """Editable fields as plain strings; the first value of each tag wins in the UI."""
    try:
        raw = tag_io.read_values(path)
    except Exception:
        raw = {}
    return {key: (raw.get(key) or [""])[0] for key in FIELDS}


def read_tags(root, relative):
    """Plain strings for the editable fields (first value of each tag)."""
    try:
        audio_path, _ = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    return _read_all_tags(audio_path)


def read_raw_frames(root, relative):
    """Custom frames for one track, with library paths checked like every read."""
    try:
        audio_path, _ = safe_relative(root, relative, "track")
    except PathEscape as error:
        raise EditError(str(error)) from error
    try:
        return tag_io.read_raw_frames(audio_path)
    except tag_io.TagReadError as error:
        raise EditError(str(error)) from error


def scan_tracks(root):
    """[(relative path, tags dict)] for every audio file the player would index."""
    root = Path(root)
    rows = []
    empty = {key: "" for key in FIELDS}
    for path in tag_io.visible_files(root):
        relative = path.relative_to(root).as_posix()
        try:
            rows.append((relative, read_tags(root, relative)))
        except EditError:
            rows.append((relative, dict(empty)))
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
    """Return a list of clean values, validating numeric fields."""
    definition = registry.FIELDS.get(key)
    if definition is None or not definition.writable:
        return []
    values = value if isinstance(value, (list, tuple)) else [value]
    cleaned = [str(item).strip() for item in values if str(item).strip()]
    if key in PAIRS:
        index = 1 if key.endswith("total") else 0
        numbers = []
        for text in cleaned:
            number = tag_io.split_pair(text)[index]
            if not number:
                raise EditError(f"{definition.label} must be a whole number")
            numbers.append(str(number))
        cleaned = numbers
    elif definition.numeric and key != "rating":
        numbers = []
        for text in cleaned:
            try:
                number = int(text)
            except ValueError as error:
                raise EditError(f"{definition.label} must be a whole number") from error
            if not 0 <= number <= MAX_SMALL_INT:
                raise EditError(f"{definition.label} must be between 0 and {MAX_SMALL_INT}")
            numbers.append(str(number))
        cleaned = numbers
    elif key == "rating":
        for text in cleaned:
            try:
                rating = float(text)
            except ValueError as error:
                raise EditError("Rating must be a number from 0 to 5") from error
            if not 0 <= rating <= 5:
                raise EditError("Rating must be between 0 and 5")
        cleaned = [f"{float(text):g}" for text in cleaned]
    return cleaned


def normalise_edit(key, value):
    """Public, read-only validation used by previews and the UI."""
    return list(_normalise_edit(key, value))


# Raw/custom frames are deliberately separate from the registry: their names are
# user-chosen, so they need validation instead of a static FieldDef.
RAW_KINDS = {
    "id3": ("TXXX", "WXXX"),
    "mp4": ("freeform",),
    "vorbis": ("comment",),
    "ape": ("item",),
    "asf": ("attribute",),
}
RAW_MAX_KEY = 200
RAW_MAX_VALUES = 50
RAW_MAX_VALUE = 4096


def normalise_raw_edit(operation):
    """Validate one custom-frame write without touching a file."""
    if not isinstance(operation, dict):
        raise EditError("a raw frame must be an object")
    fmt = str(operation.get("format", "")).strip().casefold()
    raw_kind = str(operation.get("kind", "")).strip()
    kind = raw_kind.upper() if raw_kind.upper() in ("TXXX", "WXXX") else raw_kind.casefold()
    if fmt not in RAW_KINDS or kind not in RAW_KINDS[fmt]:
        raise EditError(f"unsupported custom frame type: {fmt}/{kind}")
    key = str(operation.get("key") or operation.get("desc") or "").strip()
    if not key or len(key) > RAW_MAX_KEY:
        raise EditError(f"custom frame name must be 1–{RAW_MAX_KEY} characters")
    if any(ord(character) < 32 or ord(character) == 127 for character in key):
        raise EditError("custom frame name contains a control character")
    if kind == "freeform" and ":" in key:
        raise EditError("MP4 freeform names cannot contain ':'")
    if kind == "comment" and "=" in key:
        raise EditError("Vorbis comment names cannot contain '='")
    if tag_io.is_canonical_raw_key(fmt, key):
        raise EditError(f"'{key}' is a normal field; use the standard editor")
    values = operation.get("values")
    if values is None and "value" in operation:
        values = [operation["value"]]
    if isinstance(values, (str, int, float)):
        values = [values]
    if not isinstance(values, (list, tuple)):
        raise EditError("custom frame values must be a list")
    if len(values) > RAW_MAX_VALUES:
        raise EditError(f"a custom frame can hold at most {RAW_MAX_VALUES} values")
    cleaned = []
    for value in values:
        text = str(value).strip()
        if any(ord(character) < 32 and character not in "\t" for character in text):
            raise EditError("custom frame values cannot contain control characters")
        if len(text) > RAW_MAX_VALUE:
            raise EditError(f"custom frame values must be at most {RAW_MAX_VALUE} characters")
        if text and text not in cleaned:
            cleaned.append(text)
    if kind == "WXXX" and len(cleaned) > 1:
        raise EditError("a WXXX frame holds one URL")
    return {"format": fmt, "kind": kind, "key": key, "values": cleaned}


def normalise_raw_edits(operations):
    """Validate a batch, rejecting duplicate targets before any file is touched."""
    normalised, seen = [], set()
    for operation in operations or []:
        item = normalise_raw_edit(operation)
        identity = (item["format"], item["kind"], item["key"].casefold())
        if identity in seen:
            raise EditError(f"duplicate custom frame: {item['key']}")
        seen.add(identity)
        normalised.append(item)
    return normalised


def _write_raw_edits(tags, path, operations):
    """Apply validated custom-frame operations to an open Mutagen tag object."""
    if not operations:
        return
    from mutagen.apev2 import APEv2
    from mutagen.asf import ASFTags
    from mutagen.id3 import ID3, TXXX, WXXX
    from mutagen.mp4 import MP4FreeForm, MP4Tags

    expected = {"id3": ID3, "mp4": MP4Tags, "ape": APEv2, "asf": ASFTags}
    for item in operations:
        fmt, kind, key, values = (item["format"], item["kind"], item["key"], item["values"])
        wanted = expected.get(fmt)
        if wanted is not None and not isinstance(tags, wanted):
            raise EditError(f"{path.name} cannot hold {fmt.upper()} custom frames")
        if wanted is None and isinstance(tags, (ID3, MP4Tags, APEv2, ASFTags)):
            raise EditError(f"{path.name} cannot hold Vorbis custom comments")
        if fmt == "id3":
            if kind == "TXXX":
                tags.delall(f"TXXX:{key}")
                if values:
                    tags.add(TXXX(encoding=3, desc=key, text=values))
            else:
                tags.delall(f"WXXX:{key}")
                if values:
                    tags.add(WXXX(encoding=3, desc=key, url=values[0]))
        elif fmt == "mp4":
            atom = f"----:com.apple.iTunes:{key}"
            if values:
                tags[atom] = [MP4FreeForm(value.encode("utf-8")) for value in values]
            elif atom in tags:
                del tags[atom]
        elif fmt == "ape":
            if values:
                tags[key] = list(values)
            elif key in tags:
                del tags[key]
        elif fmt == "asf":
            if values:
                tags[key] = list(values)
            elif key in tags:
                del tags[key]
        else:
            name = key.upper()
            if values:
                tags[name] = list(values)
            elif name in tags:
                del tags[name]


def _pair_values(edits, existing, number_field, total_field):
    """Merge edited number/total halves into physical (number, total) rows."""
    numbers = edits.get(number_field)
    totals = edits.get(total_field)
    if numbers is None and totals is None:
        return None
    if numbers is None:
        raw = existing.get(number_field) or existing.get(total_field) or []
        numbers = [str(tag_io.split_pair(value)[0]) for value in raw]
    if totals is None:
        raw = existing.get(total_field) or existing.get(number_field) or []
        totals = [str(tag_io.split_pair(value)[1]) for value in raw]
    rows = []
    for index in range(max(len(numbers or []), len(totals or []))):
        number = numbers[index] if index < len(numbers or []) else "0"
        total = totals[index] if index < len(totals or []) else "0"
        rows.append((str(number), str(total)))
    return rows


def _write_fields(path, edits, raw_edits=None):
    """Write every editable field through format-native keys.

    ``edits`` maps canonical field names to lists of strings; an empty list deletes
    the tag.  Pair fields (track/disc number and total) are combined into the single
    physical frame/atom where the container requires it. ``raw_edits`` holds already
    validated custom-frame operations from :func:`normalise_raw_edits`.
    """
    from mutagen import File
    from mutagen.id3 import ID3, Frames, TXXX
    from mutagen.mp4 import MP4FreeForm, MP4Tags
    from mutagen.apev2 import APEv2
    from mutagen.asf import ASFTags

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

    _write_raw_edits(tags, path, raw_edits or [])
    try:
        existing = tag_io.read_values(path)
    except Exception:
        existing = {}
    pairs = {}
    for number_field, total_field in (("tracknumber", "tracktotal"),
                                      ("discnumber", "disctotal")):
        if number_field in edits or total_field in edits:
            pairs[number_field] = _pair_values(edits, existing, number_field, total_field)

    if isinstance(tags, ID3):
        for field, values in edits.items():
            if field in PAIRS:
                continue
            key = registry.write_key(field, "id3")
            if field in registry.ID3_FRAMES:
                if values:
                    tags.setall(key, [Frames[key](encoding=3, text=values)])
                else:
                    tags.delall(key)
            else:
                tags.delall(f"TXXX:{key}")
                if values:
                    tags.add(TXXX(encoding=3, desc=key, text=values))
        for number_field, rows in pairs.items():
            frame_id = PAIRS[number_field][1]
            texts = []
            for number, total in rows:
                texts.append(f"{number}/{total}" if total != "0" else number)
            if texts:
                tags.setall(frame_id, [Frames[frame_id](encoding=3, text=texts)])
            else:
                tags.delall(frame_id)
        audio.save()
        return

    if isinstance(tags, MP4Tags):
        for field, values in edits.items():
            if field in PAIRS:
                continue
            atom = registry.write_key(field, "mp4")
            if values:
                if atom in INTEGER_ATOMS:
                    tags[atom] = [int(value) for value in values]
                elif atom.startswith("----:"):
                    tags[atom] = [MP4FreeForm(value.encode("utf-8")) for value in values]
                else:
                    tags[atom] = list(values)
            elif atom in tags:
                del tags[atom]
        for number_field, rows in pairs.items():
            atom = PAIRS[number_field][2]
            values = [(int(number) if number else 0, int(total) if total else 0)
                      for number, total in rows]
            if values:
                tags[atom] = values
            elif atom in tags:
                del tags[atom]
        audio.save()
        return

    if isinstance(tags, APEv2):
        for field, values in edits.items():
            if field in PAIRS:
                continue
            key = registry.write_key(field, "ape")
            if values:
                tags[key] = list(values)
            elif key in tags:
                del tags[key]
        for number_field, rows in pairs.items():
            key = registry.write_key(number_field, "ape")
            texts = ["/".join(part for part in row if part != "0") for row in rows]
            if texts:
                tags[key] = texts
            elif key in tags:
                del tags[key]
        audio.save()
        return

    if isinstance(tags, ASFTags):
        for field, values in edits.items():
            if field in PAIRS:
                continue
            key = registry.write_key(field, "asf")
            if values:
                tags[key] = list(values)
            elif key in tags:
                del tags[key]
        for number_field, rows in pairs.items():
            key = registry.write_key(number_field, "asf")
            texts = ["/".join(part for part in row if part != "0") for row in rows]
            if texts:
                tags[key] = texts
            elif key in tags:
                del tags[key]
        audio.save()
        return

    # FLAC, Ogg Vorbis, Opus and any other Vorbis-comment container.
    for field, values in edits.items():
        key = registry.write_key(field, "vorbis")
        if values:
            tags[key] = list(values)
        elif key in tags:
            del tags[key]
    audio.save()


def _values_match(field, expected, found):
    """Compare normalised values, allowing for shared number/total physical tags."""
    expected = list(expected)
    if field in ("tracknumber", "tracktotal", "discnumber", "disctotal"):
        number_field = "tracknumber" if field.startswith("track") else "discnumber"
        raw = found.get(number_field) or found.get(field) or []
        index = 1 if field.endswith("total") else 0
        wanted = [tag_io.split_pair(value)[index] for value in expected]
        actual = [tag_io.split_pair(value)[index] for value in raw]
        return [value for value in wanted if value] == [value for value in actual if value]
    actual = list(found.get(field, []))
    if field == "rating":
        try:
            return [f"{float(value):g}" for value in expected] == [
                f"{float(value):g}" for value in actual]
        except ValueError:
            return expected == actual
    definition = registry.FIELDS.get(field)
    if definition is not None and definition.numeric:
        normalise = lambda values: [str(tag_io.parse_number(value)) for value in values]
        return normalise(expected) == normalise(actual)
    return expected == actual


def _verify(temp, changes, cover, raw_changes=None):
    audio = _open_easy(temp)
    found_values = tag_io.read_values(temp)
    for key, expected in changes.items():
        if not _values_match(key, expected, found_values):
            raise EditError(f"verification failed for {key}: wrote {expected!r}, "
                            f"read {found_values.get(key, [])!r}")
    if raw_changes:
        found_raw = tag_io.read_raw_frames(temp)
        for item in raw_changes:
            matches = [frame["values"] for frame in found_raw
                       if frame["format"] == item["format"]
                       and frame["kind"] == item["kind"]
                       and frame["key"].casefold() == item["key"].casefold()]
            current = matches[0] if matches else []
            if item["values"] != current:
                raise EditError(f"verification failed for custom frame {item['key']}: "
                                f"wrote {item['values']!r}, read {current!r}")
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
          max_side=MAX_COVER_SIDE, square_crop=False, cover_for=None, raw_edits=None,
          deletions=None):
    """changes: {relative path: {field: new value}}. cover: image bytes for the *same set of
    files* (the keys of `changes`, or pass `files=` via changes with empty dicts).
    cover_for: optional {relative path: image bytes} when each file needs its own art.
    raw_edits: {relative path: [custom frame operations]}. deletions: {relative path:
    [field, ...]}, where ``None`` as a change value also means "remove this field".
    Returns EditResult. Nothing is replaced unless its copy verified."""
    root = Path(root)
    changes = changes or {}
    raw_edits = raw_edits or {}
    deletions = deletions or {}
    if not changes and not raw_edits and not deletions:
        raise EditError("no files selected")
    # Several relative strings can name the same file ("./track.mp3", symlinks, repeated
    # RPC entries). Edit it once with all requested fields, so one undo restores it fully.
    merged = {}
    try:
        for relative, fields in changes.items():
            candidate, safe = safe_relative(root, relative, "track")
            entry = merged.setdefault(str(candidate), (candidate, safe, {}, []))
            entry[2].update(fields)
        for relative, frame_operations in raw_edits.items():
            candidate, safe = safe_relative(root, relative, "track")
            entry = merged.setdefault(str(candidate), (candidate, safe, {}, []))
            entry[3].extend(frame_operations or [])
        for relative, fields in deletions.items():
            candidate, safe = safe_relative(root, relative, "track")
            entry = merged.setdefault(str(candidate), (candidate, safe, {}, []))
            names = fields if isinstance(fields, (list, tuple, set, dict)) else [fields]
            for key in names:
                if key not in FIELDS:
                    raise EditError(f"can't delete unknown field: {key}")
                entry[2][key] = None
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

    for index, (original, relative, fields, raw_operations) in enumerate(checked):
        try:
            edits = {}
            inferred_totals = {}
            raw_ops = normalise_raw_edits(raw_operations)
            for key, value in fields.items():
                if value is None:
                    if key not in FIELDS:
                        raise EditError(f"can't delete unknown field: {key}")
                    edits[key] = []  # _write_fields treats an empty list as a deletion
                    continue
                raw_values = value if isinstance(value, (list, tuple)) else [value]
                if key in ("tracknumber", "discnumber"):
                    total_field = PAIRS[key][0]
                    for raw in raw_values:
                        total = tag_io.split_pair(raw)[1]
                        if total:
                            inferred_totals.setdefault(total_field, []).append(str(total))
                for normalised in _normalise_edit(key, value):
                    edits.setdefault(key, []).append(normalised)
            # A "3/12" number edit carries its own total; an explicit total edit wins.
            for total_field, values in inferred_totals.items():
                if total_field not in fields:
                    edits[total_field] = values
        except EditError as error:
            result.skipped[relative] = str(error)
            continue
        if per_cover is not None and str(original) not in per_cover:
            result.skipped[relative] = "no current cover art to resize"
            continue
        file_jpeg = per_cover[str(original)] if per_cover is not None else jpeg
        if per_cover is not None and file_jpeg is None and not edits and not raw_ops:
            result.skipped[relative] = "no current cover art to resize"
            continue
        embeds = file_jpeg is not None and embed
        if not edits and not raw_ops and not embeds:
            continue
        if embeds and original.suffix.lower() not in EMBED_SUFFIXES:
            result.skipped[relative] = f"can't embed art in {original.suffix} (folder cover still applies)"
            embeds = False
            if not edits and not raw_ops:
                continue
        temp = original.with_name(f".cadenza-tmp-{uuid.uuid4().hex[:8]}{original.suffix}")
        try:
            saved = _backup_file(original, backup_dir, f"{index:05d}")
            manifest["files"].append({"path": relative, "backup": str(saved.relative_to(backup_dir))})
            _write_manifest(backup_dir, manifest)
            shutil.copy2(original, temp)
            if edits or raw_ops:
                _write_fields(temp, edits, raw_edits=raw_ops)
            if embeds:
                _embed_cover(temp, file_jpeg)
            _verify(temp, edits, file_jpeg if embeds else None, raw_changes=raw_ops)
            os.replace(temp, original)
            result.changed.append(relative)
            if raw_ops:
                result.raw_changes.append(relative)
        except Exception as error:
            result.skipped[relative] = str(error)
        finally:
            if temp.exists():
                temp.unlink()

    if jpeg is not None and folder:
        for folder_index, directory in enumerate(dict.fromkeys(Path(r).parent for _, r, _, _ in checked)):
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
    for item in manifest.get("moves", []):
        for key in ("from", "to"):
            try:
                target, _ = safe_relative(root, item[key], "backup path")
            except (KeyError, PathEscape):
                continue
            paths.append(str(target))
    return paths


def operation_moves(operation=None, backup_root=None):
    """Renames in an undo record, as ``[{'from': old, 'to': new}]`` pairs."""
    backup_root = Path(backup_root) if backup_root else default_backup_root()
    try:
        operation = safe_operation(operation) if operation is not None else None
    except PathEscape:
        return []
    available = list_operations(backup_root)
    operation = operation or (available[-1] if available else None)
    if not operation:
        return []
    try:
        manifest = json.loads((backup_root / operation / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    root = Path(manifest.get("root", ""))
    moves = []
    for item in manifest.get("moves", []):
        try:
            old, _ = safe_relative(root, item["from"], "backup path")
            new, _ = safe_relative(root, item["to"], "backup path")
        except (KeyError, PathEscape):
            continue
        moves.append({"from": str(old), "to": str(new)})
    return moves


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
    for item in manifest.get("moves", []):
        try:
            saved, _ = safe_relative(backup_dir, item["backup"], "backup file")
            source = restore_target(item["from"])
            target = restore_target(item["to"])
        except (KeyError, PathEscape) as error:
            raise EditError(str(error)) from error
        if saved.exists():
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(saved, source)
            restored += 1
        if target.exists() and target.resolve() != source.resolve():
            target.unlink()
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
    for relative in reversed(manifest.get("created_dirs", [])):
        directory = restore_target(relative)
        try:
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        except OSError:
            pass
    shutil.rmtree(backup_dir)
    return restored
