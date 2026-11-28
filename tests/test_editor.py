import hashlib
import io
import subprocess

import pytest
from PIL import Image
from mutagen.id3 import ID3

from neopod_companion import core, editor, operations


def make_audio(path, codec_args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", *codec_args, str(path)], check=True)


def audio_md5(path):
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-map", "0:a",
                          "-f", "md5", "-"], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def jpeg(color=(200, 30, 40), size=(300, 200)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_operation_ids_sort_across_second_boundaries(monkeypatch, tmp_path):
    legacy = ["20261128-235959-999999900-aaaa", "20261129-000000-000000100-bbbb"]
    assert operations.operation_sort_key(legacy[0]) < operations.operation_sort_key(legacy[1])
    for name in reversed(legacy):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "manifest.json").write_text("{}", encoding="utf-8")
    assert editor.list_operations(tmp_path) == legacy

    stamps = iter([1_700_000_000_999_999_900, 1_700_000_001_000_000_100])
    monkeypatch.setattr(operations.time, "time_ns", lambda: next(stamps))
    monkeypatch.setattr(operations.time, "strftime", lambda _format: "20261114")
    assert operations.new_operation() < operations.new_operation()


def test_folder_cover_backups_are_unique_per_album(card, home):
    second = card / "Album2"
    second.mkdir()
    make_audio(second / "d.mp3", ["-c:a", "libmp3lame"])
    first_old = jpeg((200, 30, 40))
    second_old = jpeg((40, 30, 200))
    (card / "Album" / "cover.jpg").write_bytes(first_old)
    (second / "cover.jpg").write_bytes(second_old)

    result = editor.apply(card, {"Album/a.mp3": {}, "Album2/d.mp3": {}},
                          cover=jpeg((9, 9, 9)), embed=False, folder=True, backup_root=home)
    assert not result.skipped
    backups = sorted(p.name for p in (home / result.operation / "files").glob("cover-*"))
    assert len(backups) == 2 and len(set(backups)) == 2
    assert editor.undo(backup_root=home) == 2
    assert (card / "Album" / "cover.jpg").read_bytes() == first_old
    assert (second / "cover.jpg").read_bytes() == second_old


@pytest.fixture
def card(tmp_path):
    album = tmp_path / "Album"
    album.mkdir()
    make_audio(album / "a.mp3", ["-c:a", "libmp3lame"])
    make_audio(album / "b.flac", ["-c:a", "flac"])
    make_audio(album / "c.m4a", ["-c:a", "aac"])
    make_audio(album / "d.wma", ["-c:a", "wmav2"])
    return tmp_path


@pytest.fixture
def home(tmp_path_factory):
    return tmp_path_factory.mktemp("backups")


@pytest.mark.parametrize("name", ["a.mp3", "b.flac", "c.m4a"])
def test_tag_edit_keeps_audio_and_undoes(card, home, name):
    relative = f"Album/{name}"
    path = card / relative
    before_audio, before_file = audio_md5(path), digest(path)
    result = editor.apply(card, {relative: {"title": "Nøw Títle", "artist": "Édith", "date": "1999",
                                            "tracknumber": "7"}}, backup_root=home)
    assert result.changed == [relative] and not result.skipped
    tags = editor.read_tags(card, relative)
    assert tags["title"] == "Nøw Títle" and tags["artist"] == "Édith"
    assert tags["date"] == "1999" and tags["tracknumber"] == "7"
    assert audio_md5(path) == before_audio
    assert not list((card / "Album").glob(".neopod-tmp-*"))
    assert editor.undo(backup_root=home) == 1
    assert digest(path) == before_file


@pytest.mark.parametrize("name", ["a.mp3", "b.flac", "c.m4a"])
def test_voice_tag_edit_roundtrips_and_undoes(card, home, name):
    relative = f"Album/{name}"
    path = card / relative
    before_audio, before_file = audio_md5(path), digest(path)
    result = editor.apply(card, {relative: {"narrator": "Sam Read", "series": "Deep Space",
                                            "series_part": "3", "volume": "7"}}, backup_root=home)
    assert result.changed == [relative] and not result.skipped
    tags = editor.read_tags(card, relative)
    assert (tags["narrator"], tags["series"], tags["series_part"], tags["volume"]) == (
        "Sam Read", "Deep Space", "3", "7")
    assert audio_md5(path) == before_audio

    editor.apply(card, {relative: {"narrator": "", "series": "", "series_part": "", "volume": ""}},
                 backup_root=home)
    cleared = editor.read_tags(card, relative)
    assert all(cleared[key] == "" for key in editor.VOICE_FIELDS)
    assert editor.undo(backup_root=home) == 1
    assert editor.read_tags(card, relative)["narrator"] == "Sam Read"
    assert editor.undo(backup_root=home) == 1
    assert digest(path) == before_file


