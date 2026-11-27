"""Embedded MP4/M4A/M4B chapters and the optional `chapters.bin` sidecar.

The firmware's current chapter model is "one chapter per child track". This module
reads Nero/QuickTime `chpl` chapter markers from MP4-family files and writes an
optional sidecar so a future firmware can override that model without changing
EMDB v4. The sidecar stores EMDB track indices; the paths stay in `library.db`.
"""
import struct
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import vendor  # noqa: F401  (puts the vendored tools on sys.path)
import cover_export
from echo_sync import CardFile, MEBIBYTE

MAGIC = b"EMCH"
VERSION = 1
HEADER = struct.Struct("<4sHHIII")     # magic, version, header size, record size, count, string bytes
RECORD = struct.Struct("<HHIII")       # track, chapter, start ms, duration ms, title offset
CHECKSUM = struct.Struct("<I")
MAX_TITLE_BYTES = 255
MAX_U32 = 0xFFFFFFFF
MAX_CHAPTERS = 255
CHAPTER_SUFFIXES = {".m4a", ".m4b"}
CHPL_TICK_RATE = 10_000_000            # Nero chpl timestamps are 100 ns units
FILE = CardFile("chapters.bin", MEBIBYTE, HEADER.size)


@dataclass(frozen=True)
class Chapter:
    """A chapter tied to a track index in the companion's library model."""
    path: str
    track: int
    index: int
    title: str
    start_ms: int
    duration_ms: int


@dataclass(frozen=True)
class StoredChapter:
    """A decoded chapters.bin record (the path lives in library.db)."""
    track: int
    index: int
    title: str
    start_ms: int
    duration_ms: int


def _atoms(handle, start, end):
    """Yield (type, body offset, end offset) for siblings in an MP4 atom range.

    Only atom headers are read, so a multi-gigabyte mdat is never loaded.
    """
    position = start
    while position + 8 <= end:
        handle.seek(position)
        header = handle.read(8)
        if len(header) != 8:
            return
        size, kind = struct.unpack(">I4s", header)
        atom_header = 8
        if size == 1:
            extended = handle.read(8)
            if len(extended) != 8:
                return
            size = struct.unpack(">Q", extended)[0]
            atom_header = 16
        elif size == 0:
            size = end - position
        if size < atom_header or position + size > end:
            return
        yield kind, position + atom_header, position + size
        position += size


def _find(handle, parent, wanted, skip=0):
    """Find one child atom; `skip` covers containers like `meta` with version/flags."""
    for kind, body, end in _atoms(handle, parent[0] + skip, parent[1]):
        if kind == wanted:
            return body, end
    return None


def _find_path(handle, parent, path):
    for kind, skip in path:
        parent = _find(handle, parent, kind, skip)
        if parent is None:
            return None
    return parent


def _chpl_body(handle, region):
    """Unwrap an iTunes `data` wrapper if the chapter atom has one."""
    body, end = region
    if end - body < 8:
        return region
    handle.seek(body)
    header = handle.read(8)
    if header[4:8] == b"data":
        size = struct.unpack(">I", header[:4])[0]
        if 16 <= size <= end - body:
            return body + 8, body + size
    return region


def parse_chpl(payload):
    """Return [(start_ms, title)] from a `chpl` atom body.

    FFmpeg writes a four-byte version/flags field, four reserved bytes and a
    one-byte count. A few tools use a four-byte count immediately after the
    version field, so both layouts are accepted.
    """
    if len(payload) < 9:
        return []

    def entries(count, position, strict=False):
        result = []
        for _ in range(min(count, MAX_CHAPTERS)):
            if position + 8 > len(payload):
                return None if strict else result
            units = struct.unpack_from(">Q", payload, position)[0]
            position += 8
            if position >= len(payload):
                return None if strict else result
            length = payload[position]
            position += 1
            if length > len(payload) - position:
                return None if strict else result
            raw = payload[position:position + length]
            position += length
            title = raw.decode("utf-8", "replace").replace("\x00", " ").strip()
            start_ms = min(MAX_U32, round(units * 1000 / CHPL_TICK_RATE))
            result.append((start_ms, title))
        return result

    count32 = struct.unpack_from(">I", payload, 4)[0]
    strict32 = entries(count32, 8, strict=True) if count32 else []
    strict8 = entries(payload[8], 9, strict=True)
    # FFmpeg's four reserved bytes make count32 zero; a non-zero count means the
    # alternative four-byte-count layout is present.
    found = strict32 if count32 and strict32 else strict8
    if found is None:
        found = strict32 or []
    return sorted(found, key=lambda item: item[0])


