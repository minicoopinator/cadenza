"""Format-aware tag reading primitives.

The catalog needs metadata from many audio formats without building player-specific
binary indexes.  This module normalises Mutagen's format-specific tag objects into
canonical field names and keeps *all* values, including multi-value fields, so the
catalog can store them for the editor and graph layers.
"""
from __future__ import annotations

import os
import posixpath
import re
import unicodedata
from pathlib import Path, PurePosixPath

from mutagen import File, MutagenError

AUDIO_SUFFIXES = {
    ".aac", ".aiff", ".aif", ".ape", ".dsf", ".dff", ".flac", ".m4a", ".m4b",
    ".m4r", ".mp3", ".mp4", ".ogg", ".oga", ".opus", ".wav", ".wma",
}
PLAYLIST_SUFFIXES = {".m3u", ".m3u8"}

# Canonical names used throughout Cadenza.  Aliases are mapped per tag format below.
from . import art, fields as _fields  # noqa: E402  (kept here beside the maps it builds)

CANONICAL_FIELDS = tuple(_fields.FIELDS)
SEARCH_FIELDS = ("title", "artist", "albumartist", "album", "genre", "composer",
                 "label", "isrc", "barcode", "narrator", "series")

_LEADING_ARTICLE = re.compile(r"^the\s+(?=\S)")
_DISC_TRACK_PREFIX = re.compile(r"^(\d+)-(\d+)\s*-\s*")
_TRACK_PREFIX = re.compile(r"^(\d+)\s*[-.]\s*")
_LEADING_NUMBER = re.compile(r"\s*(\d+)")
_LEADING_YEAR = re.compile(r"\s*(\d{4})")
_SLASH = re.compile(r"^(\d+)\s*/\s*(\d+)$")

# ID3 frame -> canonical field.  TXXX descriptions are handled separately.
ID3_FRAMES = {frame: name for name, frame in _fields.ID3_FRAMES.items()}
ID3_FRAMES.update({
    "TDAT": "date", "TYER": "year", "TORY": "originaldate", "TIT3": "subtitle",
    "TIT1": "grouping", "TCMP": "compilation", "TSRC": "isrc", "TENC": "encodedby",
    "TSSE": "encodersettings", "TPRO": "volume", "IPLS": "performer",
    "TMCL": "performer", "TIPL": "producer", "USLT": "lyrics", "COMM": "comment",
})
ID3_TXXX = {name.lower(): name for name in _fields.FIELDS
            if name not in _fields.ID3_FRAMES}
for _field, _name in _fields.ID3_TXXX_OVERRIDES.items():
    ID3_TXXX[_name.strip().lower()] = _field
for _field, _key in _fields.VORBIS_KEYS.items():
    ID3_TXXX.setdefault(_key.strip().lower(), _field)
ID3_TXXX.update({
    "album artist": "albumartist", "albumartist": "albumartist",
    "compilation": "compilation", "disc total": "disctotal", "disctotal": "disctotal",
    "track total": "tracktotal", "tracktotal": "tracktotal",
    "catalog number": "catalognumber", "catalognumber": "catalognumber",
    "narrator": "narrator", "composer": "composer", "series": "series",
    "movementname": "series", "mvnm": "series", "series-part": "series_part",
    "seriespart": "series_part", "mvin": "series_part", "volume": "volume",
    "lyrics": "lyrics", "rating": "rating", "mood": "mood", "key": "key",
    "album": "album", "artist": "artist", "title": "title", "genre": "genre",
    "date": "date", "year": "year", "label": "label", "isrc": "isrc", "barcode": "barcode",
})

# MP4 atom -> canonical field.  Freeform atoms are normalised separately below.
MP4_ATOMS = {}
for _field, _atom in _fields.MP4_ATOMS.items():
    MP4_ATOMS.setdefault(_atom, _field)
MP4_ATOMS.update({
    "\xa9too": "encodedby", "rtng": "rating", "key": "key", "mood": "mood",
    "mvnm": "series", "mvin": "series_part", "keyw": "podcastkeywords",
})
MP4_FREEFORM = {}
for _field, _name in _fields.MP4_FREEFORM_NAMES.items():
    MP4_FREEFORM[f"----:com.apple.itunes:{_name.strip().lower()}"] = _field
for _field, _key in _fields.VORBIS_KEYS.items():
    MP4_FREEFORM.setdefault(f"----:com.apple.itunes:{_key.strip().lower()}", _field)

