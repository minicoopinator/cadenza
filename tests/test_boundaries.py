"""Regression tests for the safety boundaries identified in the code audit.

These are written against the intended behaviour first; the implementation follows.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

from neopod_companion import cache as cache_module
from neopod_companion import cleanup, core, editor, lyrics, rpc

MAKER = Path(__file__).with_name("make_test_library.py")


def make_card(path, tracks=4, covers=True):
    command = [sys.executable, str(MAKER), "--output", str(path), "--tracks", str(tracks),
               "--tracks-per-album", str(tracks)]
    if covers:
        command.append("--covers")
    subprocess.run(command, check=True, capture_output=True)
    return path


def track_of(card):
    return sorted(card.rglob("*.mp3"))[0]


def digest(path):
    return path.read_bytes()


@pytest.fixture
def card(tmp_path, monkeypatch):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    return make_card(tmp_path / "card")


def test_editor_rejects_path_escape(card, tmp_path):
    secret = tmp_path / "secret.mp3"
    secret.write_bytes(track_of(card).read_bytes())
    before = digest(secret)
    with pytest.raises(editor.EditError, match="outside"):
        editor.apply(card, {"../secret.mp3": {"title": "Hacked"}},
                     backup_root=tmp_path / "backups")
    assert digest(secret) == before


def test_lyrics_reject_path_escape(card, tmp_path):
    secret = tmp_path / "secret.mp3"
    secret.write_bytes(track_of(card).read_bytes())
    before = digest(secret)
    with pytest.raises(editor.EditError, match="outside"):
        lyrics.apply_lyrics(card, {"../secret.mp3": "leaked"}, mode="lrc",
                            backup_root=tmp_path / "backups")
    assert digest(secret) == before


def test_playlist_rejects_folder_and_track_escape(card, tmp_path):
    with pytest.raises(core.CompanionError, match="outside"):
        core.write_playlist(card, "Mix", ["../secret.mp3"], folder="Playlists",
                            backup_root=tmp_path / "backups")
    with pytest.raises(core.CompanionError, match="outside"):
        core.write_playlist(card, "Mix", ["ok.mp3"], folder="../outside",
                            backup_root=tmp_path / "backups")
    assert not (tmp_path / "outside").exists()


def test_undo_rejects_operation_escape(card, tmp_path):
    backups = tmp_path / "backups"
    evil = tmp_path / "evil"
    evil.mkdir()
    (evil / "manifest.json").write_text(json.dumps({"root": str(card), "files": [],
                                                    "created": [], "replaced_covers": []}))
    with pytest.raises(editor.EditError, match="outside"):
        editor.undo("../evil", backup_root=backups)


def test_image_path_has_a_size_limit(tmp_path):
    huge = tmp_path / "huge.png"
    huge.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * (rpc.MAX_IMAGE_BYTES + 1))
    with pytest.raises(rpc.RpcError, match="too large"):
        rpc.image_bytes({"image_path": str(huge)})


def test_cleanup_remove_rejects_unscanned_paths(card, tmp_path):
    echo = card / ".echo"
    echo.mkdir(exist_ok=True)
    library = echo / "library.db"
    library.write_bytes(b"important")
    track = track_of(card)
    before = digest(track)
    result = cleanup.remove(card, [".echo/library.db", track.relative_to(card).as_posix()],
                            backup_root=tmp_path / "backups")
    assert result["removed"] == []
    assert library.read_bytes() == b"important"
    assert digest(track) == before


def test_dry_run_reports_no_writes(card):
    report = core.build(card, dry_run=True, allow_unmounted=True)
    assert report.wrote == {}
    assert report.fingerprint_recorded is False
    assert not (card / ".echo" / "library.db").exists()


def test_parser_version_covers_all_vendored_tools(tmp_path, monkeypatch):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    for name in cache_module.PARSER_FILES:
        (vendor / name).write_text("original " + name)
    monkeypatch.setattr(cache_module, "VENDOR", vendor)
    original = cache_module.parser_version()
    # echo_sync decides the fingerprint and the card files; changing it must invalidate.
    (vendor / "echo_sync.py").write_text("changed echo_sync")
    assert cache_module.parser_version() != original


def test_partial_edit_is_undoable(tmp_path, card, monkeypatch):
    backups = tmp_path / "backups"
    tracks = sorted(card.rglob("*.mp3"))[:2]
    changes = {t.relative_to(card).as_posix(): {"title": f"Changed {i}"}
               for i, t in enumerate(tracks)}
    original_replace = editor.os.replace

    def fail_second(source, target):
        if str(target).endswith(tracks[1].name):
            raise OSError("simulated crash")
        return original_replace(source, target)

    monkeypatch.setattr(editor.os, "replace", fail_second)
    result = editor.apply(card, changes, backup_root=backups)
    assert len(result.changed) == 1
    assert editor.list_operations(backups), "a partial edit must leave a manifest"
    assert editor.undo(backup_root=backups) >= 1
    assert editor.read_tags(card, list(changes)[0])["title"] != "Changed 0"


def test_folder_cover_failure_keeps_old_art(card, tmp_path, monkeypatch):
    album = track_of(card).parent
    old = album / "cover.jpg"
    before = digest(old)
    target = album / "cover.jpg"

    def fail_write(self, data):
        raise OSError("card full")

    monkeypatch.setattr(Path, "write_bytes", fail_write)
    image = tmp_path / "new.png"
    Image.new("RGB", (200, 200), (255, 0, 0)).save(image)
    result = editor.apply(card, {track_of(card).relative_to(card).as_posix(): {}},
                          cover=image.read_bytes(), embed=False, folder=True,
                          backup_root=tmp_path / "backups")
    assert digest(target) == before
    assert result.covers_written == []


def test_lyrics_sidecar_write_failure_keeps_old_text(card, tmp_path, monkeypatch):
    track = track_of(card)
    side = track.with_suffix(".lrc")
    side.write_text("original lyrics", encoding="utf-8")
    real_write_text = Path.write_text

    def fail_sidecar(path, data, *args, **kwargs):
        if path.suffix == ".lrc":
            real_write_text(path, data[:3], *args, **kwargs)  # partial write
            raise OSError("card full")
        return real_write_text(path, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_sidecar)
    result = lyrics.apply_lyrics(card, {track.relative_to(card).as_posix(): "new lyrics"},
                                 mode="lrc", backup_root=tmp_path / "backups")
    assert result.changed == []
    assert side.read_text(encoding="utf-8") == "original lyrics"


def test_replaced_playlist_is_undoable(card, tmp_path):
    backups = tmp_path / "backups"
    paths = [t.relative_to(card).as_posix() for t in sorted(card.rglob("*.mp3"))]
    core.write_playlist(card, "Mix", paths[:2], "Playlists", backup_root=backups)
    core.write_playlist(card, "Mix", paths[2:], "Playlists", overwrite=True, backup_root=backups)
    assert editor.list_operations(backups)
    assert editor.undo(backup_root=backups) == 1
    from neopod_companion import playlists
    found = playlists.list_playlists(card, paths)
    mix = [p for p in found if p.name == "Mix"][0]
    assert mix.tracks == paths[:2]
