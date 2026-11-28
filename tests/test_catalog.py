import io
from pathlib import Path

import pytest
from PIL import Image
from mutagen.id3 import APIC, ID3

from cadenza import catalog

from make_test_library import build


def fresh(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    root = store.add_root(library, "Test library")
    return store, root


def test_first_scan_indexes_everything_and_second_scan_reuses(monkeypatch, tmp_path, library):
    store, root = fresh(monkeypatch, tmp_path, library)
    first = store.scan()
    assert first["added"] == 12
    assert first["parsed"] == 12
    assert first["missing"] == 0
    second = store.scan()
    assert second["parsed"] == 0
    assert second["reused"] == 12
    assert store.stats()["tracks"] == 12


def test_scan_records_folder_and_embedded_cover_presence(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    assert store.query({"page_size": 1})["items"][0]["has_cover"] == 1

    bare = tmp_path / "bare"
    build(bare, 1, tracks_per_album=1, covers=False)
    other = tmp_path / "other"
    monkeypatch.setenv("CADENZA_HOME", str(other / "data"))
    empty_store = catalog.Catalog()
    empty_store.add_root(bare, "No covers")
    empty_store.scan()
    assert empty_store.query({"page_size": 1})["items"][0]["has_cover"] == 0

    image = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(image, "JPEG")
    embedded = next(bare.rglob("*.mp3"))
    tags = ID3(embedded)
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, data=image.getvalue()))
    tags.save()
    embedded_store = catalog.Catalog()
    embedded_store.scan()
    assert embedded_store.query({"page_size": 1})["items"][0]["has_cover"] == 1