# Vorbis comment / APE field names are already lowercase-ish.
GENERIC_ALIASES = {key.lower(): field for field, key in _fields.VORBIS_KEYS.items()}
GENERIC_ALIASES.update({
    "album artist": "albumartist", "album_artist": "albumartist",
    "track": "tracknumber", "tracknumber/totaltracks": "tracknumber",
    "totaltracks": "tracktotal", "disc": "discnumber",
    "discnumber/totaldiscs": "discnumber", "totaldiscs": "disctotal",
    "unsyncedlyrics": "lyrics", "unsynced lyrics": "lyrics",
    "catalog number": "catalognumber", "encoded by": "encodedby",
    "encoder settings": "encodersettings", "musicbrainz_trackid": "mb_recording_id",
    "movementname": "series", "mvnm": "series", "series-part": "series_part",
    "seriespart": "series_part", "mvin": "series_part", "movement": "series_part",
    "movementtotal": "movementtotal", "replaygain_reference_loudness":
    "replaygain_reference_loudness",
})

# ASF uses human-readable attribute names.
ASF_ALIASES = {key.lower(): field for field, key in _fields.ASF_OVERRIDES.items()}
ASF_ALIASES.update({
    "author": "artist", "wm/albumartist": "albumartist", "wm/albumtitle": "album",
    "wm/genre": "genre", "wm/year": "date", "wm/tracknumber": "tracknumber",
    "wm/partofset": "discnumber", "wm/composer": "composer", "wm/lyrics": "lyrics",
    "series": "series", "wm/series": "series", "volume": "volume",
})


RAW_FORMATS = ("id3", "mp4", "vorbis", "ape", "asf")

# A custom frame whose name is already mapped to a canonical field must use the
# normal editor; otherwise a raw write could silently desynchronise the catalog.
CANONICAL_RAW_KEYS = {
    "id3": {str(key).strip().casefold() for key in ID3_TXXX}
           | {str(key).strip().casefold() for key in ID3_FRAMES},
    "mp4": {str(key).strip().casefold() for key in MP4_ATOMS}
           | {str(key).strip().casefold() for key in MP4_FREEFORM},
    "vorbis": {str(key).strip().casefold() for key in _fields.VORBIS_KEYS.values()}
              | {str(key).strip().casefold() for key in GENERIC_ALIASES},
    "ape": {str(key).strip().casefold() for key in _fields.APE_OVERRIDES.values()}
           | {str(key).strip().casefold() for key in _fields.VORBIS_KEYS.values()},
    "asf": {str(key).strip().casefold() for key in _fields.ASF_OVERRIDES.values()}
           | {str(key).strip().casefold() for key in _fields.VORBIS_KEYS.values()},
}


class TagReadError(Exception):
    """A file could not be read well enough to index."""


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", str(text))


def sort_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _LEADING_ARTICLE.sub("", stripped.casefold().strip())


def visible_files(root, suffixes=None):
    """Yield audio files below ``root`` without following directory symlinks."""
    root = Path(root)
    suffixes = set(suffixes or AUDIO_SUFFIXES)
    skip = {".git", ".hg", ".svn", ".cadenza", "system volume information",
            "$recycle.bin", "node_modules", "__pycache__"}
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d.lower() not in skip
                         and not d.startswith((".", ".tmp")))
        for name in sorted(files):
            path = Path(directory) / name
            if name.startswith(".") or path.suffix.lower() not in suffixes:
                continue
            try:
                if path.is_symlink() or not path.is_file():
                    continue
            except OSError:
                continue
            yield path


def _clean(values):
    out = []
    for value in values:
        text = nfc(value).strip()
        if text and text not in out:
            out.append(text)
    return out


def _frame_text(frame):
    if hasattr(frame, "genres"):
        return list(frame.genres)
    return [str(value) for value in getattr(frame, "text", [])]


def _mp4_text(value):
    if isinstance(value, tuple):
        value = value[0] if value else ""
    if isinstance(value, str):
        return value
    if hasattr(value, "decode"):
        try:
            return value.decode("utf-8", "replace")
        except (TypeError, ValueError):
            return str(value)
    return str(value)


