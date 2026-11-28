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
