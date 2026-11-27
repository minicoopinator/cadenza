"""Embedded-chapter parsing and the optional EMCH sidecar."""
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from neopod_companion import chapters, core

MAKER = Path(__file__).with_name("make_test_library.py")


def _audio(path, chapters_file=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
               "sine=frequency=440:duration=4", "-c:a", "aac"]
    if chapters_file is not None:
        command += ["-i", str(chapters_file), "-map_metadata", "1", "-map", "0:a"]
    command.append(str(path))
    subprocess.run(command, check=True, capture_output=True)


def _chaptered_m4b(root):
    root.mkdir(parents=True, exist_ok=True)
    metadata = root.parent / "chapters.txt"
    metadata.write_text(";FFMETADATA1\n"
                        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=2000\ntitle=Opening\n"
                        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=2000\nEND=4000\ntitle=Second\n",
                        encoding="utf-8")
    _audio(root / "book.m4b", metadata)
    return root


def test_parse_chpl_accepts_ffmpeg_and_four_byte_count_layouts():
    ffmpeg = (b"\x01\x00\x00\x00" + b"\x00" * 4 + b"\x02" +
              struct.pack(">Q", 0) + b"\x01A" +
              struct.pack(">Q", 20_000_000) + b"\x01B")
    assert chapters.parse_chpl(ffmpeg) == [(0, "A"), (2000, "B")]

    four_byte_count = (b"\x01\x00\x00\x00" + struct.pack(">I", 1) +
                       struct.pack(">Q", 10_000_000) + b"\x01C")
    assert chapters.parse_chpl(four_byte_count) == [(1000, "C")]

    # The timestamp's high byte looks like a one-byte count here; the reserved
    # four-byte count must win.
    four_byte_count_late = (b"\x01\x00\x00\x00" + struct.pack(">I", 1) +
                            struct.pack(">Q", 30_000_000) + b"\x01D")
    assert chapters.parse_chpl(four_byte_count_late) == [(3000, "D")]


def test_build_writes_emch_sidecar_for_m4b(tmp_path, monkeypatch):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    card = tmp_path / "card"
    _chaptered_m4b(card / "Audiobooks" / "Book")

    report = core.build(card, allow_unmounted=True, covers=False)
    assert report.tracks == 1  # .m4b is indexed like .m4a
    assert report.chapters == 2
    assert report.wrote["chapters.bin"] > 0

    data = (card / ".echo" / "chapters.bin").read_bytes()
    magic, version, header_size, record_size, count, strings_size = chapters.HEADER.unpack_from(data)
    assert (magic, version, header_size, record_size, count) == (
        b"EMCH", 1, chapters.HEADER.size, chapters.RECORD.size, 2)
    assert strings_size == len(b"Opening\0Second\0")
    rows = chapters.decode(data)
    assert [row.title for row in rows] == ["Opening", "Second"]
    assert [row.start_ms for row in rows] == [0, 2000]
    assert [(row.track, row.index) for row in rows] == [(0, 0), (0, 1)]
    assert rows[0].duration_ms == 2000 and rows[1].duration_ms > 1500


def test_dry_run_reports_chapters_without_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    card = tmp_path / "card"
    _chaptered_m4b(card / "Audiobooks" / "Book")

    report = core.build(card, allow_unmounted=True, covers=False, dry_run=True)
    assert report.chapters == 2 and report.wrote == {}
    assert not (card / ".echo").exists()


def test_stale_sidecar_is_removed_when_no_chapters_remain(tmp_path, monkeypatch):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    card = tmp_path / "card"
    _audio(card / "Audiobooks" / "Book" / "book.m4b")
    (card / ".echo").mkdir()
    stale = card / ".echo" / "chapters.bin"
    stale.write_bytes(chapters.encode([
        chapters.Chapter("Audiobooks/Book/book.m4b", 0, 0, "Old", 0, 1000)]))

    report = core.build(card, allow_unmounted=True, covers=False)
    assert report.chapters == 0 and "chapters.bin" not in report.wrote
    assert not stale.exists()


def test_decode_rejects_a_corrupt_checksum():
    data = bytearray(chapters.encode([
        chapters.Chapter("Book/a.m4b", 0, 0, "One", 0, 1000),
        chapters.Chapter("Book/a.m4b", 0, 1, "Two", 1000, 1000)]))
    assert [row.title for row in chapters.decode(bytes(data))] == ["One", "Two"]
    data[-1] ^= 0xFF
    with pytest.raises(ValueError, match="checksum"):
        chapters.decode(bytes(data))
