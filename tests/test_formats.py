"""Golden-format tests for the firmware's v4 library and 36-byte MESC scan record."""
import subprocess
import sys
from pathlib import Path

import pytest

from neopod_companion import core

MAKER = Path(__file__).with_name("make_test_library.py")


@pytest.fixture(autouse=True)
def _vendored_modules():
    # core imports the vendor shim, which puts these tools on sys.path.
    import echo_sync  # noqa: F401
    import library_index  # noqa: F401


def make_card(root, tracks=2, covers=False):
    root.mkdir(parents=True, exist_ok=True)
    args = [sys.executable, str(MAKER), "--output", str(root), "--tracks", str(tracks),
            "--tracks-per-album", "1"]
    if covers:
        args.append("--covers")
    subprocess.run(args, check=True, capture_output=True)
    return root


def test_emdb_v4_track_record_has_audiobook_fields():
    import library_index

    tags = {"narrator": ["Sam Read"], "series": ["Deep Space"],
            "series-part": ["3"], "volume": ["7"], "title": ["Chapter One"],
            "discnumber": ["1"], "tracknumber": ["1"]}
    track = library_index.track_from_tags("Audiobooks/Deep Space/01.mp3", tags, 1.5)
    assert (track.narrator, track.series, track.series_part, track.volume) == (
        "Sam Read", "Deep Space", 3, 7)

    model = library_index.build_library([track], [])
    data = library_index.encode_library(model)
    magic, version, sections = library_index.HEADER_PREFIX.unpack_from(data)
    assert (magic, version, sections) == (b"EMDB", 4, 10)
    offset, count, record_size, _ = library_index.SECTION_ENTRY.unpack_from(data, 8)
    assert library_index.TRACK_RECORD.size == 34 == record_size and count == 1

    strings_offset = library_index.SECTION_ENTRY.unpack_from(
        data, 8 + 9 * library_index.SECTION_ENTRY.size)[0]

    def string_at(index):
        start = strings_offset + index
        return data[start:data.index(b"\0", start)].decode("utf-8")

    (_, _, _, _, _, _, duration, disc, number, narrator, series,
     series_part, volume) = library_index.TRACK_RECORD.unpack_from(data, offset)
    assert duration == 1500 and disc == 1 and number == 1
    assert string_at(narrator) == "Sam Read"
    assert string_at(series) == "Deep Space"
    assert (series_part, volume) == (3, 7)


def test_track_from_tags_accepts_firmware_aliases():
    import library_index

    track = library_index.track_from_tags("Book/02.mp3", {
        "composer": ["Composer Name"], "movementname": ["Movement Name"],
        "mvin": ["4"], "volume": ["9"],
    }, 0.5)
    assert (track.narrator, track.series, track.series_part, track.volume) == (
        "Composer Name", "Movement Name", 4, 9)


def test_voice_fields_are_extracted_from_id3_tags(tmp_path):
    import library_index
    from mutagen.id3 import ID3, MVIN, MVNM, TCOM, TXXX

    card = make_card(tmp_path / "card")
    path = next(card.glob("*/*/*.mp3"))
    tags = ID3()
    tags.add(TCOM(encoding=3, text=["Sam Read"]))
    tags.add(MVNM(encoding=3, text=["Deep Space"]))
    tags.add(MVIN(encoding=3, text=["3"]))
    tags.add(TXXX(encoding=3, desc="Volume", text=["7"]))
    tags.save(path)

    track = library_index.read_track(card, path)
    assert (track.narrator, track.series, track.series_part, track.volume) == (
        "Sam Read", "Deep Space", 3, 7)


def test_voice_fields_are_extracted_from_vorbis_comments():
    import library_index

    values = library_index.vorbis_values([
        ("COMPOSER", "Sam Read"), ("MOVEMENTNAME", "Deep Space"),
        ("MVIN", "4"), ("VOLUME", "9"),
    ])
    track = library_index.track_from_tags("Audiobooks/Book/01.flac", values, 1.0)
    assert (track.narrator, track.series, track.series_part, track.volume) == (
        "Sam Read", "Deep Space", 4, 9)


def test_spoken_folders_are_indexed_separately_from_music():
    import library_index

    def track(path):
        return library_index.track_from_tags(
            path, {"artist": ["Same Artist"], "albumartist": ["Same Artist"],
                   "album": ["Same Album"], "title": ["Chapter"]}, 1.0)

    music = track("Music/Same Album/01.mp3")
    audiobook = track("Audiobooks/Same Album/01.mp3")
    podcast = track("Podcasts/Same Album/01.mp3")
    assert [library_index.spoken_of(item) for item in (music, audiobook, podcast)] == [0, 1, 1]

    model = library_index.build_library([music, audiobook, podcast])
    assert model.music_tracks == 1 and model.music_albums == 1
    assert len(model.albums) == 2 and [album.spoken for album in model.albums] == [0, 1]
    assert model.music_artists == 1 and len(model.artists) == 2
    assert model.music_album_artists == 1 and len(model.album_artists) == 2
    assert [group.name for group in model.artists] == ["Same Artist", "Same Artist"]


