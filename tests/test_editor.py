import io

import pytest
from PIL import Image
from mutagen.id3 import ID3

from cadenza import editor


def relative(library):
    return next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))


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
