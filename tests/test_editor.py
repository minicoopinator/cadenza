import io
import shutil
import subprocess

import pytest
from PIL import Image
from mutagen.asf import ASF
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TXXX, WXXX
from mutagen.mp4 import MP4

from cadenza import editor


def relative(library):
    return next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))


def audio_template(directory, suffix):
    codec = {"mp3": "libmp3lame", "flac": "flac", "m4a": "aac", "wma": "wmav2"}[suffix]
    target = directory / f"template.{suffix}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-c:a", codec, str(target)],
                   check=True, capture_output=True)
    return target


def test_edit_backup_verify_and_undo(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    original = (library / track).read_bytes()
    result = editor.apply(library, {track: {"title": "New title", "genre": "Jazz"}})
    assert result.changed == [track]
    assert editor.read_tags(library, track)["title"] == "New title"
    assert (library / track).read_bytes() != original
    restored = editor.undo()
    assert restored == 1
    assert (library / track).read_bytes() == original
    assert editor.read_tags(library, track)["title"] != "New title"


def test_voice_fields_and_validation(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    result = editor.apply(library, {track: {"narrator": "Reader", "series": "Book One",
                                            "series_part": "2", "volume": "3"}})
    assert result.changed == [track]
    tags = editor.read_tags(library, track)
    assert tags["narrator"] == "Reader"
    assert tags["series_part"] == "2"
    invalid = editor.apply(library, {track: {"series_part": "not a number"}})
    assert invalid.changed == []
    assert "whole number" in invalid.skipped[track]


def test_rating_is_written_to_the_file(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    result = editor.apply(library, {track: {"rating": "4.5"}})
    assert result.changed == [track]
    assert editor.read_tags(library, track)["rating"] == "4.5"
    invalid = editor.apply(library, {track: {"rating": "9"}})
    assert invalid.changed == []
    assert "between 0 and 5" in invalid.skipped[track]


def test_embedded_cover_roundtrip(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    image = Image.new("RGB", (300, 220), (10, 40, 90))
    out = io.BytesIO()
    image.save(out, "JPEG")
    result = editor.apply(library, {track: {}}, cover=out.getvalue())
    assert result.changed == [track]
    assert editor.art.chosen_picture(editor.art.embedded_pictures(library / track)) is not None
    assert editor.current_cover(library, track) is not None


def test_cover_preview_is_square_rgb(monkeypatch, tmp_path, library):
    image = Image.new("RGB", (400, 200), (200, 30, 30))
    out = io.BytesIO()
    image.save(out, "JPEG")
    jpeg = editor.prepare_cover(out.getvalue(), max_side=64, square_crop=True)
    rgb, size = editor.device_preview(jpeg)
    assert size == editor.PREVIEW_SIZE
    assert len(rgb) == size * size * 3


def test_path_escape_is_rejected(tmp_path, library):
    with pytest.raises(editor.EditError):
        editor.apply(library, {"../outside.mp3": {"title": "x"}})


def test_no_undo_available(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "empty"))
    with pytest.raises(editor.EditError, match="nothing to undo"):
        editor.undo()


def test_operation_paths_available_before_undo(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    result = editor.apply(library, {track: {"title": "New title"}})
    assert editor.operation_paths(result.operation) == [str(library / track)]
    assert editor.undo(result.operation) == 1
    assert editor.operation_paths(result.operation) == []


def test_id3_tags_are_real_after_edit(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    editor.apply(library, {track: {"title": "Verified"}})
    assert str(ID3(library / track)["TIT2"]) == "Verified"


def test_id3_full_registry_writes_native_frames_and_txxx(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    result = editor.apply(library, {track: {
        "genre": ["Rock", "Jazz"],
        "mb_release_id": "release-123",
        "discsubtitle": ["Part one", "Part two"],
        "tracknumber": "3/12",
    }})
    assert result.changed == [track]
    tags = ID3(library / track)
    assert [str(value) for value in tags["TCON"].text] == ["Rock", "Jazz"]
    assert str(tags["TXXX:MusicBrainz Album Id"].text[0]) == "release-123"
    assert [str(value) for value in tags["TXXX:DISCSUBTITLE"].text] == ["Part one", "Part two"]
    assert str(tags["TRCK"].text[0]) == "3/12"
    found = editor.read_tags(library, track)
    assert found["genre"] == "Rock"
    assert found["mb_release_id"] == "release-123"
    assert found["tracknumber"] == "3"
    assert found["tracktotal"] == "12"


@pytest.mark.parametrize("suffix,edits,check", [
    ("flac",
     {"genre": ["Rock", "Indie"], "label": ["Label A", "Label B"],
      "mb_release_id": "release-456", "replaygain_track_gain": "-6.5 dB"},
     lambda audio: (list(audio["GENRE"]) == ["Rock", "Indie"] and
                    list(audio["LABEL"]) == ["Label A", "Label B"] and
                    list(audio["MUSICBRAINZ_ALBUMID"]) == ["release-456"] and
                    list(audio["REPLAYGAIN_TRACK_GAIN"]) == ["-6.5 dB"])),
    ("m4a",
     {"genre": ["Rock", "Indie"], "tracknumber": "3/12",
      "mb_release_id": "release-789", "narrator": ["Reader A", "Reader B"]},
     lambda audio: (list(audio["\xa9gen"]) == ["Rock", "Indie"] and
                    audio["trkn"] == [(3, 12)] and
                    bytes(audio["----:com.apple.iTunes:MusicBrainz Album Id"][0]) == b"release-789" and
                    [bytes(value) for value in audio["----:com.apple.iTunes:NARRATOR"]] ==
                    [b"Reader A", b"Reader B"])),
])
def test_registry_writes_vorbis_and_mp4_fields(monkeypatch, tmp_path, suffix, edits, check):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    shutil.copy2(audio_template(tmp_path, suffix), root / f"song.{suffix}")
    relative_path = f"song.{suffix}"
    result = editor.apply(root, {relative_path: edits})
    assert result.changed == [relative_path], result.skipped
    audio = MP4(root / relative_path) if suffix == "m4a" else __import__(
        "mutagen.flac", fromlist=["FLAC"]).FLAC(root / relative_path)
    assert check(audio)
    found = editor.read_tags(root, relative_path)
    assert found["mb_release_id"].startswith("release-")
    assert found["genre"] == "Rock"


def test_id3_custom_frames_roundtrip_and_undo(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    original = (library / track).read_bytes()
    result = editor.apply(library, {}, raw_edits={track: [
        {"format": "id3", "kind": "TXXX", "key": "MY SOURCE", "values": ["one", "two"]},
        {"format": "id3", "kind": "WXXX", "key": "MY URL", "values": ["https://example.org"]},
    ]})
    assert result.changed == [track], result.skipped
    assert track in result.raw_changes
    frames = {(frame["kind"], frame["key"]): frame["values"]
              for frame in editor.read_raw_frames(library, track)}
    assert frames[("TXXX", "MY SOURCE")] == ["one", "two"]
    assert frames[("WXXX", "MY URL")] == ["https://example.org"]
    tags = ID3(library / track)
    assert [str(value) for value in tags["TXXX:MY SOURCE"].text] == ["one", "two"]
    assert str(tags["WXXX:MY URL"].url) == "https://example.org"
    assert editor.undo() == 1
    assert (library / track).read_bytes() == original
    assert editor.read_raw_frames(library, track) == []


def test_custom_frame_delete_is_backed_up(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    tags = ID3(library / track)
    tags.add(TXXX(encoding=3, desc="KEEPME", text=["important"]))
    tags.add(TXXX(encoding=3, desc="REMOVEME", text=["gone"]))
    tags.save()
    before = (library / track).read_bytes()
    result = editor.apply(library, {}, raw_edits={track: [
        {"format": "id3", "kind": "TXXX", "key": "REMOVEME", "values": []},
    ]})
    assert result.changed == [track], result.skipped
    keys = [frame["key"] for frame in editor.read_raw_frames(library, track)]
    assert keys == ["KEEPME"]
    assert editor.undo() == 1
    assert (library / track).read_bytes() == before


@pytest.mark.parametrize("suffix,operation,check", [
    ("flac",
     {"format": "vorbis", "kind": "comment", "key": "CUSTOM_TAG", "values": ["alpha", "beta"]},
     lambda audio: list(audio["CUSTOM_TAG"]) == ["alpha", "beta"]),
    ("m4a",
     {"format": "mp4", "kind": "freeform", "key": "Custom Tag", "values": ["alpha", "beta"]},
     lambda audio: [bytes(value) for value in audio[
         next(key for key in audio if str(key).casefold().endswith("custom tag"))]] ==
     [b"alpha", b"beta"]),
    ("wma",
     {"format": "asf", "kind": "attribute", "key": "CustomThing", "values": ["alpha", "beta"]},
     lambda audio: [str(value) for value in audio["CustomThing"]] == ["alpha", "beta"]),
])
def test_format_specific_custom_frames(monkeypatch, tmp_path, suffix, operation, check):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    shutil.copy2(audio_template(tmp_path, suffix), root / f"song.{suffix}")
    relative_path = f"song.{suffix}"
    result = editor.apply(root, {}, raw_edits={relative_path: [operation]})
    assert result.changed == [relative_path], result.skipped
    audio = {"flac": FLAC, "m4a": MP4, "wma": ASF}[suffix](root / relative_path)
    assert check(audio)
    frames = editor.read_raw_frames(root, relative_path)
    matching = [frame for frame in frames if frame["key"].casefold() == operation["key"].casefold()]
    assert len(matching) == 1
    assert matching[0]["format"] == operation["format"]
    assert matching[0]["values"] == operation["values"]


def test_custom_frame_validation_blocks_canonical_and_malformed_writes():
    with pytest.raises(editor.EditError, match="normal field"):
        editor.normalise_raw_edit({"format": "id3", "kind": "TXXX", "key": "artist", "values": ["x"]})
    with pytest.raises(editor.EditError, match="normal field"):
        editor.normalise_raw_edit({"format": "mp4", "kind": "freeform",
                                   "key": "MusicBrainz Track Id", "values": ["x"]})
    with pytest.raises(editor.EditError, match="unsupported custom frame"):
        editor.normalise_raw_edit({"format": "mp3", "kind": "TXXX", "key": "X", "values": ["x"]})
    with pytest.raises(editor.EditError, match="control character"):
        editor.normalise_raw_edit({"format": "vorbis", "kind": "comment", "key": "A\nB", "values": ["x"]})
    with pytest.raises(editor.EditError, match="one URL"):
        editor.normalise_raw_edit({"format": "id3", "kind": "WXXX", "key": "URL",
                                   "values": ["https://a.test", "https://b.test"]})
    with pytest.raises(editor.EditError, match="duplicate"):
        editor.normalise_raw_edits([
            {"format": "vorbis", "kind": "comment", "key": "X", "values": ["a"]},
            {"format": "vorbis", "kind": "comment", "key": "x", "values": ["b"]},
        ])


def test_custom_frame_path_escape_is_rejected(tmp_path, library):
    with pytest.raises(editor.EditError):
        editor.apply(library, {}, raw_edits={"../outside.mp3": [
            {"format": "id3", "kind": "TXXX", "key": "X", "values": ["x"]}]})
