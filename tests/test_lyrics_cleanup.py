import hashlib

import pytest

from neopod_companion import cleanup, editor, lyrics
from test_editor import audio_md5, make_audio

LRC = "[00:01.00]Hello\n[00:05.50]World"


@pytest.fixture
def card(tmp_path):
    album = tmp_path / "Album"
    album.mkdir()
    make_audio(album / "a.mp3", ["-c:a", "libmp3lame"])
    make_audio(album / "b.flac", ["-c:a", "flac"])
    make_audio(album / "c.m4a", ["-c:a", "aac"])
    return tmp_path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("name", ["a.mp3", "b.flac", "c.m4a"])
def test_embed_roundtrip_keeps_audio(card, tmp_path_factory, name):
    backups = tmp_path_factory.mktemp("bk")
    track = card / "Album" / name
    before = audio_md5(track)
    result = lyrics.apply_lyrics(card, {f"Album/{name}": "Line one\r\nLine two  "},
                                 mode="embed", backup_root=backups)
    assert result.changed and not result.skipped
    assert lyrics.read_lyrics(card, f"Album/{name}")["embedded"] == "Line one\nLine two"
    assert audio_md5(track) == before
    assert not list((card / "Album").glob(".neopod-tmp-*"))


def test_synced_lrc_sidecar_and_undo(card, tmp_path_factory):
    backups = tmp_path_factory.mktemp("bk")
    mp3 = card / "Album" / "a.mp3"
    original = sha(mp3)
    lyrics.apply_lyrics(card, {"Album/a.mp3": LRC}, mode="both", backup_root=backups)
    info = lyrics.read_lyrics(card, "Album/a.mp3")
    assert info["synced"] and info["has_sidecar"] and info["sidecar"] == LRC
    assert lyrics.scan_lyrics(card)["Album/a.mp3"] == "both"
    editor.undo(backup_root=backups)
    assert sha(mp3) == original and not (card / "Album" / "a.lrc").exists()


def test_empty_text_removes_and_undo_restores_sidecar(card, tmp_path_factory):
    backups = tmp_path_factory.mktemp("bk")
    (card / "Album" / "b.lrc").write_text(LRC)
    lyrics.apply_lyrics(card, {"Album/b.flac": ""}, mode="both", backup_root=backups)
    assert not (card / "Album" / "b.lrc").exists()
    editor.undo(backup_root=backups)
    assert (card / "Album" / "b.lrc").read_text() == LRC


def test_embed_unsupported_format_skipped(card, tmp_path_factory):
    wav = card / "Album" / "d.wav"
    make_audio(wav, ["-c:a", "pcm_s16le"])
    r = lyrics.apply_lyrics(card, {"Album/d.wav": "x"}, mode="embed",
                            backup_root=tmp_path_factory.mktemp("bk"))
    assert "Album/d.wav" in r.skipped and not r.changed
    r = lyrics.apply_lyrics(card, {"Album/d.wav": "x"}, mode="both",
                            backup_root=tmp_path_factory.mktemp("bk2"))
    assert r.changed and (card / "Album" / "d.lrc").exists()


def test_cleanup_scan_protects_music_and_echo(card):
    album = card / "Album"
    (album / ".DS_Store").write_bytes(b"x")
    (album / "._a.mp3").write_bytes(b"x")
    (album / "Thumbs.db").write_bytes(b"x")
    (album / "rip.log").write_text("log")
    (album / "readme.txt").write_text("keep")
    (album / "cover.jpg").write_bytes(b"\xff\xd8")
    (album / "a.lrc").write_text(LRC)            # has a song: keep
    (album / "gone.lrc").write_text(LRC)         # orphan
    (album / ".neopod-tmp-1234.mp3").write_bytes(b"x")
    (card / "Empty" / "Nested").mkdir(parents=True)
    (card / ".Trashes").mkdir()
    (card / ".Trashes" / "501").write_text("x")
    (card / ".echo").mkdir()
    (card / ".echo" / "junk.log").write_text("x")
    (card / "System Volume Information").mkdir()
    (card / "System Volume Information" / "x.log").write_text("x")
    found = {(i["path"], i["category"]) for i in cleanup.scan(card)}
    assert found == {
        ("Album/.DS_Store", "system"), ("Album/._a.mp3", "system"),
        ("Album/Thumbs.db", "system"), ("Album/rip.log", "clutter"),
        ("Album/gone.lrc", "orphan_lyrics"), ("Album/.neopod-tmp-1234.mp3", "temp"),
        (".Trashes", "system"), ("Empty", "empty_dirs"), ("Empty/Nested", "empty_dirs"),
    }
    paths = {p for p, _ in found}
    assert "Album/a.mp3" not in paths and "Album/readme.txt" not in paths
    assert "Album/a.lrc" not in paths and "Album/cover.jpg" not in paths
    assert not any(p.startswith(".echo") or p.startswith("System Volume") for p in paths)


