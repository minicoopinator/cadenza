import io
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest

from cadenza import playerctl, replaygain, rpc


def test_unavailable_provider_is_reported_not_thrown():
    controller = playerctl.MpvController(binary="/no/such/mpv", socket_path="/tmp/no-such-cadenza.sock")
    assert controller.available is False
    state = controller.status()
    assert state["backend"] == "mpv"
    assert state["available"] is False
    assert state["running"] is False
    with pytest.raises(playerctl.PlayerError, match="not installed"):
        controller.play("/etc/passwd")


def test_concurrent_status_calls_start_only_one_process(monkeypatch, tmp_path):
    """Parallel RPCs must not fork a second mpv onto the same IPC socket."""
    socket_path = tmp_path / "ipc.sock"
    started = []

    class FakeProcess:
        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    class FakeSocket:
        def connect(self, path):
            pass

        def settimeout(self, value):
            pass

        def recv(self, size):
            raise OSError("reader closed")

        def sendall(self, data):
            raise OSError("socket closed")

        def close(self):
            pass

    def fake_popen(arguments, **kwargs):
        socket_path.touch()
        started.append(arguments)
        return FakeProcess()

    monkeypatch.setattr(playerctl.MpvController, "available", property(lambda self: True))
    monkeypatch.setattr(playerctl.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(playerctl.socket, "socket", lambda *args, **kwargs: FakeSocket())
    controller = playerctl.MpvController(binary="mpv", socket_path=str(socket_path))
    def attempt(_):
        try:
            controller._command("get_property", "pause")
        except playerctl.PlayerError:
            pass

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(attempt, range(8)))
    assert len(started) == 1
    controller._stop(quiet=True)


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


def test_settings_are_normalised_for_the_provider():
    settings = playerctl.normalise_settings({
        "replay_gain": "track", "replay_gain_preamp": 99,
        "replay_gain_fallback": -99, "gapless": "yes", "output_device": "pulse/foo",
    })
    assert settings["replay_gain"] == "track"
    assert settings["replay_gain_preamp"] == 12.0
    assert settings["replay_gain_fallback"] == -12.0
    assert settings["gapless"] is True
    assert settings["output_device"] == "pulse/foo"


def test_two_decks_are_independent(monkeypatch):
    monkeypatch.setattr(playerctl, "_controllers", {})
    monkeypatch.setattr(playerctl, "_controller", None)
    monkeypatch.setenv("CADENZA_MPV", "/no/such/mpv")
    main, next_deck = playerctl.controller("main"), playerctl.controller("next")
    assert main is not next_deck
    assert main.slot == "main" and next_deck.slot == "next"
    with pytest.raises(playerctl.PlayerError, match="unknown playback deck"):
        playerctl.controller("side")


def test_configure_applies_to_every_deck(monkeypatch):
    monkeypatch.setattr(playerctl, "_controllers", {})
    monkeypatch.setattr(playerctl, "_controller", None)
    monkeypatch.setattr(playerctl, "_SETTINGS", dict(playerctl.DEFAULT_SETTINGS))
    main, next_deck = playerctl.controller("main"), playerctl.controller("next")
    applied = []
    monkeypatch.setattr(main, "configure", lambda patch: applied.append(("main", patch)))
    monkeypatch.setattr(next_deck, "configure", lambda patch: applied.append(("next", patch)))
    playerctl.configure({"replay_gain": "album", "gapless": False})
    assert applied == [("main", playerctl._SETTINGS), ("next", playerctl._SETTINGS)]
    assert playerctl._SETTINGS["replay_gain"] == "album"
    assert playerctl._SETTINGS["gapless"] is False


def test_player_rpc_configuration_and_deck_selection(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    monkeypatch.setattr(playerctl, "_controllers", {})
    monkeypatch.setattr(playerctl, "_controller", None)
    monkeypatch.setattr(playerctl, "_SETTINGS", dict(playerctl.DEFAULT_SETTINGS))
    monkeypatch.setenv("CADENZA_MPV", "/no/such/mpv")
    reply = call({"id": 2, "method": "player_configure", "params": {
        "replay_gain": "album", "replay_gain_preamp": 2,
        "gapless": False, "output_device": "auto"}}, monkeypatch, tmp_path)[2]
    assert reply["ok"]
    assert playerctl._SETTINGS["replay_gain"] == "album"
    assert playerctl._SETTINGS["replay_gain_preamp"] == 2
    bad = call({"id": 3, "method": "player_play", "params": {
        "path": str(next(library.rglob("*.mp3"))), "slot": "side"}},
        monkeypatch, tmp_path)[3]
    assert bad["ok"] is False
    assert bad["error"]["code"] == "player"


def test_player_devices_over_rpc(monkeypatch, tmp_path):
    monkeypatch.setattr(playerctl, "_controllers", {})
    monkeypatch.setattr(playerctl, "_controller", None)
    monkeypatch.setattr(playerctl.MpvController, "devices", lambda self: {
        "current": "auto", "devices": [{"id": "auto", "label": "Autoselect"}]})
    reply = call({"id": 1, "method": "player_devices"}, monkeypatch, tmp_path)[1]
    assert reply["ok"]
    assert reply["result"]["devices"][0]["id"] == "auto"


def test_player_replaygain_reads_only_inside_the_library(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"x")
    denied = call({"id": 2, "method": "player_replaygain",
                   "params": {"path": str(outside)}}, monkeypatch, tmp_path)[2]
    assert denied["ok"] is False
    assert denied["error"]["code"] == "path"
    monkeypatch.setattr(replaygain, "gain_db", lambda *args, **kwargs: 3.5)
    track = next(library.rglob("*.mp3"))
    reply = call({"id": 3, "method": "player_replaygain", "params": {
        "path": str(track), "mode": "track", "preamp": 1}}, monkeypatch, tmp_path)[3]
    assert reply["ok"]
    assert reply["result"]["gain_db"] == 3.5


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
        controller.configure({"replay_gain": "track", "gapless": True, "replay_gain_preamp": 1})
        assert controller.settings["replay_gain"] == "track"
        assert controller.status()["replay_gain"] == "track"
        assert any(item["id"] == "auto" for item in controller.devices()["devices"])
        preloaded = playerctl.MpvController(
            binary=os.environ.get("CADENZA_MPV") or "mpv",
            socket_path=str(tmp_path / "next-live.sock"), slot="next")
        try:
            state = preloaded.preload(track)
            assert state["running"] and state["playing"] is False
        finally:
            preloaded.stop()
    finally:
        controller.stop()
