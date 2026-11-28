"""JSON-lines RPC over stdio, so a GUI (the Tauri app) can drive the core.

One JSON object per line on stdin:   {"id": 1, "method": "inspect_card", "params": {...}}
Replies on stdout:                   {"id": 1, "ok": true, "result": ...}
                                     {"id": 1, "ok": false, "error": {"message": ..., "code": ...}}
Progress events (long calls):        {"event": "progress", "id": 1, "line": "..."}
Anything else printed by the core is diverted to stderr so stdout stays a clean channel.
"""
import base64
import binascii
import io
import json
import os
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, ai_art, cleanup, core, editor, lyrics, playlist_art, playlists
from .paths import PathEscape

PROTOCOL = 1
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # cover art is a few hundred KB; cap hostile inputs
MAX_LINE_BYTES = 4 * 1024 * 1024   # a playlist batch is large, but not unbounded
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
HEAVY = threading.Lock()  # the core patches module globals during scans, so one at a time
METHODS = {}
CANCEL = {}
CANCEL_LOCK = threading.Lock()


class Cancelled(Exception):
    """A client asked to stop a long-running request."""


class RpcError(Exception):
    def __init__(self, message, code="error"):
        super().__init__(message)
        self.code = code


def method(name=None, heavy=False):
    def register(function):
        METHODS[name or function.__name__] = (function, heavy)
        return function
    return register


def data_url(data, mime):
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def png_from_rgb(rgb, size):
    from PIL import Image
    out = io.BytesIO()
    Image.frombytes("RGB", (size, size), rgb).save(out, "PNG")
    return out.getvalue()


def sniff_mime(data):
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "application/octet-stream"


def image_bytes(params):
    """Read cover art from a bounded data URL or an explicitly chosen image file.

    The path form is still needed by the native picker, but it never follows symlinks,
    only accepts image extensions, and is capped before the whole file is read.
    """
    if params.get("image_b64"):
        encoded = str(params["image_b64"])
        prefix, separator, payload = encoded.partition(",")
        if not separator or not prefix.startswith("data:image/") or ";base64" not in prefix:
            raise RpcError("only image data URLs are accepted", "image")
        if len(payload) > MAX_IMAGE_BYTES * 4 // 3 + 4:
            raise RpcError(f"image too large (maximum {MAX_IMAGE_BYTES // 1024 // 1024} MB)",
                           "image")
        try:
            return base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error) as error:
            raise RpcError(f"invalid image data: {error}", "image") from error
    if params.get("image_path"):
        path = Path(str(params["image_path"])).expanduser()
        if path.is_symlink():
            raise RpcError("image path must not be a symlink", "image")
        if path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file():
            raise RpcError("choose an image file (JPEG, PNG, WebP, BMP or GIF)", "image")
        try:
            with path.open("rb") as handle:
                data = handle.read(MAX_IMAGE_BYTES + 1)
        except OSError as error:
            raise RpcError(f"can't read image: {error}", "image") from error
        if len(data) > MAX_IMAGE_BYTES:
            raise RpcError(f"image too large (maximum {MAX_IMAGE_BYTES // 1024 // 1024} MB)",
                           "image")
        return data
    return None


@method(heavy=True)
def build_preview(params, emit):
    return core.preflight(
        params["path"], library=params.get("library", True), covers=params.get("covers", True),
        fingerprint=params.get("fingerprint", True), use_cache=params.get("use_cache", True),
        firmware_version=params.get("firmware_version"), scope=params.get("scope", 0),
        allow_folder=params.get("allow_folder", False))


@method()
def cache_clear(params, emit):
    return core.clear_cache()


# ---- methods ------------------------------------------------------------------------------

@method()
def cancel(params, emit):
    """Cooperatively cancel an in-flight request (checked at each progress event)."""
    with CANCEL_LOCK:
        events = [event for wanted, event in CANCEL.values() if wanted == params.get("id")]
    for event in events:
        event.set()
    return {"cancelled": bool(events)}


@method()
def ping(params, emit):
    return {"version": __version__, "protocol": PROTOCOL}


