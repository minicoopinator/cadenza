import pytest
from mutagen.id3 import ID3, TXXX, WXXX

from cadenza import editor, pristine


def relative(library):
    return next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))


def add_junk(path):
    tags = ID3(path)
    tags.add(TXXX(encoding=3, desc="SOURCE", text=["Deezer"]))
    tags.add(TXXX(encoding=3, desc="SOURCEID", text=["1587020552"]))
    tags.add(TXXX(encoding=3, desc="KEEPME", text=["important"]))
    tags.add(WXXX(encoding=3, desc="", url="https://example.org/download"))
    tags.save()


def test_scan_finds_source_and_website_without_touching_other_frames(library):
    track = relative(library)
    add_junk(library / track)
    found = pristine.scan(library)
    categories = {item["frame"]: item["category"] for item in found if item["path"] == track}
    assert categories["TXXX:SOURCE"] == "source"
    assert categories["TXXX:SOURCEID"] == "source"
    assert "TXXX:KEEPME" not in categories


def test_apply_is_backed_up_verified_and_undoable(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = relative(library)
    add_junk(library / track)
    original = (library / track).read_bytes()
    selected = [item for item in pristine.scan(library) if item["category"] in ("source", "website")]
    assert len(selected) == 3

    result = pristine.apply(library, selected)
    assert result["changed"] == [track]
    assert len(result["removed"]) == 3
    tags = ID3(library / track)
    assert "TXXX:SOURCE" not in tags
    assert "TXXX:SOURCEID" not in tags
    assert "TXXX:KEEPME" in tags

    assert editor.undo(result["operation"]) == 1
    assert (library / track).read_bytes() == original


def test_only_scanned_frames_can_be_removed(library):
    track = relative(library)
    add_junk(library / track)
    with pytest.raises(editor.EditError, match="current scan"):
        pristine.apply(library, [{"path": track, "frame": "TXXX:KEEPME"}])
    assert "TXXX:KEEPME" in ID3(library / track)