def test_cleanup_remove_and_undo(card, tmp_path_factory):
    backups = tmp_path_factory.mktemp("bk")
    (card / "Album" / ".DS_Store").write_bytes(b"abc")
    (card / "Empty" / "Nested").mkdir(parents=True)
    items = cleanup.scan(card)
    paths = [i["path"] for i in items]
    assert "Empty" in paths
    out = cleanup.remove(card, paths, backup_root=backups)
    assert not out["skipped"] and out["freed"] == 3
    assert not (card / "Album" / ".DS_Store").exists() and not (card / "Empty").exists()
    assert (card / "Album" / "a.mp3").exists()
    editor.undo(backup_root=backups)
    assert (card / "Album" / ".DS_Store").read_bytes() == b"abc"
    assert (card / "Empty" / "Nested").is_dir()


def test_cleanup_remove_rejects_escape_and_audio_is_user_choice(card, tmp_path_factory):
    out = cleanup.remove(card, ["../outside"], backup_root=tmp_path_factory.mktemp("bk"))
    assert out["removed"] == [] and "../outside" in out["skipped"]


def test_import_album_fetches_saves_and_undoes_as_one_operation(card, tmp_path_factory, monkeypatch):
    backups = tmp_path_factory.mktemp("album-bk")
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(backups))
    monkeypatch.setattr(lyrics, "_lrclib_get", lambda endpoint, params: (
        {"syncedLyrics": f"[00:01.00]{params['track_name']}", "plainLyrics": "",
         "trackName": params["track_name"], "artistName": params["artist_name"],
         "albumName": params["album_name"], "instrumental": False}
        if endpoint == "get" and params["track_name"] in ("Alpha", "Beta") else None
    ))
    progress = []
    report = lyrics.import_album(card, [
        {"path": "Album/a.mp3", "title": "Alpha", "artist": "Alice", "album": "Album"},
        {"path": "Album/b.flac", "title": "Beta", "artist": "Alice", "album": "Album"},
        {"path": "Album/c.m4a", "title": "Gamma", "artist": "Alice", "album": "Album"},
    ], mode="lrc", emit=progress.append)

    assert report["found"] == 2 and report["applied"] == 2 and not report["failed"]
    assert report["missing"] == ["Album/c.m4a"]
    assert report["changed"] == ["Album/a.mp3", "Album/b.flac"]
    assert any("Looking up 1/3" in line for line in progress)
    assert any("Saving lyrics for 2 tracks" in line for line in progress)
    assert (card / "Album" / "a.lrc").read_text(encoding="utf-8").strip() == "[00:01.00]Alpha"
    editor.undo()
    assert not (card / "Album" / "a.lrc").exists() and not (card / "Album" / "b.lrc").exists()


def test_import_album_isolates_lookup_failures(card, tmp_path_factory, monkeypatch):
    backups = tmp_path_factory.mktemp("album-fail-bk")
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(backups))

    def fake_get(endpoint, params):
        if endpoint == "get" and params["track_name"] == "Beta":
            raise lyrics.EditError("LRCLIB is down")
        if endpoint == "get":
            return {"syncedLyrics": "", "plainLyrics": "Nice words",
                    "trackName": params["track_name"], "artistName": "Alice",
                    "albumName": "Album", "instrumental": False}
        return []

    monkeypatch.setattr(lyrics, "_lrclib_get", fake_get)
    report = lyrics.import_album(card, [
        {"path": "Album/a.mp3", "title": "Alpha", "artist": "Alice", "album": "Album"},
        {"path": "Album/b.flac", "title": "Beta", "artist": "Alice", "album": "Album"},
    ], mode="both")

    assert report["applied"] == 1 and report["changed"] == ["Album/a.mp3"]
    assert report["failed"] == {"Album/b.flac": "LRCLIB is down"}
    assert report["skipped"]["Album/b.flac"] == "LRCLIB is down"