def read_chapters(path):
    """Read embedded chapters from an MP4-family file; [] when absent or malformed."""
    path = Path(path)
    try:
        with path.open("rb") as handle:
            root = (0, path.stat().st_size)
            moov = _find(handle, root, b"moov")
            if moov is None:
                return []
            paths = (((b"udta", 0), (b"chpl", 0)),
                     ((b"udta", 0), (b"meta", 4), (b"ilst", 0), (b"chpl", 0)))
            region = None
            for steps in paths:
                region = _find_path(handle, moov, steps)
                if region is not None:
                    break
            if region is None:  # some tools put the chapter atom on a track
                for kind, body, end in _atoms(handle, moov[0], moov[1]):
                    if kind != b"trak":
                        continue
                    for steps in paths:
                        region = _find_path(handle, (body, end), steps)
                        if region is not None:
                            break
                    if region is not None:
                        break
            if region is None:
                return []
            body, end = _chpl_body(handle, region)
            handle.seek(body)
            return parse_chpl(handle.read(end - body))
    except OSError:
        return []


def _clip_title(title, index):
    text = unicodedata.normalize("NFC", str(title)).replace("\x00", " ").strip()
    if not text:
        text = f"Chapter {index + 1}"
    return text.encode("utf-8", "replace")[:MAX_TITLE_BYTES].decode("utf-8", "ignore")


def collect(root, model):
    """Read all embedded chapters in `model` and tie them to EMDB track indices."""
    found = []
    for track_index, track in enumerate(model.tracks):
        if Path(track.path).suffix.lower() not in CHAPTER_SUFFIXES:
            continue
        markers = read_chapters(Path(root) / track.path)
        if not markers:
            continue
        duration = max(0, min(MAX_U32, int(track.duration_ms)))
        for chapter_index, (start_ms, title) in enumerate(markers):
            start = min(max(0, start_ms), duration)
            end = markers[chapter_index + 1][0] if chapter_index + 1 < len(markers) else duration
            end = min(max(0, end), duration)
            found.append(Chapter(
                path=track.path, track=track_index, index=chapter_index,
                title=_clip_title(title, chapter_index), start_ms=start,
                duration_ms=max(0, end - start)))
    return found


def encode(chapters):
    """Encode chapters into the EMCH sidecar with a trailing FNV-1a checksum."""
    strings = bytearray()
    records = bytearray()
    count = min(len(chapters), MAX_U32)
    strings_start = HEADER.size + count * RECORD.size
    for chapter in chapters:
        title = _clip_title(chapter.title, chapter.index).encode("utf-8")
        # Strings follow the whole record table, not just the records written so far.
        title_offset = strings_start + len(strings)
        records += RECORD.pack(chapter.track & 0xFFFF, chapter.index & 0xFFFF,
                               min(max(0, int(chapter.start_ms)), MAX_U32),
                               min(max(0, int(chapter.duration_ms)), MAX_U32),
                               title_offset)
        strings += title + b"\x00"
    body = HEADER.pack(MAGIC, VERSION, HEADER.size, RECORD.size, count,
                       len(strings)) + records + strings
    return bytes(body) + CHECKSUM.pack(cover_export.fnv1a(body))


def decode(data):
    """Decode and verify an EMCH sidecar. Raises ValueError on a bad file."""
    if len(data) < HEADER.size + CHECKSUM.size:
        raise ValueError("chapters.bin is too short")
    magic, version, header_size, record_size, count, strings_size = HEADER.unpack_from(data)
    if magic != MAGIC or version != VERSION:
        raise ValueError("chapters.bin has an unknown header")
    if header_size != HEADER.size or record_size != RECORD.size:
        raise ValueError("chapters.bin has an unexpected layout")
    records_end = HEADER.size + count * RECORD.size
    checksum_at = records_end + strings_size
    if checksum_at + CHECKSUM.size > len(data):
        raise ValueError("chapters.bin is truncated")
    body = data[:checksum_at]
    expected = CHECKSUM.unpack_from(data, checksum_at)[0]
    if cover_export.fnv1a(body) != expected:
        raise ValueError("chapters.bin checksum mismatch")
    result = []
    for offset in range(HEADER.size, records_end, RECORD.size):
        track, index, start_ms, duration_ms, title_offset = RECORD.unpack_from(data, offset)
        if title_offset < records_end or title_offset >= checksum_at:
            raise ValueError("chapters.bin title offset is out of range")
        title = body[title_offset:].split(b"\x00", 1)[0].decode("utf-8", "replace")
        result.append(StoredChapter(track, index, title, start_ms, duration_ms))
    return result
