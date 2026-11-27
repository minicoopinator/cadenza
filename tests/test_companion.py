import subprocess
import sys
from pathlib import Path

import pytest

from neopod_companion import core

MAKER = Path(__file__).with_name("make_test_library.py")


@pytest.fixture(scope="module")
def card(tmp_path_factory):
    root = tmp_path_factory.mktemp("card")
    subprocess.run([sys.executable, str(MAKER), "--output", str(root), "--tracks", "60",
                    "--covers", "--tracks-per-album", "10"], check=True, capture_output=True)
    return root


def test_library_matches_upstream_encoder(card):
    core.build(card, covers=False, allow_unmounted=True)
    import library_index
    tracks, playlists, _ = library_index.scan(card)
    expected = library_index.encode_library(library_index.build_library(tracks, playlists))
    written = (card / ".echo" / "library.db").read_bytes()
    assert written[:len(expected)] == expected


def test_full_build_and_fingerprint(card):
    report = core.build(card, allow_unmounted=True)
    assert report.tracks == 60 and report.covers == 6
    assert report.fingerprint_recorded
    assert core.check_fingerprint(card)[0]


def test_touching_music_invalidates_fingerprint(card):
    core.build(card, allow_unmounted=True)
    import os
    import time
    track = next(card.rglob("*.mp3"))
    later = time.time() + 3600
    os.utime(track, (later, later))
    assert not core.check_fingerprint(card)[0]


def test_unreadable_library_writes_nothing(tmp_path):
    (tmp_path / "bad.mp3").write_bytes(b"not audio")
    with pytest.raises(core.CompanionError):
        core.build(tmp_path, allow_unmounted=True)
    assert not (tmp_path / ".echo" / "library.db").exists()


def test_playlist_roundtrip(card):
    model, _ = core.load_model(card)
    paths = core.tracks_matching(model, genre=model.tracks[0].genre)
    core.write_playlist(card, "mix", paths, "Playlists")
    model, _ = core.load_model(card)
    assert [p for p in model.playlists if p.name == "mix"][0].unresolved == 0