def test_wma_voice_tag_roundtrips_to_the_index(card, home):
    import library_index

    relative = "Album/d.wma"
    result = editor.apply(card, {relative: {"narrator": "Sam Read", "series": "Deep Space",
                                             "series_part": "3", "volume": "7"}}, backup_root=home)
    assert result.changed == [relative] and not result.skipped
    assert editor.read_tags(card, relative)["narrator"] == "Sam Read"
    track = library_index.read_track(card, card / relative)
    assert (track.narrator, track.series, track.series_part, track.volume) == (
        "Sam Read", "Deep Space", 3, 7)


def test_voice_numbers_are_validated(card, home):
    relative = "Album/a.mp3"
    result = editor.apply(card, {relative: {"series_part": "12"}}, backup_root=home)
    assert result.changed == [relative] and editor.read_tags(card, relative)["series_part"] == "12"
    result = editor.apply(card, {relative: {"volume": "8"}}, backup_root=home)
    assert result.changed == [relative] and editor.read_tags(card, relative)["volume"] == "8"
    assert "TPRO" in ID3(card / relative) and not any(
        key.startswith("TXXX:") for key in ID3(card / relative))
    result = editor.apply(card, {relative: {"volume": "not a number"}}, backup_root=home)
    assert relative in result.skipped and "whole number" in result.skipped[relative]
    result = editor.apply(card, {relative: {"volume": "70000"}}, backup_root=home)
    assert relative in result.skipped and "65535" in result.skipped[relative]


def test_voice_edits_flow_into_library(card, home):
    editor.apply(card, {"Album/a.mp3": {"narrator": "Sam Read", "series": "Deep Space",
                                        "series_part": "3", "volume": "7"}}, backup_root=home)
    model, _ = core.load_model(card)
    track = model.tracks[0]
    assert (track.narrator, track.series, track.series_part, track.volume) == (
        "Sam Read", "Deep Space", 3, 7)


@pytest.mark.parametrize("name", ["a.mp3", "b.flac", "c.m4a"])
def test_embedded_cover(card, home, name):
    relative = f"Album/{name}"
    before_audio = audio_md5(card / relative)
    result = editor.apply(card, {relative: {}}, cover=jpeg(), embed=True, backup_root=home)
    assert result.changed == [relative]
    data = editor.current_cover(card, relative)
    assert data and Image.open(io.BytesIO(data)).size == (300, 200)
    assert audio_md5(card / relative) == before_audio
    rgb, size = editor.device_preview(data)
    assert size == 128 and len(rgb) == 128 * 128 * 3


def test_folder_cover_and_undo_removes_it(card, home):
    changes = {f"Album/{n}": {} for n in ("a.mp3", "b.flac")}
    editor.apply(card, changes, cover=jpeg(), embed=False, folder=True, backup_root=home)
    assert (card / "Album" / "cover.jpg").exists()
    editor.undo(backup_root=home)
    assert not (card / "Album" / "cover.jpg").exists()


def test_existing_folder_png_is_backed_up_and_restored(card, home):
    old = card / "Album" / "cover.png"
    Image.new("RGB", (10, 10), (1, 2, 3)).save(old)
    before = digest(old)
    editor.apply(card, {"Album/a.mp3": {}}, cover=jpeg(), embed=False, folder=True,
                 backup_root=home)
    assert not old.exists() and (card / "Album" / "cover.jpg").exists()
    editor.undo(backup_root=home)
    assert digest(old) == before and not (card / "Album" / "cover.jpg").exists()


def test_bad_file_is_skipped_and_untouched(card, home):
    bad = card / "Album" / "broken.mp3"
    bad.write_bytes(b"not audio at all" * 10)
    before = digest(bad)
    result = editor.apply(card, {"Album/broken.mp3": {"title": "x"}, "Album/a.mp3": {"title": "ok"}},
                          backup_root=home)
    assert "Album/broken.mp3" in result.skipped and result.changed == ["Album/a.mp3"]
    assert digest(bad) == before
    assert not list((card / "Album").glob(".neopod-tmp-*"))


def test_clearing_a_field(card, home):
    editor.apply(card, {"Album/a.mp3": {"genre": "Jazz"}}, backup_root=home)
    editor.apply(card, {"Album/a.mp3": {"genre": ""}}, backup_root=home)
    assert editor.read_tags(card, "Album/a.mp3")["genre"] == ""


def test_edits_flow_into_library(card, home):
    editor.apply(card, {"Album/a.mp3": {"title": "Zebra Song", "artist": "Zed"}}, backup_root=home)
    model, _ = core.load_model(card)
    assert any(g.name == "Zed" for g in model.artists)


def test_not_an_image_is_rejected(card, home):
    with pytest.raises(editor.EditError):
        editor.apply(card, {"Album/a.mp3": {}}, cover=b"nope", backup_root=home)


def test_undo_order_within_one_second(card, home):
    path = card / "Album" / "a.mp3"
    original = digest(path)
    editor.apply(card, {"Album/a.mp3": {"title": "first"}}, backup_root=home)
    editor.apply(card, {"Album/a.mp3": {"title": "second"}}, backup_root=home)
    editor.undo(backup_root=home)
    assert editor.read_tags(card, "Album/a.mp3")["title"] == "first"
    editor.undo(backup_root=home)
    assert digest(path) == original
