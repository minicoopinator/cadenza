import io
import json
import os
import shutil

import pytest

from cadenza import playerctl, rpc


def test_unavailable_provider_is_reported_not_thrown():
    controller = playerctl.MpvController(binary="/no/such/mpv", socket_path="/tmp/no-such-cadenza.sock")
    assert controller.available is False
    state = controller.status()
    assert state["backend"] == "mpv"
    assert state["available"] is False
    assert state["running"] is False
    with pytest.raises(playerctl.PlayerError, match="not installed"):
        controller.play("/etc/passwd")


def test_play_waits_for_decoder_then_seeks(tmp_path):
    track = tmp_path / "song.mp3"
    track.write_bytes(b"not really audio")
    controller = playerctl.MpvController(binary="mpv", socket_path=str(tmp_path / "ipc.sock"))

    class FakeProcess:
        def poll(self):
            return None

    controller._process = FakeProcess()
    calls = []
    duration_calls = 0

    def fake_command(*arguments, timeout=3):
        nonlocal duration_calls
        calls.append(arguments)
        if arguments[0] == "get_property":
            if arguments[1] == "duration":
                duration_calls += 1
                return 120 if duration_calls > 1 else 0
            if arguments[1] == "time-pos":
                return 5
        return 0

    controller._command = fake_command
    state = controller.play(track, start=5)
    assert calls[0][0] == "loadfile"
    assert ("seek", 5.0, "absolute") in calls
    assert ("set_property", "pause", False) in calls
    assert state["duration"] == 120


def call(request, monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdout = io.StringIO()
    rpc.serve(io.StringIO(json.dumps(request) + "\n"), stdout)
    return {reply.get("id"): reply for reply in
            (json.loads(line) for line in stdout.getvalue().splitlines())}


def test_player_rpc_rejects_files_outside_the_library(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    outside = tmp_path / "secret.mp3"
    outside.write_bytes(b"x")
    reply = call({"id": 2, "method": "player_play", "params": {"path": str(outside)}},
                 monkeypatch, tmp_path)[2]
    assert reply["ok"] is False
    assert reply["error"]["code"] == "path"


def test_player_status_over_rpc(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_MPV", "/no/such/mpv")
    monkeypatch.setattr(playerctl, "_controller", None)
    reply = call({"id": 1, "method": "player_status"}, monkeypatch, tmp_path)[1]
    assert reply["ok"]
    assert reply["result"]["available"] is False
    assert reply["result"]["playing"] is False


def test_open_external_requires_a_library_root(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"x")
    reply = call({"id": 2, "method": "player_open_external",
                  "params": {"path": str(outside)}}, monkeypatch, tmp_path)[2]
    assert reply["ok"] is False
    assert reply["error"]["code"] == "path"


def test_open_external_delegates_to_the_system_player(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    track = next(library.rglob("*.mp3"))
    opened = []
    monkeypatch.setattr(playerctl, "open_external", lambda path: opened.append(path))
    reply = call({"id": 2, "method": "player_open_external",
                  "params": {"path": str(track)}}, monkeypatch, tmp_path)[2]
    assert reply["ok"]
    assert opened == [track.resolve()]


@pytest.mark.skipif(not os.environ.get("CADENZA_MPV") and not shutil.which("mpv"),
                    reason="set CADENZA_MPV to an mpv binary for the live provider test")
def test_live_mpv_provider(tmp_path, library):
    """Optional real-driver smoke: set CADENZA_MPV to the conda/system mpv binary."""
    track = next(library.rglob("*.mp3"))
    controller = playerctl.MpvController(
        binary=os.environ.get("CADENZA_MPV") or "mpv",
        socket_path=str(tmp_path / "live.sock"))
    try:
        state = controller.play(track)
        assert state["running"] and state["playing"]
        assert state["duration"] > 0
        target = min(0.3, state["duration"] / 2)
        assert controller.seek(target)["position"] >= target * 0.5
        assert controller.set_volume(0.35)["volume"] == pytest.approx(0.35, abs=0.02)
        assert controller.pause(True)["playing"] is False
    finally:
        controller.stop()
