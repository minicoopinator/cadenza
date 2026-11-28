import shutil
import subprocess

from mutagen.flac import FLAC
from mutagen.id3 import TCON, TPE1, TXXX
from mutagen.mp3 import EasyMP3

from cadenza import tag_io


def audio_template(directory, suffix="mp3"):
    codec = "libmp3lame" if suffix == "mp3" else "flac"
    target = directory / f"template.{suffix}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-c:a", codec, str(target)],
                   check=True, capture_output=True)
    return target


def test_visible_files_only_audio_and_no_hidden(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    (tmp_path / "note.txt").write_bytes(b"x")
    hidden = tmp_path / ".hidden"
    hidden.mkdir()
    (hidden / "b.mp3").write_bytes(b"x")
    assert [p.name for p in tag_io.visible_files(tmp_path)] == ["a.mp3"]


def test_normalisation_and_sort_key():
    assert tag_io.nfc("Café") == "Café"
    assert tag_io.sort_key("The Beatles") == "beatles"
    assert tag_io.sort_key("Björk") == "bjork"


def test_number_parsing():
    assert tag_io.split_pair("3/12") == (3, 12)
    assert tag_io.split_pair("7") == (7, 0)
    assert tag_io.parse_year("1998-04-02") == 1998
    assert tag_io.numbers_from_filename("02-05 - Title") == (2, 5)
    assert tag_io.title_from_filename("05 - Title") == "Title"


def test_multi_value_mp3_tags(tmp_path):
    path = tmp_path / "song.mp3"
    shutil.copy2(audio_template(tmp_path), path)
    audio = EasyMP3(path)
    audio["title"] = "Title"
    audio.save()
    from mutagen.id3 import ID3
    tags = ID3(path)
    tags.add(TPE1(encoding=3, text=["Artist A", "Artist B"]))
    tags.add(TCON(encoding=3, text=["Jazz", "Blues"]))
    tags.add(TXXX(encoding=3, desc="Label", text=["Label One", "Label Two"]))
    tags.save()
    values = tag_io.read_values(path)
    assert values["title"] == ["Title"]
    assert values["artist"] == ["Artist A", "Artist B"]
    assert values["genre"] == ["Jazz", "Blues"]
    assert values["label"] == ["Label One", "Label Two"]
    info = tag_io.read_track_info(path)
    assert info["artist"] == "Artist A"
    assert info["codec"] == "MP3"
    assert info["_relative"].endswith("song.mp3")


def test_flac_vorbis_comments(tmp_path):
    path = tmp_path / "song.flac"
    shutil.copy2(audio_template(tmp_path, "flac"), path)
    audio = FLAC(path)
    audio["title"] = "Flac Title"
    audio["albumartist"] = "Various Artists"
    audio["genre"] = ["Rock", "Indie"]
    audio.save(path)
    values = tag_io.read_values(path)
    assert values["title"] == ["Flac Title"]
    assert values["albumartist"] == ["Various Artists"]
    assert values["genre"] == ["Rock", "Indie"]


def test_unreadable_file_raises(tmp_path):
    path = tmp_path / "broken.mp3"
    path.write_bytes(b"not an audio file")
    try:
        tag_io.read_values(path)
    except tag_io.TagReadError:
        pass
    else:
        raise AssertionError("expected TagReadError")


def test_playlist_parser_and_path_index():
    text = "#EXTM3C\nsong.mp3\n../other.mp3\n"
    assert tag_io.parse_m3u(text) == ["song.mp3", "../other.mp3"]
    index = tag_io.PathIndex(["/lib/Artist/Album/song.mp3"])
    assert index.resolve("Album/song.mp3") == 0
    assert index.resolve("http://example.com/stream") is None
