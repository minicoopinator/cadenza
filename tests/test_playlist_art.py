import base64
import io
import json

import pytest

from neopod_companion import ai_art, core, playlist_art, rpc, vendor  # noqa: F401
import cover_export
from PIL import Image


@pytest.fixture
def art_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(home))
    return home


def png_bytes(color="red"):
    out = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(out, "PNG")
    return out.getvalue()


def test_playlist_key_has_its_own_namespace():
    key = playlist_art.playlist_key("Road Trip")
    assert key == playlist_art.playlist_key(" Road Trip ")
    assert key != cover_export.album_key("Road Trip", "Road Trip")
    assert key == cover_export.fnv1a(playlist_art.KEY_PREFIX + b"Road Trip")


def test_art_roundtrip_is_scoped_to_the_card(tmp_path, art_home):
    card = tmp_path / "card"
    other = tmp_path / "other"
    info = playlist_art.save(card, "Road Trip", png_bytes())
    assert info["key"] == f"{playlist_art.playlist_key('Road Trip'):08x}"
    assert playlist_art.load(card, "Road Trip")
    assert not playlist_art.load(other, "Road Trip")
    assert list(playlist_art.for_card(card)) == ["Road Trip"]
    assert playlist_art.clear(card, "Road Trip")
    assert playlist_art.load(card, "Road Trip") is None


def test_art_is_merged_into_covers_bin(tmp_path, art_home):
    card = tmp_path / "card"
    playlist_art.save(card, "Mix", png_bytes("blue"))
    found = cover_export.CoverSet()
    assert playlist_art.add_to_covers(card, found) == 1
    key = playlist_art.playlist_key("Mix")
    assert key in found.records
    capacity = cover_export.stamped_size(len(found.records)) + 4096
    data = cover_export.encode_stamped(found.records, found.stamps, capacity)
    count = cover_export.HEADER.unpack_from(data)[2]
    keys = [cover_export.ENTRY.unpack_from(data, cover_export.HEADER.size + i * 8)[0]
            for i in range(count)]
    assert key in keys


def test_rpc_rejects_non_image_art_and_roundtrips_png(tmp_path, art_home):
    sent = []
    bad = json.dumps({"id": 1, "method": "playlist_art_set",
                      "params": {"path": str(tmp_path), "name": "Mix",
                                 "image_b64": "data:text/plain;base64,aGk="}})
    rpc.handle(bad, sent.append)
    assert sent[-1]["error"]["code"] == "image"

    url = "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
    rpc.handle(json.dumps({"id": 2, "method": "playlist_art_set",
                           "params": {"path": str(tmp_path), "name": "Mix", "image_b64": url}}),
               sent.append)
    assert sent[-1]["ok"]
    sent.clear()
    rpc.handle(json.dumps({"id": 3, "method": "playlist_art_get",
                           "params": {"path": str(tmp_path), "name": "Mix"}}), sent.append)
    assert sent[-1]["result"]["image"].startswith("data:image/png;base64,")


def test_local_image_server_models_and_generation(monkeypatch):
    assert ai_art.normalise_base("http://127.0.0.1:1234") == "http://127.0.0.1:1234/v1"
    assert ai_art.normalise_base("http://127.0.0.1:1234/v1/") == "http://127.0.0.1:1234/v1"
    with pytest.raises(core.CompanionError):
        ai_art.normalise_base("file:///etc/passwd")

    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _size=None):
            return self.body

    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(request.full_url)
        if request.full_url.endswith("/models"):
            return Response(json.dumps({"data": [{"id": "z-image"}, {"id": "a-image"}]}).encode())
        return Response(json.dumps({"data": [{"b64_json":
            base64.b64encode(png_bytes()).decode()}]}).encode())

    monkeypatch.setattr(ai_art, "urlopen", fake_urlopen)
    assert ai_art.fetch_models("http://127.0.0.1:1234/v1") == ["a-image", "z-image"]
    image = ai_art.generate("http://127.0.0.1:1234/v1", "a-image", "a blue fox")
    assert image[:3] == b"\xff\xd8\xff"
    assert len(image) < ai_art.MAX_PREVIEW_BYTES
    assert calls[-1].endswith("/images/generations")
    with pytest.raises(core.CompanionError, match="unsafe URL"):
        ai_art._fetch("file:///etc/passwd")

    sent = []
    rpc.handle(json.dumps({"id": 4, "method": "image_models",
                           "params": {"base_url": "http://127.0.0.1:1234/v1"}}), sent.append)
    assert sent[-1]["result"]["models"] == ["a-image", "z-image"]
    sent.clear()
    rpc.handle(json.dumps({"id": 5, "method": "image_generate",
                           "params": {"base_url": "http://127.0.0.1:1234/v1",
                                      "model": "a-image", "prompt": "a blue fox"}}), sent.append)
    assert sent[-1]["ok"]
    assert sent[-1]["result"]["image"].startswith("data:image/jpeg;base64,")
