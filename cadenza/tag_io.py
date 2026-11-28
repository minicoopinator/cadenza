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
CANONICAL_FIELDS = (
    "title", "artist", "albumartist", "album", "genre", "date", "year",
    "tracknumber", "tracktotal", "discnumber", "disctotal", "composer",
    "conductor", "lyricist", "producer", "remixer", "copyright", "publisher",
    "label", "comment", "description", "lyrics", "bpm", "key", "mood",
    "language", "isrc", "barcode", "catalognumber", "compilation",
    "albumsort", "artistsort", "albumartistsort", "titlesort", "originalartist",
    "originaldate", "narrator", "series", "series_part", "volume", "rating",
)
SEARCH_FIELDS = ("title", "artist", "albumartist", "album", "genre")

_LEADING_ARTICLE = re.compile(r"^the\s+(?=\S)")
_DISC_TRACK_PREFIX = re.compile(r"^(\d+)-(\d+)\s*-\s*")
_TRACK_PREFIX = re.compile(r"^(\d+)\s*[-.]\s*")
_LEADING_NUMBER = re.compile(r"\s*(\d+)")
_LEADING_YEAR = re.compile(r"\s*(\d{4})")
_SLASH = re.compile(r"^(\d+)\s*/\s*(\d+)$")

# ID3 frame -> canonical field.  TXXX descriptions are handled separately.
ID3_FRAMES = {
    "TIT2": "title", "TPE1": "artist", "TPE2": "albumartist", "TALB": "album",
    "TCON": "genre", "TDRC": "date", "TDAT": "date", "TYER": "year",
    "TRCK": "tracknumber", "TPOS": "discnumber", "TCOM": "composer",
    "TPE3": "conductor", "TEXT": "lyricist", "TPUB": "publisher",
    "TCOP": "copyright", "TOPE": "originalartist", "TSOP": "artistsort",
    "TSOA": "albumsort", "TSOT": "titlesort", "TSO2": "albumartistsort",
    "TBPM": "bpm", "TKEY": "key", "TMOO": "mood", "TLAN": "language",
    "COMM": "comment", "USLT": "lyrics", "TDOR": "originaldate",
    "MVNM": "series", "MVIN": "series_part", "TPRO": "volume",
}
ID3_TXXX = {
    "album artist": "albumartist", "albumartist": "albumartist", "compilation": "compilation",
    "disc total": "disctotal", "disctotal": "disctotal", "track total": "tracktotal",
    "tracktotal": "tracktotal", "barcode": "barcode", "catalog number": "catalognumber",
    "catalognumber": "catalognumber", "isrc": "isrc", "label": "label",
    "narrator": "narrator", "composer": "composer", "series": "series",
    "movementname": "series", "mvnm": "series", "series-part": "series_part",
    "seriespart": "series_part", "mvin": "series_part", "volume": "volume",
    "lyrics": "lyrics", "rating": "rating", "mood": "mood", "key": "key",
    "replaygain_track_gain": "replaygain_track_gain",
    "replaygain_album_gain": "replaygain_album_gain",
    "replaygain_track_peak": "replaygain_track_peak",
    "replaygain_album_peak": "replaygain_album_peak",
}

# MP4 atom -> canonical field.
MP4_ATOMS = {
    "\xa9nam": "title", "\xa9ART": "artist", "aART": "albumartist",
    "\xa9alb": "album", "\xa9gen": "genre", "\xa9day": "date",
    "trkn": "tracknumber", "disk": "discnumber", "\xa9wrt": "composer",
    "\xa9too": "encoder", "cprt": "copyright", "\xa9lyr": "lyrics",
    "\xa9cmt": "comment", "\xa9grp": "grouping", "\xa9wrk": "work",
    "\xa9mvn": "movementname", "mvnm": "series", "mvin": "series_part",
    "volm": "volume", "tmpo": "bpm", "key": "key", "mood": "mood",
    "sortn": "titlesort", "soar": "artistsort", "soaa": "albumsort",
    "soal": "albumartistsort", "rtng": "rating", "cpil": "compilation",
}

# iTunes-style freeform atoms carry ReplayGain in MP4 files.
MP4_FREEFORM = {
    "----:com.apple.itunes:rating": "rating",
    "----:com.apple.itunes:replaygain_track_gain": "replaygain_track_gain",
    "----:com.apple.itunes:replaygain_album_gain": "replaygain_album_gain",
    "----:com.apple.itunes:replaygain_track_peak": "replaygain_track_peak",
    "----:com.apple.itunes:replaygain_album_peak": "replaygain_album_peak",
}

# Vorbis comment / APE field names are already lowercase-ish.
GENERIC_ALIASES = {
    "album artist": "albumartist", "album_artist": "albumartist",
    "albumartist": "albumartist", "artist": "artist", "title": "title",
    "album": "album", "genre": "genre", "date": "date", "year": "year",
    "track": "tracknumber", "tracknumber": "tracknumber", "tracknumber/totaltracks": "tracknumber",
    "tracktotal": "tracktotal", "totaltracks": "tracktotal", "disc": "discnumber",
    "discnumber": "discnumber", "discnumber/totaldiscs": "discnumber",
    "disctotal": "disctotal", "totaldiscs": "disctotal", "composer": "composer",
    "conductor": "conductor", "lyricist": "lyricist", "producer": "producer",
    "remixer": "remixer", "copyright": "copyright", "publisher": "publisher",
    "label": "label", "comment": "comment", "description": "description",
    "lyrics": "lyrics", "unsyncedlyrics": "lyrics", "bpm": "bpm", "key": "key",
    "mood": "mood", "language": "language", "isrc": "isrc", "barcode": "barcode",
    "catalognumber": "catalognumber", "catalog number": "catalognumber",
    "compilation": "compilation", "albumsort": "albumsort", "artistsort": "artistsort",
    "albumartistsort": "albumartistsort", "titlesort": "titlesort",
    "originalartist": "originalartist", "originaldate": "originaldate",
    "narrator": "narrator", "series": "series", "movementname": "series",
    "mvnm": "series", "series-part": "series_part", "seriespart": "series_part",
    "mvin": "series_part", "volume": "volume", "rating": "rating",
    "replaygain_track_gain": "replaygain_track_gain",
    "replaygain_album_gain": "replaygain_album_gain",
    "replaygain_track_peak": "replaygain_track_peak",
    "replaygain_album_peak": "replaygain_album_peak",
}

# ASF uses human-readable attribute names.
ASF_ALIASES = {
    "title": "title", "author": "artist", "wm/albumartist": "albumartist",
    "wm/albumtitle": "album", "wm/genre": "genre", "wm/year": "date",
    "wm/tracknumber": "tracknumber", "wm/partofset": "discnumber",
    "wm/composer": "composer", "wm/lyrics": "lyrics", "narrator": "narrator",
    "series": "series", "wm/series": "series", "wm/seriespart": "series_part",
    "series-part": "series_part", "volume": "wm/volume", "wm/volume": "volume",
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
    return str(value)


def _id3_values(tags):
    values = {}
    for frame_id, field in ID3_FRAMES.items():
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
        if atom in tags:
            raw = tags[atom]
            values.setdefault(field, _clean(_mp4_text(v) for v in (raw if isinstance(raw, list) else [raw])))
    for key in tags.keys():
        field = MP4_FREEFORM.get(str(key).lower())
        if not field:
            continue
        raw = tags[key]
        values.setdefault(field, _clean(_mp4_text(v) for v in (raw if isinstance(raw, list) else [raw])))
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
        "has_cover": 0,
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