def _id3_values(tags):
    values = {}
    # TRCK/TPOS hold "number/total" in one frame.  The reverse frame map cannot
    # represent both canonical fields, so split them here just like MP4 atoms.
    for frame_id, (number_field, total_field) in (
            ("TRCK", ("tracknumber", "tracktotal")),
            ("TPOS", ("discnumber", "disctotal"))):
        frame = tags.get(frame_id)
        if frame is None:
            continue
        numbers, totals = [], []
        for text in _frame_text(frame):
            number, total = split_pair(text)
            if number:
                numbers.append(str(number))
            if total:
                totals.append(str(total))
        values.setdefault(number_field, _clean(numbers))
        values.setdefault(total_field, _clean(totals))
    for frame_id, field in ID3_FRAMES.items():
        if frame_id in ("TRCK", "TPOS"):
            continue
        frame = tags.get(frame_id)
        if frame is not None:
            values.setdefault(field, _clean(_frame_text(frame)))
    for key, frame in tags.items():
        if not key.startswith("TXXX") or not hasattr(frame, "text"):
            continue
        description = str(getattr(frame, "desc", "")).strip().lower()
        field = ID3_TXXX.get(description)
        if field:
            values.setdefault(field, _clean(_frame_text(frame)))
    return values


def _mp4_values(tags):
    values = {}
    for atom, field in MP4_ATOMS.items():
        if atom not in tags:
            continue
        raw = tags[atom]
        if atom in ("trkn", "disk"):
            numbers, totals = [], []
            for item in (raw if isinstance(raw, list) else [raw]):
                if isinstance(item, tuple) and len(item) > 1:
                    if item[0]:
                        numbers.append(str(item[0]))
                    if item[1]:
                        totals.append(str(item[1]))
            values.setdefault(field, _clean(numbers))
            values.setdefault("tracktotal" if atom == "trkn" else "disctotal", _clean(totals))
            continue
        values.setdefault(field, _clean(
            _mp4_text(v) for v in (raw if isinstance(raw, list) else [raw])))
    for key in tags.keys():
        field = MP4_FREEFORM.get(str(key).lower())
        if not field:
            continue
        raw = tags[key]
        values.setdefault(field, _clean(
            _mp4_text(v) for v in (raw if isinstance(raw, list) else [raw])))
    return values


def _vorbis_values(tags):
    raw = {}
    try:
        items = tags.items()
    except AttributeError:
        return {}
    for key, value in items:
        raw.setdefault(str(key).strip().lower(), []).extend(value if isinstance(value, (list, tuple)) else [value])
    values = {}
    for key, field in GENERIC_ALIASES.items():
        if key in raw:
            values.setdefault(field, _clean(raw[key]))
    # Keep uncommon/unknown fields too; the editor can still show them as raw values.
    for key, value in raw.items():
        if key not in GENERIC_ALIASES:
            values.setdefault(key, _clean(value))
    return values


def _ape_values(tags):
    raw = {str(key).strip().lower(): value for key, value in tags.items()}
    values = {}
    for key, field in GENERIC_ALIASES.items():
        value = raw.get(key)
        if value is not None and getattr(value, "kind", 0) == 0:
            values.setdefault(field, _clean(list(value)))
    return values


def _asf_values(tags):
    values = {}
    for key, value in tags.items():
        name = str(key).strip().lower()
        field = ASF_ALIASES.get(name) or GENERIC_ALIASES.get(name)
        if field:
            values.setdefault(field, _clean(str(v) for v in value))
    return values


def read_values(path) -> dict[str, list[str]]:
    """All normalised tag values from a file, keyed by canonical field name."""
    try:
        audio = File(path)
    except (MutagenError, OSError, ValueError) as error:
        raise TagReadError(str(error)) from error
    if audio is None:
        raise TagReadError("unsupported audio file")
    tags = getattr(audio, "tags", None)
    if tags is None:
        return {}
    try:
        from mutagen.apev2 import APEv2
        from mutagen.asf import ASFTags
        from mutagen.id3 import ID3
        from mutagen.mp4 import MP4Tags

        if isinstance(tags, ID3):
            return _id3_values(tags)
        if isinstance(tags, MP4Tags):
            return _mp4_values(tags)
        if isinstance(tags, APEv2):
            return _ape_values(tags)
        if isinstance(tags, ASFTags):
            return _asf_values(tags)
        return _vorbis_values(tags)
    except Exception as error:  # a malformed frame must not lose the whole library
        raise TagReadError(str(error)) from error


def is_canonical_raw_key(fmt, key):
    """True when ``key`` is already handled as a normal, catalogued field."""
    name = str(key or "").strip().casefold()
    if not name:
        return False
    if name in CANONICAL_RAW_KEYS.get(fmt, set()):
        return True
    # MP4 freeform names are stored as full atoms in the registry, but users type
    # only the part after the last colon.  Check both shapes so a custom write
    # cannot desynchronise a field the normal editor already owns.
    return fmt == "mp4" and f"----:com.apple.itunes:{name}" in CANONICAL_RAW_KEYS["mp4"]


