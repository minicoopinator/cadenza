import os
from pathlib import Path

import pytest

from cadenza import cleanup, editor, paths


def test_path_escape_rejects_absolute_and_parent(tmp_path):
    for name in ("/etc/passwd", "../secret", "sub/../../secret", "", "a\0b"):
        with pytest.raises(paths.PathEscape):
            paths.safe_relative(tmp_path, name)
    with pytest.raises(paths.PathEscape):
        paths.safe_operation("../other")


def test_hygiene_only_removes_scanned_items(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    (library / "Thumbs.db").write_bytes(b"junk")
    result = cleanup.remove(library, ["Thumbs.db", "Alice Ash/Album 01/001 - Song 001.mp3"])
    assert result["removed"] == ["Thumbs.db"]
    assert "not in the hygiene scan" in result["skipped"]["Alice Ash/Album 01/001 - Song 001.mp3"]
    assert (library / "Alice Ash" / "Album 01" / "001 - Song 001.mp3").is_file()
    assert editor.undo(result["operation"]) == 1
    assert (library / "Thumbs.db").exists()


def test_backup_is_outside_library(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    track = next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))
    result = editor.apply(library, {track: {"title": "x"}})
    assert result.backup.is_dir()
    assert library.resolve() not in result.backup.resolve().parents
    assert result.backup == tmp_path / "data" / "backups" / result.operation


def test_no_firmware_paths_remain_in_python_runtime():
    root = Path(__file__).resolve().parent.parent / "cadenza"
    forbidden = (".echo", "covers.bin", "scan.bin", "library.db", "chapters.bin",
                 "echo_sync", "library_index", "cover_export", "tag_skim")
    hits = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="replace").casefold()
        for token in forbidden:
            if token.casefold() in text:
                hits.append((path.name, token))
    assert hits == []


def test_no_vendored_firmware_modules():
    root = Path(__file__).resolve().parent.parent / "cadenza"
    assert not (root / "vendor").exists()
    for name in ("cache.py", "chapters.py", "gui.py", "playlist_art.py"):
        assert not (root / name).exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlink test")
def test_symlinked_file_is_not_indexed(tmp_path):
    container = tmp_path / "library"
    container.mkdir()
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"x")
    link = container / "link.mp3"
    link.symlink_to(outside)
    from cadenza import tag_io
    assert list(tag_io.visible_files(container)) == []