def test_scan_record_is_36_bytes_with_scope_and_version():
    import echo_sync

    print = echo_sync.Fingerprint(True, 0x11223344, 0x55667788, 9)
    record = echo_sync.scan_record(print, "NeoPod v1.8.2", echo_sync.SCOPE_AUDIOBOOK_ONLY)
    assert len(record) == echo_sync.SCAN_RECORD.size == 36
    assert echo_sync.SCAN_RECORD.format == "<4sIII16sB3s"
    magic, first, second, entries, version, scope, tail = echo_sync.SCAN_RECORD.unpack(record)
    assert (magic, first, second, entries) == (b"MESC", 0x11223344, 0x55667788, 9)
    assert version.rstrip(b"\0") == b"NeoPod v1.8.2"
    assert scope == echo_sync.SCOPE_AUDIOBOOK_ONLY and tail == b"\0\0\0"
    assert echo_sync.stored_fingerprint(record) == print
    assert echo_sync.stored_scope(record) == 1
    assert echo_sync.stored_version_text(record) == "NeoPod v1.8.2"
    with pytest.raises(echo_sync.SyncError):
        echo_sync.scan_record(print, "x" * 16)
    with pytest.raises(echo_sync.SyncError):
        echo_sync.scan_record(print, "v1", 9)


def test_audiobook_only_fingerprint_filters_top_level_folders():
    import echo_sync

    root = object()
    listings = {
        root: [echo_sync.CardEntry(b"Music", True, 0, 0, "music"),
               echo_sync.CardEntry(b"AUDIOBOOKS", True, 0, 0, "audiobooks"),
               echo_sync.CardEntry(b"podcasts", True, 0, 0, "podcasts")],
        "music": [echo_sync.CardEntry(b"song.mp3", False, 1, 1)],
        "audiobooks": [echo_sync.CardEntry(b"book.mp3", False, 1, 1)],
        "podcasts": [echo_sync.CardEntry(b"show.mp3", False, 1, 1)],
    }
    lister = lambda location: listings[location]
    full = echo_sync.music_fingerprint(lister, root)
    scoped = echo_sync.music_fingerprint(lister, root, audiobook_only=True)
    assert full.entries == 6
    assert scoped.entries == 2 and scoped.complete
    assert full != scoped
    assert echo_sync.is_audiobook_top_dir(b"Spoken") is True
    assert echo_sync.is_audiobook_top_dir(b"audiobooks!") is False
    assert echo_sync.is_audiobook_top_dir(b" audiobooks ") is False
    assert echo_sync.is_audiobook_top_dir(b"audiobooks") is True
    assert echo_sync.is_audiobook_top_dir(b"AUDIOBOOKS") is True
    assert echo_sync.is_audiobook_top_dir(b"books") is True
    assert echo_sync.fingerprint_counts(b"cover.JPG", False)
    assert not echo_sync.fingerprint_counts(b"System Volume Information", True)


def test_build_records_scope_and_firmware_version(tmp_path):
    import echo_sync

    card = make_card(tmp_path / "card")
    core.build(card, allow_unmounted=True, covers=False, scope="audiobook-only")
    data = (card / ".echo" / "scan.bin").read_bytes()[:36]
    assert echo_sync.stored_scope(data) == 1
    assert echo_sync.stored_version_text(data) == echo_sync.DEFAULT_FIRMWARE_VERSION
    assert core.check_fingerprint(card, scope="audiobook-only")[0]
    assert not core.check_fingerprint(card, scope="full")[0]

    core.build(card, allow_unmounted=True, covers=False, scope=0,
               firmware_version="v0.3.0-test")
    data = (card / ".echo" / "scan.bin").read_bytes()[:36]
    assert echo_sync.stored_scope(data) == 0
    assert echo_sync.stored_version_text(data) == "v0.3.0-test"
    assert core.check_fingerprint(card, firmware_version="v0.3.0-test")[0]
    assert not core.check_fingerprint(card, firmware_version="v1")[0]


def test_stamped_covers_layout_matches_firmware_reader(tmp_path):
    import cover_export

    card = make_card(tmp_path / "card", covers=True)
    report = core.build(card, allow_unmounted=True)
    assert report.covers == 2
    data = (card / ".echo" / "covers.bin").read_bytes()
    magic, version, count, full, half, stamps_start = cover_export.HEADER.unpack_from(data)
    assert (magic, version, full, half) == (b"EMCV", 1, 128, 64)
    slots, expected_stamps, _ = cover_export.stamped_layout(len(data))
    assert count <= slots and stamps_start == expected_stamps
    needed = cover_export.HEADER.size + count * (
        cover_export.ENTRY.size + cover_export.RECORD_BYTES)
    assert needed <= len(data)
    for index in range(count):
        _, record = cover_export.ENTRY.unpack_from(
            data, cover_export.HEADER.size + index * cover_export.ENTRY.size)
        assert record + cover_export.RECORD_BYTES <= len(data)