@method()
def list_cards(params, emit):
    from . import vendor  # noqa: F401
    import echo_sync
    roots = echo_sync.mounted_roots()
    players = {str(p) for p in echo_sync.player_cards(roots)}
    found = []
    for root in roots:
        try:
            volume = echo_sync.detect_volume(root)
            found.append({"path": str(root), "file_system": volume.file_system or "unknown",
                          "supported": volume.supported, "used_by_player": str(root) in players})
        except Exception:
            continue
    return found


@method()
def inspect_card(params, emit):
    info = core.inspect_card(params["path"])
    return {"root": str(info.root), "file_system": info.file_system, "supported": info.supported,
            "caveat": info.caveat, "has_echo": info.has_echo, "free_bytes": info.free_bytes,
            "total_bytes": info.total_bytes, "used_bytes": info.used_bytes,
            "tracks": info.tracks, "albums": info.albums,
            "files": info.files, "read_only": info.read_only}


@method()
def browse_dirs(params, emit):
    return core.browse_dirs(params.get("path"))


@method()
def list_block_devices(params, emit):
    return core.list_block_devices()


@method(heavy=True)
def unmount_card(params, emit):
    return core.unmount_card(params["device"])


@method()
def check_fingerprint(params, emit):
    matches, computed, stored = core.check_fingerprint(
        params["path"], scope=params.get("scope", 0),
        firmware_version=params.get("firmware_version"))
    return {"matches": bool(matches), "has_stored": stored is not None}


@method(heavy=True)
def build(params, emit):
    report = core.build(
        params["path"], library=params.get("library", True), covers=params.get("covers", True),
        fingerprint=params.get("fingerprint", True), dry_run=params.get("dry_run", False),
        allow_unmounted=params.get("allow_folder", False), progress=emit,
        use_cache=params.get("use_cache", True), rebuild_cache=params.get("rebuild_cache", False),
        firmware_version=params.get("firmware_version"), scope=params.get("scope", 0))
    return {"tracks": report.tracks, "albums": report.albums, "artists": report.artists,
            "playlists": report.playlists, "covers": report.covers, "chapters": report.chapters,
            "albums_without_art": report.albums_without_art,
            "unreadable_tags": report.unreadable_tags,
            "playlist_problems": report.playlist_problems,
            "fingerprint_recorded": report.fingerprint_recorded, "wrote": report.wrote,
            "seconds": round(report.seconds, 2), "cache": report.cache_stats}


@method(heavy=True)
def library(params, emit):
    """Every track plus existing playlists, for the playlist builder."""
    model, failures = core.load_model(params["path"])
    tracks = [{"path": t.path, "title": t.title, "artist": t.artist, "album": t.album,
               "album_artist": t.album_artist, "genre": t.genre, "year": t.year,
               "disc": t.disc, "number": t.number, "duration_ms": t.duration_ms,
               "narrator": t.narrator, "series": t.series, "series_part": t.series_part,
               "volume": t.volume}
              for t in model.tracks]
    existing = playlists.list_playlists(params["path"], [t["path"] for t in tracks])
    return {"tracks": tracks, "unreadable": failures,
            "playlists": [{"relative": p.relative, "name": p.name, "tracks": p.tracks,
                           "missing": p.missing} for p in existing]}


@method(heavy=True)
def save_playlist(params, emit):
    try:
        target = core.write_playlist(params["path"], params["name"], params["tracks"],
                                     params.get("folder", "Playlists"),
                                     overwrite=params.get("overwrite", False))
    except core.CompanionError as error:
        code = "exists" if "already exists" in str(error) else "error"
        raise RpcError(str(error), code) from error
    return {"file": target.name, "count": len(params["tracks"])}


@method()
def playlist_art_get(params, emit):
    data = playlist_art.load(params["path"], params["name"])
    return {"image": data_url(data, sniff_mime(data)) if data else None,
            "key": f"{playlist_art.playlist_key(params['name']):08x}"}


