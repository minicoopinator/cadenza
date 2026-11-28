import io
import json

from PIL import Image

from cadenza import catalog, metadata


def _jpeg():
    output = io.BytesIO()
    Image.new("RGB", (120, 90), (40, 80, 120)).save(output, "JPEG")
    return output.getvalue()


def test_album_lookup_is_cached_and_attributed(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    catalog.Catalog()
    thumb = "https://coverartarchive.org/front-500.jpg"
    mb = json.dumps({"releases": [{
        "id": "release-1", "title": "Album One", "date": "2020-04-01",
        "country": "GB", "status": "Official", "barcode": "123",
        "artist-credit": [{"name": "Artist One"}],
        "label-info": [{"label": {"name": "Label One"}}],
        "media": [{"format": "Digital Media", "track-count": 4}],
    }]}).encode()
    caa = json.dumps({"images": [{"front": True, "image": "https://coverartarchive.org/front.jpg",
                                  "thumbnails": {"small": thumb}, "license": "CC BY-SA"}]}).encode()
    calls = []

    def fake_fetch(url, accept="application/json", limit=metadata.MAX_JSON_BYTES, timeout=15):
        calls.append(url)
        if "musicbrainz.org/ws/2/release" in url:
            return mb
        if url == "https://coverartarchive.org/release/release-1":
            return caa
        if url == thumb:
            return _jpeg()
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(metadata, "_fetch", fake_fetch)
    monkeypatch.setattr(metadata.time, "sleep", lambda _: None)
    first = metadata.lookup_album("Artist One", "Album One", progress=lambda line: None)
    assert first["cached"] is False
    assert first["facts"]["label"] == "Label One"
    assert first["facts"]["mbid"] == "release-1"
    assert first["sources"][0]["source"] == "MusicBrainz"
    assert first["sources"][0]["fetched_ns"] > 0
    assert first["images"][0]["data_url"].startswith("data:image/jpeg;base64,")
    assert len(calls) == 3

    second = metadata.lookup_album("Artist One", "Album One")
    assert second["cached"] is True
    assert second["facts"]["title"] == "Album One"
    assert second["images"][0]["data_url"].startswith("data:image/jpeg;base64,")
    assert len(calls) == 3
    assert any(source["name"] == "Cover Art Archive" for source in metadata.sources())


def test_artist_lookup_is_cached_with_discography_and_sources(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    catalog.Catalog()
    mb_artist = json.dumps({"artists": [{
        "id": "artist-1", "name": "Artist One", "sort-name": "One, Artist",
        "type": "Group", "country": "GB", "area": {"name": "United Kingdom"},
        "life-span": {"begin": "1998", "end": None},
    }]}).encode()
    mb_groups = json.dumps({"release-groups": [
        {"id": "group-1", "title": "First Album", "first-release-date": "2001-03-01",
         "primary-type": "Album"},
        {"id": "group-2", "title": "Second Album", "first-release-date": "2004",
         "primary-type": "Album"},
    ]}).encode()
    wikipedia = json.dumps({"query": {"pages": {"17": {
        "title": "Artist One", "extract": "A short biography.",
    }}}}).encode()
    wikidata = json.dumps({"search": [{"id": "Q42"}]}).encode()

    def fake_fetch(url, accept="application/json", limit=metadata.MAX_JSON_BYTES, timeout=15):
        if "musicbrainz.org/ws/2/artist" in url:
            return mb_artist
        if "musicbrainz.org/ws/2/release-group" in url:
            return mb_groups
        if "en.wikipedia.org/w/api.php" in url:
            return wikipedia
        if "wikidata.org/w/api.php" in url:
            return wikidata
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(metadata, "_fetch", fake_fetch)
    monkeypatch.setattr(metadata.time, "sleep", lambda _: None)
    first = metadata.lookup_artist("Artist One")
    assert first["cached"] is False
    assert first["facts"]["name"] == "Artist One"
    assert first["facts"]["bio"] == "A short biography."
    assert first["facts"]["wikidata_id"] == "Q42"
    assert [item["title"] for item in first["discography"]] == ["First Album", "Second Album"]
    assert first["discography"][0]["source_url"] == "https://musicbrainz.org/release-group/group-1"
    assert {source["source"] for source in first["sources"]} >= {
        "MusicBrainz", "Wikipedia", "Wikidata"}

    second = metadata.lookup_artist("Artist One")
    assert second["cached"] is True
    assert second["discography"][0]["title"] == "First Album"
