import os
import subprocess
import sys
from pathlib import Path

import pytest

from neopod_companion import core, playlists

MAKER = Path(__file__).with_name("make_test_library.py")


@pytest.fixture
def card(tmp_path):
    subprocess.run([sys.executable, str(MAKER), "--output", str(tmp_path), "--tracks", "30",
                    "--tracks-per-album", "10"], check=True, capture_output=True)
    return tmp_path


def paths_of(card):
    model, _ = core.load_model(card, use_cache=False)
    return [t.path for t in model.tracks]


def test_mixtape_across_albums_keeps_order(card, tmp_path):
    paths = paths_of(card)
    picks = [paths[25], paths[3], paths[14], paths[3]]  # mixed albums, a repeat, not sorted
    core.write_playlist(card, "My Mixtape", picks, "Playlists")
    [mix] = [p for p in playlists.list_playlists(card, paths) if p.name == "My Mixtape"]
    assert mix.tracks == picks and not mix.missing


def test_existing_playlist_is_not_silently_overwritten(card, tmp_path):
    paths = paths_of(card)
    core.write_playlist(card, "Mix", paths[:3], "Playlists")
    with pytest.raises(core.CompanionError):
        core.write_playlist(card, "Mix", paths[3:6], "Playlists")
    backups = tmp_path / "pb"
    core.write_playlist(card, "Mix", paths[3:6], "Playlists", overwrite=True, backup_root=backups)
    assert len(list(backups.iterdir())) == 1
    [mix] = [p for p in playlists.list_playlists(card, paths) if p.name == "Mix"]
    assert mix.tracks == paths[3:6]


def test_missing_entries_are_reported(card):
    paths = paths_of(card)
    (card / "Playlists").mkdir(exist_ok=True)
    (card / "Playlists" / "Old.m3u8").write_text(
        f"#EXTM3U\n../{paths[0]}\n../Gone/deleted.mp3\n", encoding="utf-8")
    [old] = [p for p in playlists.list_playlists(card, paths) if p.name == "Old"]
    assert old.tracks == [paths[0]] and old.missing == ["../Gone/deleted.mp3"]


def test_no_temp_file_left_behind(card):
    core.write_playlist(card, "Clean", paths_of(card)[:2], "Playlists")
    assert not list((card / "Playlists").glob(".neopod-tmp-*"))
