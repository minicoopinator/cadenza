import io
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

from neopod_companion import cache as cache_module
from neopod_companion import core, editor

MAKER = Path(__file__).with_name("make_test_library.py")


PAST = time.time() - 3600


def age(root, skip=()):
    past = PAST
    for path in Path(root).rglob("*"):
        if path.is_file() and path.relative_to(root).as_posix() not in skip:
            os.utime(path, (past, past))


@pytest.fixture
def card(tmp_path):
    subprocess.run([sys.executable, str(MAKER), "--output", str(tmp_path), "--tracks", "60",
                    "--covers", "--tracks-per-album", "10"], check=True, capture_output=True)
    age(tmp_path)
    return tmp_path


@pytest.fixture
def dirs(tmp_path_factory):
    return {"cache_dir": tmp_path_factory.mktemp("cache"),
            "backup_root": tmp_path_factory.mktemp("backups")}


def build(card, dirs, **kw):
    return core.build(card, allow_unmounted=True, cache_dir=dirs["cache_dir"], **kw)


def outputs(card):
    echo = card / ".echo"
    return ((echo / "library.db").read_bytes(), (echo / "covers.bin").read_bytes())


def fresh_outputs(card, dirs):
    core.build(card, allow_unmounted=True, use_cache=False)
    return outputs(card)


def test_cold_warm_and_uncached_are_identical(card, dirs):
    cold = build(card, dirs)
    assert cold.cache_stats["tracks_read"] == 60 and cold.cache_stats["covers_rendered"] == 6
    cold_out = outputs(card)
    warm = build(card, dirs)
    assert warm.cache_stats == {"tracks_reused": 60, "tracks_read": 0,
                                "covers_reused": 6, "covers_rendered": 0}
    assert outputs(card) == cold_out == fresh_outputs(card, dirs)


def test_one_edited_track_is_the_only_one_reread(card, dirs):
    build(card, dirs)
    track = next(iter(sorted(card.rglob("*.mp3"))))
    relative = track.relative_to(card).as_posix()
    editor.apply(card, {relative: {"title": "Changed"}}, backup_root=dirs["backup_root"])
    age(card, skip={relative})
    report = build(card, dirs)
    assert report.cache_stats["tracks_read"] == 1 and report.cache_stats["tracks_reused"] == 59
    assert outputs(card) == fresh_outputs(card, dirs)


def test_new_cover_rerenders_only_that_album(card, dirs):
    build(card, dirs)
    track = sorted(card.rglob("*.mp3"))[0].relative_to(card).as_posix()
    buffer = io.BytesIO()
    Image.new("RGB", (300, 300), (10, 200, 10)).save(buffer, "JPEG")
    album_tracks = [r for r, _ in editor.scan_tracks(card)
                    if Path(r).parent == Path(track).parent]
    editor.apply(card, {r: {} for r in album_tracks}, cover=buffer.getvalue(),
                 backup_root=dirs["backup_root"])
    age(card)
    report = build(card, dirs)
    assert report.cache_stats["covers_rendered"] == 1 and report.cache_stats["covers_reused"] == 5
    assert outputs(card) == fresh_outputs(card, dirs)


def test_deleted_files_are_pruned(card, dirs):
    build(card, dirs)
    next(iter(sorted(card.rglob("*.mp3")))).unlink()
    report = build(card, dirs)
    db = next(Path(dirs["cache_dir"]).glob("*.sqlite"))
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 59
    assert report.tracks == 59


def test_fresh_files_are_not_trusted(tmp_path, dirs):
    subprocess.run([sys.executable, str(MAKER), "--output", str(tmp_path), "--tracks", "10",
                    "--tracks-per-album", "10"], check=True, capture_output=True)
    build(tmp_path, dirs, covers=False)
    again = build(tmp_path, dirs, covers=False)
    assert again.cache_stats["tracks_reused"] == 0  # mtimes are newer than the racy window


def test_parser_change_invalidates(card, dirs):
    build(card, dirs)
    db_path = next(Path(dirs["cache_dir"]).glob("*.sqlite"))
    db = sqlite3.connect(db_path)
    db.execute("UPDATE meta SET v='old' WHERE k='parser'")
    db.commit()
    db.close()
    report = build(card, dirs)
    assert report.cache_stats["tracks_read"] == 60


def test_rebuild_cache_flag(card, dirs):
    build(card, dirs)
    report = build(card, dirs, rebuild_cache=True)
    assert report.cache_stats["tracks_read"] == 60
