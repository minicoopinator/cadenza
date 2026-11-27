import base64
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

from neopod_companion import rpc

MAKER = Path(__file__).with_name("make_test_library.py")
ROOT = Path(__file__).resolve().parents[1]


class Client:
    def __init__(self, home):
        env = dict(os.environ, NEOPOD_COMPANION_HOME=str(home), PYTHONPATH=str(ROOT))
        self.proc = subprocess.Popen([sys.executable, "-m", "neopod_companion", "serve"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, env=env, bufsize=1)
        self.next_id = 0
        self.ready = json.loads(self.proc.stdout.readline())

    def call(self, method, **params):
        self.next_id += 1
        self.proc.stdin.write(json.dumps({"id": self.next_id, "method": method,
                                          "params": params}) + "\n")
        self.proc.stdin.flush()
        events = []
        while True:
            message = json.loads(self.proc.stdout.readline())
            if message.get("event"):
                events.append(message)
                continue
            assert message["id"] == self.next_id
            return message, events

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


@pytest.fixture(scope="module")
def card(tmp_path_factory):
    root = tmp_path_factory.mktemp("rpccard")
    subprocess.run([sys.executable, str(MAKER), "--output", str(root), "--tracks", "30",
                    "--covers", "--tracks-per-album", "10"], check=True, capture_output=True)
    return str(root)


@pytest.fixture
def client(tmp_path):
    c = Client(tmp_path / "home")
    yield c
    c.close()


def test_handshake_and_ping(client):
    assert client.ready["event"] == "ready"
    reply, _ = client.call("ping")
    assert reply["ok"] and reply["result"]["protocol"] == 1


def test_unknown_method_and_garbage_do_not_kill_server(client):
    client.proc.stdin.write("this is not json\n")
    client.proc.stdin.flush()
    bad = json.loads(client.proc.stdout.readline())
    assert not bad["ok"] and bad["error"]["code"] == "bad"
    reply, _ = client.call("nope")
    assert not reply["ok"]
    assert client.call("ping")[0]["ok"]


def test_build_streams_progress_and_reports(client, card):
    reply, events = client.call("build", path=card, allow_folder=True)
    assert reply["ok"], reply
    result = reply["result"]
    assert result["tracks"] == 30 and result["covers"] == 3 and result["fingerprint_recorded"]
    assert any(e["event"] == "progress" for e in events)
    again, _ = client.call("build", path=card, allow_folder=True)
    assert again["result"]["cache"]["tracks_reused"] in (0, 30)  # racy window on fresh files
    check, _ = client.call("check_fingerprint", path=card)
    assert check["result"]["matches"]


def test_errors_are_structured(client, tmp_path):
    reply, _ = client.call("inspect_card", path=str(tmp_path / "missing"))
    assert not reply["ok"] and "not a folder" in reply["error"]["message"]


def test_album_import_rejects_empty_track_list(client, card):
    reply, _ = client.call("lyrics_import_album", path=card, tracks=[])
    assert not reply["ok"] and reply["error"]["code"] == "edit"


def test_covers_grid_returns_one_entry_per_requested_track(client, card):
    rows, _ = client.call("tags", path=card)
    picks = [row["path"] for row in rows["result"][:3]]
    reply, _ = client.call("covers_grid", path=card, tracks=picks)
    assert reply["ok"] and set(reply["result"]) == set(picks)
    assert any(value and value.startswith("data:image/") for value in reply["result"].values())


def test_library_and_playlist_roundtrip(client, card):
    lib, _ = client.call("library", path=card)
    tracks = lib["result"]["tracks"]
    assert len(tracks) == 30 and {"title", "artist", "album", "path"} <= tracks[0].keys()
    picks = [tracks[20]["path"], tracks[2]["path"]]
    saved, _ = client.call("save_playlist", path=card, name="RPC mix", tracks=picks)
    assert saved["ok"] and saved["result"]["count"] == 2
    again, _ = client.call("save_playlist", path=card, name="RPC mix", tracks=picks)
    assert not again["ok"] and again["error"]["code"] == "exists"
    over, _ = client.call("save_playlist", path=card, name="RPC mix", tracks=picks[::-1],
                          overwrite=True)
    assert over["ok"]
    lib2, _ = client.call("library", path=card)
    mix = [p for p in lib2["result"]["playlists"] if p["name"] == "RPC mix"][0]
    assert mix["tracks"] == picks[::-1]


def test_voice_fields_roundtrip_over_rpc(client, card):
    rows, _ = client.call("tags", path=card)
    path = rows["result"][0]["path"]
    edit, _ = client.call("apply_edits", path=card, changes={path: {
        "narrator": " RPC Narrator ", "series": "RPC Series", "series_part": "4", "volume": "9"}})
    assert edit["ok"] and edit["result"]["changed"] == [path]
    after, _ = client.call("tags", path=card)
    tags = [r for r in after["result"] if r["path"] == path][0]["tags"]
    assert (tags["narrator"], tags["series"], tags["series_part"], tags["volume"]) == (
        "RPC Narrator", "RPC Series", "4", "9")
    library, _ = client.call("library", path=card)
    track = [t for t in library["result"]["tracks"] if t["path"] == path][0]
    assert (track["narrator"], track["series"], track["series_part"], track["volume"]) == (
        "RPC Narrator", "RPC Series", 4, 9)


def test_tags_edit_cover_and_undo(client, card, tmp_path):
    rows, _ = client.call("tags", path=card)
    first = rows["result"][0]
    path = first["path"]
    edit, _ = client.call("apply_edits", path=card, changes={path: {"genre": "RPC Genre"}})
    assert edit["ok"] and edit["result"]["changed"] == [path]
    after, _ = client.call("tags", path=card)
    assert [r for r in after["result"] if r["path"] == path][0]["tags"]["genre"] == "RPC Genre"
    img = tmp_path / "art.png"
    Image.new("RGB", (400, 300), (10, 20, 200)).save(img)
    preview, _ = client.call("cover_preview", image_path=str(img))
    assert preview["ok"] and preview["result"]["device"].startswith("data:image/png;base64,")
    device = Image.open(io.BytesIO(base64.b64decode(preview["result"]["device"].split(",")[1])))
    assert device.size == (128, 128)
    cov, _ = client.call("apply_edits", path=card, changes={path: {}}, image_path=str(img))
    assert cov["ok"]
    cur, _ = client.call("cover_current", path=card, track=path)
    assert cur["result"]["image"].startswith("data:image/")
    assert client.call("undo")[0]["result"]["restored"] == 1
    assert client.call("undo")[0]["result"]["restored"] == 1
    final, _ = client.call("tags", path=card)
    assert [r for r in final["result"] if r["path"] == path][0]["tags"]["genre"] != "RPC Genre"


def test_stray_prints_do_not_corrupt_protocol(client, card):
    # build() redirects stdout internally; every line we read must still be valid JSON
    reply, events = client.call("build", path=card, allow_folder=True, use_cache=False)
    assert reply["ok"]


def test_cancel_stops_a_running_request():
    gate = threading.Event()
    started = threading.Event()
    sent = []
    previous = rpc.METHODS.get("test_slow")

    @rpc.method("test_slow")
    def slow(params, emit):
        started.set()
        emit("first")
        assert gate.wait(10)
        emit("second")  # raises once cancel() has marked this request
        return {"done": True}

    def send(message):
        sent.append(message)
        if message.get("event") == "progress" and message.get("line") == "first":
            rpc.handle(json.dumps({"id": 99, "method": "cancel", "params": {"id": 41}}),
                       lambda _: None)
            gate.set()

    try:
        worker = threading.Thread(target=rpc.handle, args=(
            json.dumps({"id": 41, "method": "test_slow", "params": {}}), send))
        worker.start()
        assert started.wait(10)
        worker.join(10)
        assert not worker.is_alive(), "cancelled request is still running"
        replies = [m for m in sent if "event" not in m and m.get("id") == 41]
        assert replies[-1]["error"]["code"] == "cancelled"
    finally:
        if previous is None:
            rpc.METHODS.pop("test_slow", None)
        else:
            rpc.METHODS["test_slow"] = previous
        gate.set()