@method()
def playlist_art_set(params, emit):
    data = image_bytes(params)
    if data is None:
        raise RpcError("no image supplied", "image")
    try:
        return playlist_art.save(params["path"], params["name"], data)
    except (ValueError, OSError) as error:
        raise RpcError(str(error), "image") from error


@method()
def playlist_art_clear(params, emit):
    return {"removed": playlist_art.clear(params["path"], params["name"])}


@method(heavy=True)
def image_models(params, emit):
    try:
        return {"models": ai_art.fetch_models(params["base_url"], params.get("api_key", ""))}
    except core.CompanionError as error:
        raise RpcError(str(error)) from error


@method(heavy=True)
def image_generate(params, emit):
    try:
        data = ai_art.generate(params["base_url"], params.get("model", ""), params.get("prompt", ""),
                               params.get("api_key", ""), params.get("size", "1024x1024"))
    except core.CompanionError as error:
        raise RpcError(str(error)) from error
    return {"image": data_url(data, "image/jpeg")}


@method(heavy=True)
def tags(params, emit):
    rows = editor.scan_tracks(params["path"])
    return [{"path": path, "tags": values} for path, values in rows]


@method(heavy=True)
def apply_edits(params, emit):
    cover = image_bytes(params)
    if cover is None and params.get("resize_current") and params.get("changes"):
        first_track = next(iter(params["changes"]))
        cover = editor.current_cover(params["path"], first_track)
        if cover is None:
            raise RpcError("no current cover art to resize", "image")
    try:
        result = editor.apply(
            params["path"], params["changes"], cover=cover,
            embed=params.get("embed", True), folder=params.get("folder", False),
            max_side=params.get("max_side", editor.MAX_COVER_SIDE),
            square_crop=bool(params.get("square_crop", False)),
        )
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error
    return {"operation": result.operation, "changed": result.changed, "skipped": result.skipped,
            "covers_written": result.covers_written}


@method(heavy=True)
def undo(params, emit):
    try:
        return {"restored": editor.undo(params.get("operation"))}
    except editor.EditError as error:
        raise RpcError(str(error), "nothing") from error


@method()
def list_operations(params, emit):
    return editor.list_operations()


@method()
def operation_history(params, emit):
    return editor.operation_details()


@method(heavy=True)
def lyrics_scan(params, emit):
    return lyrics.scan_lyrics(params["path"])


@method(heavy=True)
def lyrics_read(params, emit):
    try:
        return lyrics.read_lyrics(params["path"], params["track"])
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error


@method(heavy=True)
def lyrics_apply(params, emit):
    try:
        result = lyrics.apply_lyrics(params["path"], params["changes"],
                                     mode=params.get("mode", "both"))
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error
    return {"operation": result.operation, "changed": result.changed, "skipped": result.skipped}


@method(heavy=True)
def lyrics_import_album(params, emit):
    """Fetch and save every track on an album as one undoable operation."""
    try:
        return lyrics.import_album(params["path"], params["tracks"],
                                   mode=params.get("mode", "both"), emit=emit)
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error


@method(heavy=True)
def cleanup_scan(params, emit):
    return {"categories": cleanup.CATEGORIES,
            "items": cleanup.scan(params["path"], params.get("categories"))}


@method(heavy=True)
def cleanup_remove(params, emit):
    try:
        return cleanup.remove(params["path"], params["paths"])
    except editor.EditError as error:
        raise RpcError(str(error), "nothing") from error


@method()
def lyrics_fetch(params, emit):
    try:
        return lyrics.fetch_lrclib(
            params["path"], params["track"],
            title=params.get("title"), artist=params.get("artist"),
            album=params.get("album"), duration=params.get("duration"),
        )
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error


@method()
def cover_current(params, emit):
    details = editor.cover_details(params["path"], params["track"])
    data = details["data"]
    return {
        "image": data_url(data, sniff_mime(data)) if data else None,
        "source": details["source"],
        "active": details["active"],
        "embedded": details["embedded"],
        "folder": details["folder"],
        "has_cover_jpg": details["has_cover_jpg"],
    }