def test_first_scan_backfills_stale_cover_flags_on_reuse(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    with store.connection() as db:
        db.execute("UPDATE tracks SET has_cover=0")
        db.execute("DELETE FROM meta WHERE key LIKE 'cover_presence_v1:%'")
        db.commit()
    result = store.scan()
    assert result["reused"] == 12
    assert result["covers_backfilled"] == 12
    assert all(item["has_cover"] == 1
               for item in store.query({"page_size": 100})["items"])


def test_dislike_filter_is_distinct_from_no_opinion(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    path = store.query({"page_size": 1})["items"][0]["path"]
    store.feedback(path, liked=False)
    assert store.query({"disliked": True})["total"] == 1
    assert store.query({"liked": True})["total"] == 0
    store.feedback(path, clear_liked=True)
    assert store.query({"disliked": True})["total"] == 0


def test_interrupted_scan_keeps_committed_batches(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    monkeypatch.setattr(catalog, "SCAN_COMMIT_BATCH", 3)
    original = catalog.tag_io.read_track_info
    calls = 0

    def flaky(path, root=None):
        nonlocal calls
        calls += 1
        if calls == 7:
            raise KeyboardInterrupt("simulated interruption")
        return original(path, root=root)

    monkeypatch.setattr(catalog.tag_io, "read_track_info", flaky)
    with pytest.raises(KeyboardInterrupt):
        store.scan()
    # Two complete batches were committed; the uncommitted third one is lost.
    assert catalog.Catalog().stats()["tracks"] == 6


def test_adding_two_files_only_parses_two(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    build(library / "New Artist" / "New Album", 2, tracks_per_album=100)
    report = store.scan()
    assert report["parsed"] == 2, report
    assert report["reused"] == 12
    assert store.stats()["tracks"] == 14


def test_touching_one_file_only_parses_one(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    target = next(library.rglob("*.mp3"))
    target.write_bytes(target.read_bytes())
    report = store.scan()
    assert report["parsed"] == 1
    assert report["reused"] == 11


def test_missing_files_are_marked_not_deleted(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    next(library.rglob("*.mp3")).unlink()
    report = store.scan()
    assert report["missing"] == 1
    assert store.stats()["tracks"] == 11
    assert store.stats()["files"] == 12


def test_search_fts_and_pagination(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    assert store.has_fts
    found = store.query({"q": "Song 001", "page_size": 5})
    assert found["total"] == 1
    assert found["items"][0]["title"] == "Song 001"
    first = store.query({"page": 1, "page_size": 5, "sort": "title"})
    second = store.query({"page": 2, "page_size": 5, "sort": "title"})
    assert len(first["items"]) == 5
    assert len(second["items"]) == 5
    assert first["total"] == 12
    assert first["has_more"]
    assert second["has_more"]
    third = store.query({"page": 3, "page_size": 5, "sort": "title"})
    assert len(third["items"]) == 2 and not third["has_more"]
    filtered = store.query({"artist": "Bea Brook"})
    assert filtered["total"] == 4


def test_explicit_sort_direction(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    asc = [item["path"] for item in store.query(
        {"page_size": 50, "sort": "path", "sort_dir": "asc"})["items"]]
    desc = [item["path"] for item in store.query(
        {"page_size": 50, "sort": "path", "sort_dir": "desc"})["items"]]
    assert len(asc) == 12
    assert desc == list(reversed(asc))
    assert store.query({"page_size": 1, "sort": "genre", "sort_dir": "asc"})["total"] == 12


def test_refreshing_several_paths_uses_each_own_file_id(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    paths = [item["path"] for item in store.query({"page_size": 3})["items"]]
    assert store.refresh_paths(paths)["refreshed"] == 3


def test_refresh_paths_preserves_taste_signals(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    path = store.query({"page_size": 1})["items"][0]["path"]
    store.feedback(path, played=True, liked=True, favorite=True, skipped=True)
    assert store.refresh_paths([path])["refreshed"] == 1
    track = store.query({"page_size": 1})["items"][0]
    assert track["play_count"] == 1
    assert track["skip_count"] == 1
    assert track["liked"] == 1
    assert track["favorite"] == 1


def test_root_management_and_parser_version(monkeypatch, tmp_path, library):
    store, root = fresh(monkeypatch, tmp_path, library)
    store.scan()
    assert root["path"] == str(library.resolve())
    roots = store.list_roots()
    assert len(roots) == 1 and roots[0]["tracks"] == 12
    store.set_root_enabled(root["id"], False)
    assert store.list_roots()[0]["enabled"] == 0
    store.remove_root(root["id"])
    assert store.stats()["roots"] == 0
    assert store.stats()["tracks"] == 0


def test_relative_paths_are_exposed(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    track = store.query({"page_size": 1})["items"][0]
    assert not Path(track["relative"]).is_absolute()
    assert (library / track["relative"]).is_file()


def test_grouped_views_letters_and_folder_tree(monkeypatch, tmp_path, library):
    store, root = fresh(monkeypatch, tmp_path, library)
    store.scan()
    artists = store.groups("artists", {"page_size": 50})
    albums = store.groups("albums", {"page_size": 50})
    assert artists["total"] == 3
    assert albums["total"] == 3
    assert all(item["track_count"] == 4 for item in artists["items"])
    assert all(item["track_count"] == 4 for item in albums["items"])
    assert all(item["cover_relative"] for item in albums["items"])
    assert store.letters("artists")
    assert store.letters("albums")
    first_letter = artists["items"][0]["name"][:1].upper()
    narrowed = store.groups("artists", {"page_size": 50, "initial": first_letter})
    assert narrowed["items"] and all(item["name"].upper().startswith(first_letter)
                                     for item in narrowed["items"])

    folders = store.folders({"root_id": root["id"]})
    assert folders["folders"]
    child_path = folders["folders"][0]["path"]
    child = store.folders({"folder": child_path})
    assert child["current"]["path"] == child_path
    assert child["folders"]
    album_path = child["folders"][0]["path"]
    album = store.folders({"folder": album_path})
    assert album["current"]["direct_tracks"] == 4


def test_library_filters_and_discover_sections(monkeypatch, tmp_path, library):
    store, _ = fresh(monkeypatch, tmp_path, library)
    store.scan()
    path = store.query({"page_size": 1})["items"][0]["path"]
    store.feedback(path, played=True, liked=True, skipped=True)
    assert store.query({"liked": True})["total"] == 1
    assert store.query({"liked": False})["total"] == 11
    store.feedback(path, clear_liked=True)
    assert store.query({"liked": True})["total"] == 0
    store.feedback(path, liked=True)
    assert store.query({"min_plays": 1})["total"] == 1
    assert store.query({"sort": "plays"})["items"][0]["play_count"] == 1
    assert store.query({"sort": "added"})["total"] == 12
    highlights = store.highlights()
    assert len(highlights["latest_albums"]) == 3
    assert len(highlights["most_played"]) == 1
    assert len(highlights["recently_played"]) == 1