def _raw_text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if hasattr(value, "value") and not isinstance(value, (str, int, float)):
        value = value.value
    if isinstance(value, (list, tuple)):
        return " ; ".join(_raw_text(item) for item in value)
    return str(value)


def _raw_values(values, limit=200):
    out = []
    for value in values if isinstance(values, (list, tuple)) else [values]:
        text = _raw_text(value).strip()
        if text and text not in out:
            out.append(text[:4096])
        if len(out) >= limit:
            break
    return out


def read_raw_frames(path):
    """Return custom, non-registry frames as normalised plain-text operations.

    Each item is ``{format, kind, key, values}``. Canonical fields are skipped so
    the same frame can never be edited through two disagreeing code paths.
    """
    try:
        audio = File(path)
    except (MutagenError, OSError, ValueError) as error:
        raise TagReadError(str(error)) from error
    if audio is None:
        raise TagReadError("unsupported audio file")
    tags = getattr(audio, "tags", None)
    if tags is None:
        return []

    from mutagen.apev2 import APEv2
    from mutagen.asf import ASFTags
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4Tags

    frames = []
    if isinstance(tags, ID3):
        for key, frame in tags.items():
            kind = "TXXX" if key.startswith("TXXX:") else "WXXX" if key.startswith("WXXX:") else None
            if kind is None:
                continue
            description = str(getattr(frame, "desc", "")).strip()
            if is_canonical_raw_key("id3", description):
                continue
            values = (_raw_values(_frame_text(frame)) if kind == "TXXX"
                      else _raw_values(getattr(frame, "url", "")))
            frames.append({"format": "id3", "kind": kind,
                           "key": description, "values": values})
    elif isinstance(tags, MP4Tags):
        for atom, value in tags.items():
            atom = str(atom)
            if not atom.startswith("----:") or atom.casefold() in CANONICAL_RAW_KEYS["mp4"]:
                continue
            name = atom.rsplit(":", 1)[-1].strip()
            if not name:
                continue
            values = _raw_values([_mp4_text(item)
                                  for item in (value if isinstance(value, list) else [value])])
            frames.append({"format": "mp4", "kind": "freeform",
                           "key": name, "values": values})
    elif isinstance(tags, APEv2):
        for key, value in tags.items():
            name = str(key).strip()
            if is_canonical_raw_key("ape", name):
                continue
            if getattr(value, "kind", 0) != 0:  # binary APE items are not text fields
                continue
            frames.append({"format": "ape", "kind": "item",
                           "key": name, "values": _raw_values(value)})
    elif isinstance(tags, ASFTags):
        for key, value in tags.items():
            name = str(key).strip()
            if is_canonical_raw_key("asf", name):
                continue
            frames.append({"format": "asf", "kind": "attribute",
                           "key": name, "values": _raw_values(value)})
    else:
        for key, value in tags.items():
            name = str(key).strip()
            if is_canonical_raw_key("vorbis", name):
                continue
            frames.append({"format": "vorbis", "kind": "comment",
                           "key": name, "values": _raw_values(value)})
    return [frame for frame in frames if frame["key"]]


def first(values, field, default=""):
    found = values.get(field) or []
    return found[0] if found else default


def parse_number(text):
    match = _LEADING_NUMBER.match(str(text or ""))
    return int(match.group(1)) if match else 0


def parse_year(text):
    match = _LEADING_YEAR.search(str(text or ""))
    return int(match.group(1)) if match else 0


def split_pair(text):
    """Return (number, total) from a Mutagen ``3/12`` style value."""
    text = str(text or "").strip()
    if not text:
        return 0, 0
    match = _SLASH.match(text)
    if match:
        return int(match.group(1)), int(match.group(2))
    return parse_number(text), 0


def numbers_from_filename(stem):
    stem = str(stem)
    match = _DISC_TRACK_PREFIX.match(stem)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = _TRACK_PREFIX.match(stem)
    return (0, int(match.group(1))) if match else (0, 0)


def title_from_filename(stem):
    stem = str(stem)
    for pattern in (_DISC_TRACK_PREFIX, _TRACK_PREFIX):
        match = pattern.match(stem)
        if match:
            return stem[match.end():]
    return stem


def _codec_for(path, audio):
    suffix = Path(path).suffix.lower()
    codec = getattr(getattr(audio, "info", None), "codec", None)
    if codec:
        return str(codec)
    return {
        ".mp3": "MP3", ".flac": "FLAC", ".ogg": "Vorbis", ".oga": "Vorbis",
        ".opus": "Opus", ".m4a": "AAC", ".m4b": "AAC", ".mp4": "AAC",
        ".aac": "AAC", ".wav": "PCM", ".aiff": "PCM", ".aif": "PCM",
        ".wma": "WMA", ".ape": "Monkey's Audio", ".dsf": "DSD", ".dff": "DSD",
    }.get(suffix, suffix.lstrip(".").upper())


