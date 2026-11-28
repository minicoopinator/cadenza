import io
import json
import time

from mutagen.id3 import ID3, TPE2

from cadenza import catalog, metadata, rpc


def call(request, monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    return {reply.get("id"): reply for reply in
            (json.loads(line) for line in stdout.getvalue().splitlines())}


def prepare(monkeypatch, tmp_path, library):
    added = call({"id": 1, "method": "catalog_root_add",
                  "params": {"path": str(library), "kind": "music"}}, monkeypatch, tmp_path)
    assert added[1]["ok"]
    scanned = call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    assert scanned[2]["result"]["parsed"] == 12


def test_artist_profile_from_local_catalog(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    result = call({"id": 3, "method": "artist_profile",
                   "params": {"artist": "Alice Ash"}}, monkeypatch, tmp_path)[3]
    assert result["ok"]
    profile = result["result"]
    assert profile["kind"] == "artist"
    assert profile["canonical_name"] == "Alice Ash"
    assert len(profile["albums"]) == 1
    assert profile["albums"][0]["name"] == "Album 01"
    assert len(profile["top_tracks"]) == 4
    assert profile["cached"] is False
    assert profile["corrections"] == []
    assert profile["note"]["note"] == ""


def test_album_and_track_profiles(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    album = call({"id": 3, "method": "album_profile",
                  "params": {"artist": "Alice Ash", "album": "Album 01"}}, monkeypatch, tmp_path)[3]
    assert album["ok"]
    data = album["result"]
    assert data["kind"] == "album"
    assert len(data["tracks"]) == 4
    assert data["health"]["missing_genre"] == 0
    assert len(data["local_tracks"]) == 4

    path = data["tracks"][0]["path"]
    track = call({"id": 4, "method": "track_profile",
                  "params": {"path": path}}, monkeypatch, tmp_path)[4]
    assert track["ok"]
    assert track["result"]["kind"] == "track"
    assert len(track["result"]["copies"]) >= 1
    assert track["result"]["track"]["path"] == path

    missing = call({"id": 5, "method": "track_profile",
                    "params": {"path": "/not/in/catalog.mp3"}}, monkeypatch, tmp_path)[5]
    assert not missing["ok"] and missing["error"]["code"] == "catalog"


def test_compilation_profile_matches_album_artist_credit(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    store = catalog.Catalog()
    first = store.query({"page_size": 1})["items"][0]
    album_tracks = store.query({"album": first["album"], "page_size": 100})["items"]
    for item in album_tracks:
        tags = ID3(item["path"])
        tags.delall("TPE2")
        tags.add(TPE2(encoding=3, text=["Various Artists"]))
        tags.save()
    store.refresh_paths([item["path"] for item in album_tracks])

    result = call({"id": 3, "method": "album_profile",
                   "params": {"artist": "Various Artists", "album": first["album"]}},
                  monkeypatch, tmp_path)[3]["result"]
    assert result["compilation"] is True
    assert result["album_artist"] == "Various Artists"
    assert len(result["tracks"]) == 4
    assert len(result["local_tracks"]) == 4

    artist = call({"id": 4, "method": "artist_profile",
                   "params": {"artist": "Various Artists"}}, monkeypatch, tmp_path)[4]["result"]
    assert len(artist["albums"]) == 1
    assert len(artist["top_tracks"]) == 4


def test_cached_provenance_feeds_missing_releases_and_corrections(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    key = metadata._cache_key("Alice Ash", "")
    now = time.time_ns()
    with store.connection() as db:
        metadata._seed(db)
        source = metadata._source_id(db, "MusicBrainz")
        for fact, value in (
            ("name", "Alice Ash Official"),
            ("bio", "Cached biography"),
            ("discography", json.dumps([
                {"title": "Album 01", "year": "1990", "type": "Album", "mbid": "a"},
                {"title": "Missing Album", "year": "1993", "type": "Album", "mbid": "b"},
            ])),
        ):
            db.execute(
                "INSERT OR REPLACE INTO metadata_facts"
                "(entity_type, entity_key, source_id, fact, value, source_url, fetched_ns, license, attribution) "
                "VALUES('artist', ?, ?, ?, ?, 'https://musicbrainz.org/', ?, 'CC BY-SA', 'MusicBrainz')",
                (key, source, fact, value, now))
            db.commit()

    result = call({"id": 3, "method": "artist_profile",
                   "params": {"artist": "Alice Ash"}}, monkeypatch, tmp_path)[3]["result"]
    assert result["cached"] is True
    assert result["canonical_name"] == "Alice Ash Official"
    assert result["bio"] == "Cached biography"
    assert result["sources"][0]["source"] == "MusicBrainz"
    assert [item["title"] for item in result["missing_releases"]] == ["Missing Album"]
    assert result["discography"][0]["in_library"] is True
    assert result["discography"][0]["library_artist"] == "Alice Ash"
    assert result["discography"][1]["in_library"] is False
    assert result["corrections"], "canonical alias should produce preview-only suggestions"
    assert {item["field"] for item in result["corrections"]} == {"artist", "albumartist"}
    assert all(item["to"] == "Alice Ash Official" for item in result["corrections"])


def test_profile_notes_are_local_only(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    saved = call({"id": 3, "method": "profile_note_set",
                  "params": {"kind": "artist", "key": "Alice Ash",
                             "note": "Check 7-inch pressing"}}, monkeypatch, tmp_path)[3]
    assert saved["ok"] and saved["result"]["note"] == "Check 7-inch pressing"
    profile = call({"id": 4, "method": "artist_profile",
                    "params": {"artist": "Alice Ash"}}, monkeypatch, tmp_path)[4]["result"]
    assert profile["note"]["note"] == "Check 7-inch pressing"

    bad = call({"id": 5, "method": "profile_note_set",
                "params": {"kind": "tags", "key": "x", "note": "y"}}, monkeypatch, tmp_path)[5]
    assert not bad["ok"] and bad["error"]["code"] == "bad"
