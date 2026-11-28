"""Optional native playback satellite: mpv processes controlled over JSON IPC.

mpv is a *playback* provider only. Metadata, listening history and taste signals
stay in the SQLite catalog; this module never writes tags or touches the library
files. Two independent decks (``main`` and ``next``) let the UI prepare the
next track for gapless handoff or an overlapping crossfade. If mpv is missing
the controller reports itself unavailable so the UI can keep using HTML audio.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


class PlayerError(Exception):
    """The native provider cannot serve the requested operation."""


DEFAULT_SETTINGS = {
    "replay_gain": "off",       # off | track | album
    "replay_gain_preamp": 0.0,  # dB
    "replay_gain_fallback": 0.0,
    "replay_gain_clip": False,
    "gapless": True,
    "output_device": "",        # mpv audio-device name; empty means auto
}

_SETTINGS = dict(DEFAULT_SETTINGS)
_controllers = {}
_controller = None


def normalise_settings(patch=None):
    """Keep provider settings bounded and serialisable."""
    settings = dict(DEFAULT_SETTINGS)
    settings.update(_SETTINGS)
    for key, value in (patch or {}).items():
        if key not in settings or value is None:
            continue
        if key == "replay_gain":
            settings[key] = value if value in ("off", "track", "album") else "off"
        elif key in ("replay_gain_preamp", "replay_gain_fallback"):
            settings[key] = max(-12.0, min(12.0, float(value)))
        elif key in ("replay_gain_clip", "gapless"):
            settings[key] = bool(value)
        elif key == "output_device":
            settings[key] = str(value)
    return settings


def _replaygain_value(settings):
    return {"off": "no", "track": "track", "album": "album"}.get(
        settings.get("replay_gain", "off"), "no")


class MpvController:
    def __init__(self, binary=None, socket_path=None, slot="main", settings=None):
        self.binary = binary or os.environ.get("CADENZA_MPV") or "mpv"
        self.slot = slot
        self.settings = dict(settings or DEFAULT_SETTINGS)
        self.socket_path = Path(socket_path or
                                Path(tempfile.gettempdir()) /
                                f"cadenza-mpv-{os.getpid()}-{slot}.sock")
        self._process = None
        self._socket = None
        self._lock = threading.RLock()
        # RPC calls run on a thread pool. Starting two mpv processes against the
        # same IPC socket would leave an orphan and confuse status polling.
        self._start_lock = threading.RLock()
        self._next_id = 0
        self._pending = {}
        self._events = []
        self._reader = None

    @property
    def running(self):
        return self._process is not None and self._process.poll() is None

    @property
    def available(self):
        return shutil.which(self.binary) is not None

    def _start(self):
        with self._start_lock:
            if self.running and self._socket is not None:
                return
            if not self.available:
                raise PlayerError("mpv is not installed; set CADENZA_MPV to its path")
            self._stop(quiet=True)
            self.socket_path.unlink(missing_ok=True)
            settings = self.settings
            arguments = [
                self.binary, "--no-config", "--idle=yes", "--vo=null",
                f"--gapless-audio={'yes' if settings['gapless'] else 'no'}",
                f"--replaygain={_replaygain_value(settings)}",
                f"--replaygain-preamp={settings['replay_gain_preamp']}",
                f"--replaygain-fallback={settings['replay_gain_fallback']}",
                f"--replaygain-clip={'yes' if settings['replay_gain_clip'] else 'no'}",
                f"--audio-device={settings['output_device'] or 'auto'}",
                f"--input-ipc-server={self.socket_path}", "--no-terminal",
            ]
            try:
                self._process = subprocess.Popen(
                    arguments, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as error:
                raise PlayerError(f"could not start mpv: {error}") from error
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if self.socket_path.exists() and self._process.poll() is None:
                    break
                time.sleep(0.05)
            else:
                self._stop(quiet=True)
                raise PlayerError("mpv did not open its control socket")
            connection = socket.socket(socket.AF_UNIX)
            connection.connect(str(self.socket_path))
            connection.settimeout(10)
            self._socket = connection
            self._reader = threading.Thread(target=self._read_loop, daemon=True)
            self._reader.start()

    def _read_loop(self):
        buffer = b""
        try:
            while self._socket is not None:
                chunk = self._socket.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if "request_id" in message:
                        with self._lock:
                            waiting = self._pending.pop(message["request_id"], None)
                        if waiting:
                            waiting.put(message)
                    elif "event" in message:
                        with self._lock:
                            self._events.append(message)
                            del self._events[:-64]
        except (OSError, ValueError):
            pass

    def _command(self, *arguments, timeout=3):
        self._start()
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            waiting = queue.Queue(maxsize=1)
            self._pending[request_id] = waiting
            connection = self._socket
        try:
            line = json.dumps({"command": list(arguments), "request_id": request_id}) + "\n"
            try:
                connection.sendall(line.encode("utf-8"))
            except OSError as error:
                raise PlayerError(f"mpv control socket closed: {error}") from error
            try:
                reply = waiting.get(timeout=timeout)
            except queue.Empty as error:
                raise PlayerError("mpv did not answer in time") from error
            if reply.get("error") != "success":
                raise PlayerError(str(reply.get("error", "mpv command failed")))
            return reply.get("data")
        finally:
            with self._lock:
                self._pending.pop(request_id, None)

    def _stop(self, quiet=False):
        with self._start_lock:
            connection, self._socket = self._socket, None
            if connection:
                try:
                    connection.close()
                except OSError:
                    pass
            process, self._process = self._process, None
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
            self.socket_path.unlink(missing_ok=True)
            if not quiet:
                with self._lock:
                    self._events.clear()

    # ---- provider operations ---------------------------------------------------------------

    def configure(self, patch=None, start=False):
        """Apply playback-affecting settings to this deck."""
        self.settings = normalise_settings({**self.settings, **(patch or {})})
        if start:
            self._start()
        if not self.running:
            return
        pairs = (
            ("gapless-audio", "yes" if self.settings["gapless"] else "no"),
            ("replaygain", _replaygain_value(self.settings)),
            ("replaygain-preamp", self.settings["replay_gain_preamp"]),
            ("replaygain-fallback", self.settings["replay_gain_fallback"]),
            ("replaygain-clip", "yes" if self.settings["replay_gain_clip"] else "no"),
            ("audio-device", self.settings["output_device"] or "auto"),
        )
        # A property a given mpv build does not know must not lose the others.
        for name, value in pairs:
            try:
                self._command("set_property", name, value)
            except PlayerError:
                pass

    def status(self):
        with self._lock:
            events = list(self._events)
            self._events.clear()
        state = {"backend": "mpv", "slot": self.slot, "available": self.available,
                 "running": self.running}
        if not self.running:
            return {**state, "playing": False, "path": "", "position": 0, "duration": 0,
                    "volume": 0, "events": events}
        def get(name, default=None):
            try:
                value = self._command("get_property", name)
                return default if value is None else value
            except PlayerError:
                return default
        replay_gain = get("replaygain", "no")
        if replay_gain in (False, None, "no"):
            replay_gain = "off"
        return {**state,
                "playing": not bool(get("pause", True)),
                "path": str(get("path", "") or ""),
                "position": float(get("time-pos", 0) or 0),
                "duration": float(get("duration", 0) or 0),
                "volume": float(get("volume", 0) or 0) / 100,
                "replay_gain": str(replay_gain),
                "audio_device": str(get("audio-device", "") or ""),
                "events": events}

    def play(self, path, start=0, paused=False):
        target = Path(path)
        if not target.is_file():
            raise PlayerError("track is not a local file")
        self._command("loadfile", str(target.resolve()), "replace")
        # mpv answers loadfile before it has opened the decoder. Wait briefly so
        # callers get a real duration and seek works immediately afterwards.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                if float(self._command("get_property", "duration") or 0) > 0:
                    break
            except PlayerError:
                pass
            time.sleep(0.05)
        if start > 0:
            self._command("seek", float(start), "absolute")
        self._command("set_property", "pause", bool(paused))
        return self.status()

    def preload(self, path, start=0):
        """Load the next track into this deck, ready but silent."""
        return self.play(path, start=start, paused=True)

    def pause(self, paused=True):
        self._command("set_property", "pause", bool(paused))
        return self.status()

    def seek(self, seconds, absolute=True):
        target = float(seconds)
        self._command("seek", target, "absolute" if absolute else "relative")
        # mpv applies seeks asynchronously; give the property time to settle so
        # callers can show the new position on the very next status request.
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                current = float(self._command("get_property", "time-pos") or 0)
            except PlayerError:
                break
            if (absolute and current >= target - 0.5) or (not absolute and current > 0.5):
                break
            time.sleep(0.05)
        return self.status()

    def set_volume(self, value):
        level = max(0.0, min(1.0, float(value))) * 100
        self._command("set_property", "volume", level)
        return self.status()

    def devices(self):
        """List mpv audio outputs without exposing any host filesystem paths."""
        self._start()
        current = str(self._command("get_property", "audio-device") or "auto")
        raw = self._command("get_property", "audio-device-list") or []
        items = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", ""))
            if not name:
                continue
            items.append({"id": name, "label": str(entry.get("description", name) or name)})
        return {"current": current, "devices": items}

    def stop(self):
        self._stop()
        return self.status()


def controller(slot="main"):
    """Return the persistent mpv controller for one deck."""
    global _controller
    if slot not in ("main", "next"):
        raise PlayerError(f"unknown playback deck: {slot}")
    if slot == "main":
        if _controller is not None:
            return _controller
        _controllers.pop("main", None)
    existing = _controllers.get(slot)
    if existing is None:
        existing = MpvController(slot=slot, settings=dict(_SETTINGS))
        _controllers[slot] = existing
        if slot == "main":
            _controller = existing
    return existing


def configure(settings=None):
    """Update every deck; settings are also used by decks started later."""
    global _SETTINGS
    _SETTINGS = normalise_settings(settings)
    seen = set()
    for item in list(_controllers.values()) + ([_controller] if _controller else []):
        if id(item) in seen:
            continue
        seen.add(id(item))
        item.configure(_SETTINGS)


def stop_all():
    seen = set()
    for item in list(_controllers.values()) + ([_controller] if _controller else []):
        if id(item) in seen:
            continue
        seen.add(id(item))
        item.stop()


atexit.register(stop_all)


def open_external(path):
    """Hand a library file to the operating system's default audio player."""
    target = Path(path)
    if not target.is_file():
        raise PlayerError("track is not a local file")
    try:
        if sys.platform == "win32":
            os.startfile(target)  # noqa: S606 - deliberate OS association
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target.resolve())])
        else:
            subprocess.Popen(["xdg-open", str(target.resolve())],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as error:
        raise PlayerError(f"could not open the system player: {error}") from error