def read_track_info(path, root=None):
    """Return a dict of catalog columns plus ``tags`` for one audio file."""
    path = Path(path)
    values = read_values(path)
    try:
        audio = File(path)
    except (MutagenError, OSError, ValueError) as error:
        raise TagReadError(str(error)) from error
    if audio is None:
        raise TagReadError("unsupported audio file")
    info = getattr(audio, "info", None)
    duration_ms = int(round((getattr(info, "length", 0) or 0) * 1000))
    bitrate = int((getattr(info, "bitrate", 0) or 0) / 1000)
    sample_rate = int(getattr(info, "sample_rate", 0) or 0)
    channels = int(getattr(info, "channels", 0) or 0)

    artist = first(values, "artist") or first(values, "albumartist") or "Unknown Artist"
    album_artist = first(values, "albumartist") or artist
    date = first(values, "date") or first(values, "year")
    file_disc, file_number = numbers_from_filename(path.stem)
    track_no, track_total = split_pair(first(values, "tracknumber"))
    disc_no, disc_total = split_pair(first(values, "discnumber"))
    track_total = track_total or parse_number(first(values, "tracktotal"))
    disc_total = disc_total or parse_number(first(values, "disctotal"))
    rating_text = first(values, "rating")
    try:
        rating = float(rating_text) if rating_text else None
    except ValueError:
        rating = None

    relative = path.relative_to(root).as_posix() if root else path.as_posix()
    sidecar = path.with_suffix(".lrc")
    has_lyrics = bool(first(values, "lyrics")) or sidecar.is_file()
    return {
        "title": first(values, "title") or title_from_filename(path.stem),
        "artist": artist,
        "album_artist": album_artist,
        "album": first(values, "album") or (path.parent.name if root else "") or "Unknown Album",
        "genre": first(values, "genre") or "Unknown Genre",
        "date": date,
        "year": parse_year(date),
        "track_no": track_no or file_number,
        "track_total": track_total,
        "disc_no": disc_no or file_disc or 1,
        "disc_total": disc_total,
        "duration_ms": duration_ms,
        "bitrate": bitrate,
        "sample_rate": sample_rate,
        "channels": channels,
        "codec": _codec_for(path, audio),
        "rating": rating,
        "favorite": 0,
        "has_cover": int(art.has_cover(path, audio)),
        "has_lyrics": int(has_lyrics),
        "disease_flags": "",
        "_relative": relative,
        "tags": values,
    }


def iter_tag_values(values):
    """Flatten normalised tags into ``(field, position, value)`` rows."""
    for field, items in values.items():
        for position, value in enumerate(items):
            yield field, position, value


def parse_m3u(text):
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def read_playlist(root, path):
    """Return a small object with ``name``, ``folder`` and ``entries``."""
    from types import SimpleNamespace

    data = Path(path).read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    relative = Path(path).relative_to(root).as_posix()
    return SimpleNamespace(
        name=Path(path).stem,
        folder=posixpath.dirname(relative),
        entries=parse_m3u(text),
    )


def _path_parts(path):
    return [part.casefold() for part in str(path).split("/") if part not in ("", ".", "..")]


def _common_suffix_length(first, second):
    length = 0
    while length < min(len(first), len(second)) and first[-1-length] == second[-1-length]:
        length += 1
    return length


class PathIndex:
    """Resolve playlist entries against known library paths, tolerating moved roots."""

    def __init__(self, paths):
        self.exact = {str(path).casefold(): index for index, path in enumerate(paths)}
        self.by_name = {}
        for index, path in enumerate(paths):
            parts = _path_parts(path)
            if parts:
                self.by_name.setdefault(parts[-1], []).append((parts, index))

    def resolve(self, entry, playlist_folder=""):
        if "://" in entry:
            return None
        normalized = entry.replace("\\", "/")
        for candidate in (posixpath.join(playlist_folder, normalized), normalized):
            index = self.exact.get(posixpath.normpath(candidate).casefold())
            if index is not None:
                return index
        parts = _path_parts(normalized)
        if not parts:
            return None
        scored = sorted((( _common_suffix_length(parts, candidate), index)
                         for candidate, index in self.by_name.get(parts[-1], [])), reverse=True)
        if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
            return None
        return scored[0][1]
