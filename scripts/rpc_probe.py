#!/usr/bin/env python3
"""Sequential JSON-lines client used by the local build probes.

The desktop app keeps one Python core process alive and sends requests one at a
time. These probes do the same, instead of calling library functions directly,
so a broken sidecar or protocol change is caught before a release is published.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CoreClient:
    """Drive one ``cadenza serve`` process and wait for each reply in order."""

    def __init__(self, command=None, env=None, cwd=None):
        command = command or [sys.executable, "-m", "cadenza", "serve"]
        environment = os.environ.copy()
        environment.setdefault("PYTHONUNBUFFERED", "1")
        environment.setdefault("PYTHONPATH", str(ROOT))
        environment.update(env or {})
        self.process = subprocess.Popen(
            command,
            cwd=cwd or ROOT,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self.messages = queue.Queue()
        self.recent = deque(maxlen=40)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self._next_id = 1
        ready = self._wait_for_message(30)
        if not isinstance(ready, dict) or ready.get("event") != "ready":
            raise RuntimeError(f"core did not send ready: {ready!r}")
        if ready.get("protocol") != 2:
            raise RuntimeError(f"unexpected core protocol: {ready.get('protocol')!r}")

    def _read(self):
        assert self.process.stdout is not None
        for line in self.process.stdout:
            text = line.rstrip("\r\n")
            self.recent.append(text)
            self.messages.put(text)
        self.messages.put(None)

    def _wait_for_message(self, timeout):
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("timed out waiting for the core")
            try:
                line = self.messages.get(timeout=remaining)
            except queue.Empty as error:
                raise TimeoutError("timed out waiting for the core") from error
            if line is None:
                raise RuntimeError(f"core exited unexpectedly: {list(self.recent)[-5:]}")
            try:
                return json.loads(line)
            except (TypeError, ValueError):
                # Tracebacks and stray prints go to stdout on a frozen sidecar; ignore them.
                continue

    def call(self, method, params=None, timeout=180):
        request_id = self._next_id
        self._next_id += 1
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({
            "id": request_id, "method": method, "params": params or {},
        }) + "\n")
        self.process.stdin.flush()
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"timed out waiting for {method}")
            message = self._wait_for_message(remaining)
            if not isinstance(message, dict) or "event" in message:
                continue
            if message.get("id") != request_id:
                continue
            if not message.get("ok"):
                error = message.get("error") or {}
                raise RuntimeError(f"{method}: {error.get('message', message)}")
            return message.get("result")

    def close(self):
        if self.process.stdin and not self.process.stdin.closed:
            try:
                self.process.stdin.close()
            except OSError:
                pass
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)
        self._reader.join(timeout=2)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