@method(heavy=True)
def covers_grid(params, emit):
    """One data URL per representative track, for album cover tiles."""
    out = {}
    for relative in params.get("tracks", []):
        try:
            data = editor.current_cover(params["path"], relative)
            out[relative] = data_url(data, sniff_mime(data)) if data else None
        except (editor.EditError, OSError):
            out[relative] = None
    return out


@method()
def cover_preview(params, emit):
    """What the player will show for this image (128x128, centre-cropped, dithered)."""
    data = image_bytes(params)
    if data is None and params.get("path") and params.get("track"):
        data = editor.current_cover(params["path"], params["track"])
    if data is None:
        raise RpcError("no image given")
    try:
        max_side = params.get("max_side", editor.MAX_COVER_SIDE)
        square_crop = bool(params.get("square_crop", False))
        prepared = editor.prepare_cover(data, max_side=max_side, square_crop=square_crop)
        info = editor._image_info(prepared)
        rgb, size = editor.device_preview(prepared)
    except editor.EditError as error:
        raise RpcError(str(error), "image") from error
    return {"device": data_url(png_from_rgb(rgb, size), "image/png"),
            "image": data_url(prepared, "image/jpeg"), "size": size,
            "prepared_width": info["width"], "prepared_height": info["height"],
            "prepared_bytes": info["bytes"]}


# ---- server -------------------------------------------------------------------------------

def handle(line, send):
    request_id = None
    token = None
    try:
        request = json.loads(line)
        request_id = request.get("id")
        if isinstance(request_id, (dict, list)) or request_id is None:
            raise ValueError("id must be a number, string or null")
        function, heavy = METHODS[request["method"]]
    except (ValueError, KeyError, AttributeError, TypeError) as error:
        what = f"unknown method {error}" if isinstance(error, KeyError) else f"bad request: {error}"
        send({"id": request_id if isinstance(request_id, (str, int, float, type(None)))
              else None,
              "ok": False, "error": {"message": what, "code": "bad"}})
        return

    # Use an internal token so duplicate ids cannot steal another request's cancel event.
    # id(request) can be recycled after a fast request, so use a fresh object instead.
    token = object()
    cancel_event = threading.Event()
    with CANCEL_LOCK:
        CANCEL[token] = (request_id, cancel_event)

    def emit(text):
        if cancel_event.is_set():
            raise Cancelled()
        send({"event": "progress", "id": request_id, "line": text})

    try:
        if heavy:
            with HEAVY:
                result = function(request.get("params") or {}, emit)
        else:
            result = function(request.get("params") or {}, emit)
        send({"id": request_id, "ok": True, "result": result})
    except Cancelled:
        send({"id": request_id, "ok": False,
              "error": {"message": "cancelled", "code": "cancelled"}})
    except RpcError as error:
        send({"id": request_id, "ok": False, "error": {"message": str(error), "code": error.code}})
    except (core.CompanionError, editor.EditError, PathEscape) as error:
        send({"id": request_id, "ok": False,
              "error": {"message": str(error), "code": "bad" if isinstance(error, PathEscape)
                        else "error"}})
    except Exception as error:  # never let one bad call kill the server
        traceback.print_exc(file=sys.stderr)
        send({"id": request_id, "ok": False,
              "error": {"message": f"{type(error).__name__}: {error}", "code": "internal"}})
    finally:
        if token is not None:
            with CANCEL_LOCK:
                CANCEL.pop(token, None)


def serve(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    out = stdout or os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
    if stdout is None:
        sys.stdout = sys.stderr  # stray prints must not corrupt the protocol channel
    lock = threading.Lock()

    def send(message):
        text = json.dumps(message, ensure_ascii=False)
        with lock:
            out.write(text + "\n")
            out.flush()

    send({"event": "ready", "version": __version__, "protocol": PROTOCOL})
    with ThreadPoolExecutor(max_workers=6) as pool:
        for line in stdin:
            if not line.strip():
                continue
            if len(line) > MAX_LINE_BYTES:
                send({"id": None, "ok": False,
                      "error": {"message": "request too large", "code": "bad"}})
                continue
            pool.submit(handle, line, send)
    return 0
