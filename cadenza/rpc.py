"""JSON-lines RPC over stdio, so the GUI (the Tauri app) can drive the core.

One JSON object per line on stdin:   {"id": 1, "method": "catalog_stats", "params": {}}
Replies on stdout:                   {"id": 1, "ok": true, "result": ...}
                                     {"id": 1, "ok": false, "error": {...}}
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

from . import (__version__, agents, ai_art, backup, catalog, cleanup, core, curator, editor,
               fields, graph, hygiene, hotness, lyrics, mcp_client, mcp_server, metadata,
               playlists, playerctl, pristine, profiles, replaygain, rename)
from .paths import PathEscape

PROTOCOL = 2
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_LINE_BYTES = 4 * 1024 * 1024
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
HEAVY = threading.Lock()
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
    """Read cover art from a bounded data URL or an explicitly chosen image file."""
    if params.get("image_b64"):
        encoded = str(params["image_b64"])
        prefix, separator, payload = encoded.partition(",")
        if not separator or not prefix.startswith("data:image/") or ";base64" not in prefix:
            raise RpcError("only image data URLs are accepted", "image")
        if len(payload) > MAX_IMAGE_BYTES * 4 // 3 + 4:
            raise RpcError(f"image too large (maximum {MAX_IMAGE_BYTES // 1024 // 1024} MB)", "image")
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
            raise RpcError(f"image too large (maximum {MAX_IMAGE_BYTES // 1024 // 1024} MB)", "image")
        return data
    return None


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
    return {"version": __version__, "protocol": PROTOCOL,
            "database": str(catalog.default_db_path())}


@method()
def browse_dirs(params, emit):
    return core.browse_dirs(params.get("path"))


@method()
def catalog_root_add(params, emit):
    try:
        return catalog.Catalog().add_root(params["path"], params.get("label"), params.get("kind"))
    except (catalog.CatalogError, OSError) as error:
        raise RpcError(str(error), "catalog") from error


@method()
def catalog_root_list(params, emit):
    return {"roots": catalog.Catalog().list_roots()}


@method()
def catalog_root_remove(params, emit):
    return catalog.Catalog().remove_root(params["root_id"])


@method()
def catalog_root_set_enabled(params, emit):
    return catalog.Catalog().set_root_enabled(params["root_id"], params.get("enabled", True))


@method()
def catalog_root_set_kind(params, emit):
    try:
        return catalog.Catalog().set_root_kind(params["root_id"], params["kind"])
    except catalog.CatalogError as error:
        raise RpcError(str(error), "catalog") from error


@method(heavy=True)
def catalog_scan(params, emit):
    try:
        return catalog.Catalog().scan(root_id=params.get("root_id"),
                                      path=params.get("path"), progress=emit)
    except (catalog.CatalogError, OSError) as error:
        raise RpcError(str(error), "catalog") from error


@method()
def catalog_query(params, emit):
    return catalog.Catalog().query(params)


@method()
def catalog_stats(params, emit):
    return catalog.Catalog().stats(params.get("library_kind"))


@method()
def library_groups(params, emit):
    """Artist/album aggregates for grid and list views."""
    return catalog.Catalog().groups(params.get("kind", "albums"), params)


@method()
def field_registry(params, emit):
    """All tag fields grouped for one library type; drives the inspector editor."""
    kind = params.get("library_kind", "music")
    if kind not in catalog.ROOT_KINDS:
        raise RpcError(f"unknown library kind: {kind}", "catalog")
    return {
        "kind": kind,
        "labels": fields.GROUP_LABELS,
        "order": list(fields.GROUP_ORDER),
        "groups": [
            {"key": key, "label": label,
             "fields": [{"name": item.name, "label": item.label, "multi": item.multi,
                         "numeric": item.numeric, "writable": item.writable,
                         "reason": item.read_only_reason}
                        for item in items]}
            for key, label, items in fields.grouped_fields(kind)
        ],
    }


@method()
def album_detail(params, emit):
    """Album-wide and per-track tags in one call, for shared and fine-grained edits."""
    if not params.get("album"):
        raise RpcError("choose an album first", "catalog")
    return catalog.Catalog().album_detail(params.get("artist"), params["album"], params)


@method()
def artist_profile(params, emit):
    """Local-first artist page with cache-only external facts."""
    if not params.get("artist"):
        raise RpcError("choose an artist first", "catalog")
    return profiles.artist_profile(params["artist"], params)


@method()
def album_profile(params, emit):
    if not params.get("album"):
        raise RpcError("choose an album first", "catalog")
    return profiles.album_profile(params.get("artist", ""), params["album"], params)


@method()
def track_profile(params, emit):
    if not params.get("path"):
        raise RpcError("choose a track first", "catalog")
    result = profiles.track_profile(params["path"], params)
    if result is None:
        raise RpcError("track is not in the catalog", "catalog")
    return result


@method()
def profile_note_set(params, emit):
    """Save a local-only note; never writes tags or external services."""
    kind = params.get("kind")
    if kind not in profiles.NOTE_KINDS:
        raise RpcError(f"unknown profile kind: {kind}", "bad")
    key = str(params.get("key") or "").strip()
    if not key:
        raise RpcError("profile note needs a key", "bad")
    return catalog.Catalog().set_profile_note(kind, key, params.get("note", ""))


@method()
def library_letters(params, emit):
    return {"items": catalog.Catalog().letters(params.get("kind", "albums"), params)}


@method()
def library_folders(params, emit):
    return catalog.Catalog().folders(params)


@method()
def library_highlights(params, emit):
    return catalog.Catalog().highlights(params, limit=int(params.get("limit", 12)))


@method()
def curator_modes(params, emit):
    """Mode labels for the curation studio; no network or catalog access."""
    return {"items": [{"id": mode, "label": label} for mode, label in curator.MODE_LABELS.items()]}


@method()
def curator_hotness_policy(params, emit):
    """Frozen decision 6: local recent plays only; no external chart source."""
    return hotness.describe()


@method()
def curator_parse_prompt(params, emit):
    """Local proposal only: a name and constraints, never file IDs or an order."""
    return curator.parse_prompt(params.get("prompt", ""))


@method(heavy=True)
def curate_playlist(params, emit):
    """Deterministic two-seed / mode curation with MMR and per-pick explanations."""
    try:
        return curator.curate(params, emit)
    except curator.CurateError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_modes(params, emit):
    """Path modes and edge-source labels for the Music Map."""
    return {"modes": [{"id": key, "label": label} for key, label in graph.MODE_LABELS.items()]}


@method()
def graph_summary(params, emit):
    return graph.summary()


@method()
def graph_search(params, emit):
    return {"items": graph.search(q=params.get("q", ""), kind=params.get("kind"),
                                  limit=params.get("limit", 20))}


@method(heavy=True)
def graph_rebuild(params, emit):
    """Rebuild local/cached edges. Explicit action; no network calls."""
    return graph.rebuild(emit=emit, external=bool(params.get("external", True)))


@method(heavy=True)
def graph_external_refresh(params, emit):
    """Opt-in MusicBrainz/Wikidata relationship lookup into the local cache."""
    try:
        return graph.external_refresh(params=params, emit=emit)
    except graph.GraphError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_neighbors(params, emit):
    try:
        return graph.neighbors(catalog.Catalog(), params.get("node"),
                               depth=params.get("depth", 1), mode=params.get("mode", "mixed"),
                               limit=params.get("limit", graph.MAX_NEIGHBORS))
    except graph.GraphError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_degrees(params, emit):
    try:
        return graph.degrees(catalog.Catalog(), params.get("node"),
                             depth=params.get("depth", 3), mode=params.get("mode", "mixed"))
    except graph.GraphError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_path(params, emit):
    """Weighted, edge-disjoint alternatives with visible source chips."""
    try:
        return graph.paths(catalog.Catalog(), params.get("from_node"), params.get("to_node"), params)
    except graph.GraphError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_explain(params, emit):
    try:
        return graph.explain(catalog.Catalog(), params)
    except graph.GraphError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_path_tracks(params, emit):
    """A visible path becomes an editable local-track draft, never a silent write."""
    try:
        return graph.path_tracks(catalog.Catalog(), params)
    except graph.GraphError as error:
        raise RpcError(str(error), "bad") from error


@method()
def graph_update_edge(params, emit):
    """Local write: add a user link or hide/unhide an edge."""
    try:
        return graph.update_edge(catalog.Catalog(), params)
    except (graph.GraphError, ValueError) as error:
        raise RpcError(str(error), "bad") from error


@method()
def metadata_sources(params, emit):
    from . import metadata
    return {"items": metadata.sources()}


@method(heavy=True)
def metadata_album(params, emit):
    """Opt-in album lookup; writes only the local metadata cache."""
    from . import metadata
    try:
        return metadata.lookup_album(
            params["artist"], params["album"], barcode=params.get("barcode"),
            refresh=bool(params.get("refresh")), progress=emit)
    except metadata.MetadataError as error:
        raise RpcError(str(error), "metadata") from error


@method(heavy=True)
def metadata_artist(params, emit):
    """Opt-in artist lookup; writes only the local metadata cache."""
    from . import metadata
    try:
        return metadata.lookup_artist(params["artist"],
                                      refresh=bool(params.get("refresh")), progress=emit)
    except metadata.MetadataError as error:
        raise RpcError(str(error), "metadata") from error


@method()
def metadata_providers_list(params, emit):
    """Optional providers with opt-in state; keys are env placeholders only."""
    from . import providers
    return providers.providers_list()


@method()
def metadata_provider_save(params, emit):
    from . import providers
    try:
        return providers.save_provider(params.get("name"),
                                       bool(params.get("enabled", False)),
                                       params.get("config") or {})
    except providers.ProviderError as error:
        raise RpcError(str(error), "metadata") from error


@method(heavy=True)
def metadata_search_provider(params, emit):
    """Opt-in upstream search; caches attributed results, never writes tags."""
    from . import providers
    try:
        return providers.search(params.get("name"), params.get("query"),
                                params.get("limit", providers.MAX_ITEMS), emit)
    except (providers.ProviderError, ValueError) as error:
        raise RpcError(str(error), "metadata") from error


@method()
def metadata_provider_cached(params, emit):
    from . import providers
    try:
        return providers.cached_search(params.get("name"), params.get("query"))
    except providers.ProviderError as error:
        raise RpcError(str(error), "metadata") from error


@method()
def metadata_provider_preview(params, emit):
    """Read-only old -> new plan for mapping a cached result onto local tags."""
    from . import providers
    try:
        return providers.preview_tag_changes(
            params.get("name"), params.get("query"), params.get("item_id"),
            params.get("path"), params.get("tracks") or [])
    except providers.ProviderError as error:
        raise RpcError(str(error), "metadata") from error


@method()
def library(params, emit):
    """Compact track list plus playlists, for the playlist builder."""
    items = catalog.Catalog().all_tracks(limit=int(params.get("limit", 50000)))
    tracks = [{"path": item["path"], "title": item["title"], "artist": item["artist"],
               "album": item["album"], "album_artist": item["album_artist"],
               "genre": item["genre"], "year": item["year"], "disc": item["disc_no"],
               "number": item["track_no"], "duration_ms": item["duration_ms"]}
              for item in items]
    existing = playlists.list_playlists(params["path"], [item["path"] for item in tracks])
    return {"tracks": tracks, "unreadable": [],
            "playlists": [{"relative": p.relative, "name": p.name, "tracks": p.tracks,
                           "missing": p.missing} for p in existing]}


@method()
def save_playlist(params, emit):
    try:
        target = core.write_playlist(params["path"], params["name"], params["tracks"],
                                     params.get("folder", "Playlists"),
                                     overwrite=params.get("overwrite", False))
    except core.CompanionError as error:
        code = "exists" if "already exists" in str(error) else "error"
        raise RpcError(str(error), code) from error
    return {"file": target.name, "count": len(params["tracks"])}


@method(heavy=True)
def image_models(params, emit):
    try:
        return {"models": ai_art.fetch_models(params["base_url"], params.get("api_key", ""))}
    except core.CompanionError as error:
        raise RpcError(str(error)) from error


@method(heavy=True)
def image_generate(params, emit):
    try:
        data = ai_art.generate(params["base_url"], params.get("model", ""),
                               params.get("prompt", ""), params.get("api_key", ""),
                               params.get("size", "1024x1024"))
    except core.CompanionError as error:
        raise RpcError(str(error)) from error
    return {"image": data_url(data, "image/jpeg")}


@method(heavy=True)
def tags(params, emit):
    root = params["path"]
    rows = editor.scan_tracks(root)
    return [{"path": path, "tags": values} for path, values in rows]


@method()
def tags_read(params, emit):
    """Read all editable tags for a small, explicit set of tracks."""
    root = params["path"]
    rows = []
    for relative in params.get("tracks", []):
        try:
            rows.append({"path": relative, "tags": editor.read_tags(root, relative)})
        except editor.EditError as error:
            rows.append({"path": relative, "tags": {}, "error": str(error)})
    return rows


@method()
def raw_frames_read(params, emit):
    """Read custom TXXX/WXXX/freeform/comment frames for explicit tracks."""
    root = params["path"]
    rows = []
    for relative in params.get("tracks", []):
        try:
            rows.append({"path": relative, "frames": editor.read_raw_frames(root, relative)})
        except editor.EditError as error:
            rows.append({"path": relative, "frames": [], "error": str(error)})
    return rows


@method(heavy=True)
def apply_edits(params, emit):
    cover = image_bytes(params)
    if cover is None and params.get("resize_current") and params.get("changes"):
        first_track = next(iter(params["changes"]))
        cover = editor.current_cover(params["path"], first_track)
        if cover is None:
            raise RpcError("no current cover art to resize", "image")
    raw_changes = params.get("raw_changes") or {}
    if not isinstance(raw_changes, dict):
        raise RpcError("raw_changes must be an object keyed by track", "edit")
    try:
        result = editor.apply(
            params["path"], params["changes"], cover=cover,
            embed=params.get("embed", True), folder=params.get("folder", False),
            max_side=params.get("max_side", editor.MAX_COVER_SIDE),
            square_crop=bool(params.get("square_crop", False)),
            raw_edits=raw_changes,
        )
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error
    catalog.Catalog().refresh_paths(
        [str(Path(params["path"]).resolve() / path) for path in result.changed])
    return {"operation": result.operation, "changed": result.changed,
            "raw_changed": result.raw_changes, "skipped": result.skipped,
            "covers_written": result.covers_written}


@method()
def rename_preview(params, emit):
    """Read-only rename plan with collision and path-safety checks."""
    tracks = params.get("tracks") or []
    if not isinstance(tracks, list):
        raise RpcError("tracks must be a list", "edit")
    template = params.get("template") or rename.DEFAULT_TEMPLATE
    try:
        return rename.preview(params["path"], tracks, template)
    except rename.RenameError as error:
        raise RpcError(str(error), "edit") from error


@method(heavy=True)
def rename_apply(params, emit):
    """Move approved destinations with one backup and one undo record."""
    moves = params.get("moves") or {}
    if not isinstance(moves, dict):
        raise RpcError("moves must be an object keyed by current track", "edit")
    emit(f"Renaming {len(moves)} file{'s' if len(moves) != 1 else ''}…")
    try:
        result = rename.apply(params["path"], moves)
    except rename.RenameError as error:
        raise RpcError(str(error), "edit") from error
    # Reconcile every move recorded in the manifest, including a move whose
    # post-move verification failed: the file is still at its new path.
    pairs = [(item["from"], item["to"]) for item in editor.operation_moves(result.operation)]
    if pairs:
        catalog.Catalog().rename_paths(pairs)
    return {"operation": result.operation, "moved": result.moved,
            "skipped": result.skipped}


@method()
def filename_parse(params, emit):
    """Read-only filename-to-tag plan; the result feeds edits_preview/apply_edits."""
    tracks = params.get("tracks") or []
    if not isinstance(tracks, list):
        raise RpcError("tracks must be a list", "edit")
    try:
        return rename.parse_names(params["path"], tracks, params.get("pattern"))
    except rename.RenameError as error:
        raise RpcError(str(error), "edit") from error


@method()
def raw_frames_preview(params, emit):
    """Read-only preview of custom-frame writes, before any file is touched."""
    raw_changes = params.get("raw_changes") or {}
    if not isinstance(raw_changes, dict):
        raise RpcError("raw_changes must be an object keyed by track", "edit")
    rows = []
    for relative, operations in raw_changes.items():
        try:
            current = editor.read_raw_frames(params["path"], relative)
        except editor.EditError as error:
            rows.append({"path": relative, "current": [], "planned": [], "error": str(error)})
            continue
        planned, error = [], None
        try:
            planned = editor.normalise_raw_edits(operations)
        except editor.EditError as problem:
            error = str(problem)
            planned = []
        rows.append({"path": relative, "current": current, "planned": planned, "error": error})
    return {"items": rows, "total": len(rows)}


@method()
def edits_preview(params, emit):
    """Read-only batch preview: what a job would write, file by file."""
    rows = []
    for relative, fields in (params.get("changes") or {}).items():
        try:
            current = editor.read_tags(params["path"], relative)
        except editor.EditError as error:
            rows.append({"path": relative, "current": {}, "planned": {}, "error": str(error)})
            continue
        planned = {}
        error = None
        try:
            for key, value in fields.items():
                values = editor.normalise_edit(key, value)
                planned[key] = values
        except editor.EditError as problem:
            error = str(problem)
            planned = {}
        rows.append({"path": relative, "current": current, "planned": planned, "error": error})
    return {"items": rows, "total": len(rows)}


@method(heavy=True)
def bulk_resize_covers(params, emit):
    """Re-embed each selected track's own cover as a square, in one undo."""
    tracks = params.get("tracks", [])
    if not isinstance(tracks, list) or not tracks:
        raise RpcError("select at least one track", "edit")
    max_side = params.get("max_side", editor.PREVIEW_SIZE)
    try:
        max_side = int(max_side)
    except (TypeError, ValueError) as error:
        raise RpcError("invalid cover size", "edit") from error
    if not 16 <= max_side <= editor.MAX_COVER_SIDE:
        raise RpcError(f"cover size must be between 16 and {editor.MAX_COVER_SIDE}", "edit")
    emit(f"Resizing {len(tracks)} cover{'s' if len(tracks) != 1 else ''} to {max_side}×{max_side}…")
    try:
        result = editor.bulk_resize_covers(params["path"], tracks, max_side=max_side)
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error
    catalog.Catalog().refresh_paths(
        [str(Path(params["path"]).resolve() / path) for path in result.changed])
    return {"operation": result.operation, "changed": result.changed,
            "skipped": result.skipped}


@method(heavy=True)
def undo(params, emit):
    operation = params.get("operation")
    paths = editor.operation_paths(operation)
    moves = editor.operation_moves(operation)
    try:
        restored = editor.undo(operation)
    except editor.EditError as error:
        raise RpcError(str(error), "nothing") from error
    if restored:
        store = catalog.Catalog()
        if moves:
            store.rename_paths([(item["to"], item["from"]) for item in moves])
        # After a rename the new paths no longer exist; refreshing them would
        # leave stale 'missing' rows in the catalog.
        existing = [path for path in paths if Path(path).exists()]
        try:
            store.refresh_paths(existing)
        except Exception as error:  # the files are already restored
            emit(f"Catalog refresh skipped: {error}")
    return {"restored": restored}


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
    catalog.Catalog().refresh_paths(
        [str(Path(params["path"]).resolve() / path) for path in result.changed])
    return {"operation": result.operation, "changed": result.changed,
            "skipped": result.skipped}


@method(heavy=True)
def lyrics_import_album(params, emit):
    """Fetch and save every track on an album as one undoable operation."""
    try:
        result = lyrics.import_album(params["path"], params["tracks"],
                                     mode=params.get("mode", "both"), emit=emit,
                                     only_missing=bool(params.get("only_missing", False)))
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error
    catalog.Catalog().refresh_paths(
        [str(Path(params["path"]).resolve() / path) for path in result.get("changed", [])])
    return result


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


@method()
def track_feedback(params, emit):
    try:
        return catalog.Catalog().feedback(
            params["path"], played=params.get("played", False),
            skipped=params.get("skipped", False), liked=params.get("liked"),
            favorite=params.get("favorite"), clear_liked=bool(params.get("clear_liked", False)))
    except (catalog.CatalogError, OSError) as error:
        raise RpcError(str(error), "catalog") from error


@method()
def hygiene_scan(params, emit):
    """List removable clutter; nothing is changed until hygiene_remove is called."""
    return {"items": cleanup.scan(params["path"], params.get("categories"))}


@method(heavy=True)
def hygiene_remove(params, emit):
    try:
        result = cleanup.remove(params["path"], params.get("paths", []))
    except editor.EditError as error:
        raise RpcError(str(error), "cleanup") from error
    return result


@method()
def hygiene_rules_list(params, emit):
    """User-defined tag rules saved in the local catalog."""
    return {"items": catalog.Catalog().hygiene_rules()}


@method()
def hygiene_rule_save(params, emit):
    try:
        rule = hygiene.validate_rule(params.get("rule"))
    except hygiene.HygieneError as error:
        raise RpcError(str(error), "edit") from error
    store = catalog.Catalog()
    existing = store.hygiene_rules()
    if len(existing) >= hygiene.MAX_RULES and not any(item["id"] == rule["id"] for item in existing):
        raise RpcError(f"at most {hygiene.MAX_RULES} rules are allowed", "edit")
    store.save_hygiene_rule(rule)
    return rule


@method()
def hygiene_rule_delete(params, emit):
    removed = catalog.Catalog().delete_hygiene_rule(params.get("id"))
    return {"deleted": bool(removed)}


@method(heavy=True)
def hygiene_rules_scan(params, emit):
    """Read-only regex/score report; saved rules are used unless drafts are passed."""
    rules = params["rules"] if "rules" in params else catalog.Catalog().hygiene_rules()
    try:
        return hygiene.scan(params["path"], rules, params.get("min_score", 0),
                            params.get("fields"), params.get("limit"))
    except hygiene.HygieneError as error:
        raise RpcError(str(error), "edit") from error


@method()
def hygiene_preview(params, emit):
    """Revalidate selected rule rows without writing anything."""
    try:
        return hygiene.preview(params["path"], params.get("items", []))
    except hygiene.HygieneError as error:
        raise RpcError(str(error), "edit") from error


@method(heavy=True)
def hygiene_apply(params, emit):
    """Write only revalidated proposals, with one backup and one undo."""
    try:
        result = hygiene.apply(params["path"], params.get("items", []))
    except (hygiene.HygieneError, editor.EditError) as error:
        raise RpcError(str(error), "edit") from error
    try:
        catalog.Catalog().refresh_paths(
            [str(Path(params["path"]).resolve() / path) for path in result["changed"]])
    except Exception as error:  # the files are already changed and backed up
        emit(f"Catalog refresh skipped: {error}")
    return result


@method(heavy=True)
def pristine_scan(params, emit):
    """Preview downloader, website and spam frames; nothing is changed."""
    return {"items": pristine.scan(params["path"], params.get("categories"))}


@method(heavy=True)
def pristine_apply(params, emit):
    """Back up, verify and remove only frames from a fresh pristine scan."""
    try:
        result = pristine.apply(params["path"], params.get("items", []),
                                params.get("categories"))
    except editor.EditError as error:
        raise RpcError(str(error), "edit") from error
    try:
        catalog.Catalog().refresh_paths(
            [str(Path(params["path"]).resolve() / path) for path in result["changed"]])
    except Exception as error:  # the files are already changed and backed up
        emit(f"Catalog refresh skipped: {error}")
    return result


# ---- native playback provider --------------------------------------------------------------

def library_path(raw):
    """Resolve a renderer-supplied path and keep it inside a configured root."""
    try:
        target = Path(str(raw)).expanduser().resolve(strict=True)
    except (OSError, ValueError) as error:
        raise RpcError(str(error), "path") from error
    for root in catalog.Catalog().list_roots():
        try:
            if target.is_relative_to(Path(root["path"]).resolve()):
                return target
        except OSError:
            continue
    raise RpcError("track is outside the library", "path")


def player_deck(params):
    slot = str(params.get("slot", "main"))
    if slot not in ("main", "next"):
        raise RpcError("unknown playback deck", "player")
    return slot


@method()
def player_status(params, emit):
    """Report mpv availability without starting it. HTML audio is the fallback."""
    return playerctl.controller(player_deck(params)).status()


@method()
def player_configure(params, emit):
    """Set provider options (ReplayGain, gapless, output device) for all decks."""
    try:
        playerctl.configure({key: params[key] for key in (
            "replay_gain", "replay_gain_preamp", "replay_gain_fallback",
            "replay_gain_clip", "gapless", "output_device") if key in params})
    except (TypeError, ValueError) as error:
        raise RpcError(str(error), "player") from error
    return playerctl.controller("main").status()


@method()
def player_devices(params, emit):
    """List audio outputs advertised by mpv, or an empty list when unavailable."""
    try:
        return playerctl.controller("main").devices()
    except playerctl.PlayerError as error:
        raise RpcError(str(error), "player") from error


@method()
def player_play(params, emit):
    target = library_path(params["path"])
    try:
        controller = playerctl.controller(player_deck(params))
        if params.get("preload"):
            state = controller.preload(target, float(params.get("start", 0)))
        else:
            state = controller.play(target, float(params.get("start", 0)))
        return state
    except playerctl.PlayerError as error:
        raise RpcError(str(error), "player") from error


@method()
def player_pause(params, emit):
    try:
        return playerctl.controller(player_deck(params)).pause(bool(params.get("paused", True)))
    except playerctl.PlayerError as error:
        raise RpcError(str(error), "player") from error


@method()
def player_seek(params, emit):
    try:
        return playerctl.controller(player_deck(params)).seek(
            float(params["seconds"]), bool(params.get("absolute", True)))
    except (playerctl.PlayerError, KeyError, ValueError) as error:
        raise RpcError(str(error), "player") from error


@method()
def player_volume(params, emit):
    try:
        return playerctl.controller(player_deck(params)).set_volume(float(params["level"]))
    except (playerctl.PlayerError, KeyError, ValueError) as error:
        raise RpcError(str(error), "player") from error


@method()
def player_stop(params, emit):
    if params.get("all"):
        playerctl.stop_all()
        return playerctl.controller("main").status()
    return playerctl.controller(player_deck(params)).stop()


@method()
def player_replaygain(params, emit):
    """Read a local file's ReplayGain tags; never writes to the library."""
    target = library_path(params["path"])
    mode = str(params.get("mode", "track"))
    if mode not in ("off", "track", "album"):
        raise RpcError("ReplayGain mode must be off, track or album", "player")
    try:
        gain = replaygain.gain_db(
            target, mode, float(params.get("preamp", 0)),
            float(params.get("fallback", 0)), bool(params.get("clip", False)))
    except (OSError, ValueError) as error:
        raise RpcError(str(error), "player") from error
    return {"gain_db": gain, "linear": 10 ** (gain / 20)}


@method()
def player_open_external(params, emit):
    target = library_path(params["path"])
    try:
        playerctl.open_external(target)
    except playerctl.PlayerError as error:
        raise RpcError(str(error), "player") from error
    return {"opened": str(target)}


# ---- MCP surface --------------------------------------------------------------------------

@method()
def mcp_audit_list(params, emit):
    return {"items": catalog.Catalog().mcp_audit_list(params.get("limit", 100))}


@method()
def mcp_approvals_list(params, emit):
    return {"items": catalog.Catalog().mcp_approval_list(params.get("pending_only", True))}


@method(heavy=True)
def mcp_approval_decide(params, emit):
    """Only the local app can approve a proposed write. Approval executes it."""
    approval_id = str(params.get("id", ""))
    approved = bool(params.get("approved"))
    store = catalog.Catalog()
    if not store.mcp_approval_decide(approval_id, approved):
        raise RpcError("approval is not pending", "missing")
    if not approved:
        store.mcp_audit("local-app", "mcp_reject", {"id": approval_id}, "rejected")
        return {"status": "rejected"}
    try:
        result = mcp_server.execute_approval(approval_id)
    except Exception as error:
        store.mcp_audit("local-app", "mcp_approve", {"id": approval_id}, str(error))
        raise RpcError(str(error), "edit") from error
    store.mcp_audit("local-app", "mcp_approve", {"id": approval_id}, "applied")
    return {"status": "applied", "result": result}


@method()
def mcp_servers_list(params, emit):
    """Server configs are returned with secrets masked even if stored by an older version."""
    return {"items": mcp_client.overview()}


@method()
def mcp_server_add(params, emit):
    try:
        config = mcp_client.normalise_config(params.get("config", {}))
    except mcp_client.ClientError as error:
        raise RpcError(str(error), "config") from error
    server = catalog.Catalog().mcp_server_add(params["name"], config)
    return {"item": {"id": server["id"], "name": server["name"],
                     "enabled": bool(server["enabled"]), "config": config}}


@method()
def mcp_server_update(params, emit):
    config = params.get("config")
    if config is not None:
        try:
            config = mcp_client.normalise_config(config)
        except mcp_client.ClientError as error:
            raise RpcError(str(error), "config") from error
    server = catalog.Catalog().mcp_server_update(
        params["id"], params.get("name"), config, params.get("enabled"))
    if not server:
        raise RpcError("unknown MCP server", "missing")
    return {"item": {"id": server["id"], "name": server["name"],
                     "enabled": bool(server["enabled"]),
                     "config": mcp_client.sanitise_config(server["config_json"])}}


@method()
def mcp_server_remove(params, emit):
    return {"removed": catalog.Catalog().mcp_server_remove(params["id"])}


@method()
def mcp_config_export(params, emit):
    """Portable server config; placeholders survive, literal secrets never do."""
    return {"servers": mcp_client.export_configs()}


@method(heavy=True)
def backup_export(params, emit):
    """Explicit, versioned catalog export; secrets are masked before writing."""
    try:
        return backup.export(
            params.get("path"), include_images=params.get("include_images", True),
            progress=emit)
    except backup.BackupError as error:
        raise RpcError(str(error), "error") from error


@method()
def backup_info(params, emit):
    """Read-only archive preview; nothing is restored until backup_import."""
    try:
        return backup.info(params.get("path"))
    except backup.BackupError as error:
        raise RpcError(str(error), "missing") from error


@method(heavy=True)
def backup_import(params, emit):
    """Explicit catalog restore. Library files are never touched."""
    try:
        return backup.import_archive(
            params.get("path"), params.get("root_map"), progress=emit)
    except backup.BackupError as error:
        raise RpcError(str(error), "error") from error


@method()
def backup_download(params, emit):
    """Base64 chunk of an exported archive, bounded for the JSON-lines channel."""
    try:
        return backup.download_chunk(
            params.get("path"), params.get("offset", 0), params.get("length"))
    except (backup.BackupError, TypeError, ValueError) as error:
        raise RpcError(str(error), "error") from error


@method(heavy=True)
def mcp_tools_list(params, emit):
    store = catalog.Catalog()
    server_id = params.get("server_id")
    try:
        if server_id is not None:
            row, config = mcp_client.server_config(store, server_id)
            items = [{**item, "allowed": mcp_client.is_allowed(config, item["name"])}
                     for item in store.mcp_tools_list(server_id)]
        else:
            items = [{**item, "allowed": True}
                     for item in store.mcp_tools_list(enabled_only=True)]
    except mcp_client.ClientError as error:
        raise RpcError(str(error), "server") from error
    return {"items": items}


@method(heavy=True)
def mcp_server_tools_refresh(params, emit):
    store = catalog.Catalog()
    emit("Discovering tools from external MCP server…")
    try:
        tools = mcp_client.refresh_tools(store, params["id"])
    except mcp_client.ClientError as error:
        raise RpcError(str(error), "server") from error
    except Exception as error:  # SDK/transport failures stay local and readable
        store.mcp_audit("local-app", "mcp_tools_refresh", {"id": params.get("id")}, str(error)[:200])
        raise RpcError(f"MCP connection failed: {error}", "server") from error
    return {"items": tools}


@method(heavy=True)
def mcp_server_tool_call(params, emit):
    try:
        return mcp_client.call_tool(catalog.Catalog(), params["id"], params.get("tool", ""),
                                    params.get("arguments", {}), "local-app")
    except mcp_client.ClientError as error:
        raise RpcError(str(error), "server") from error
    except Exception as error:
        raise RpcError(f"MCP tool call failed: {error}", "server") from error


def _agent_queue(store, label, tool, args, plan, proposal=None):
    approval_id = mcp_server.queue_approval(tool, args, "local-app", plan)
    store.mcp_audit("local-app", label, args, f"pending approval {approval_id}")
    answer = {"approval_id": approval_id, "status": "pending", "message":
              "Approve this proposal in the MCP panel before it is applied."}
    if proposal is not None:
        answer["proposal"] = proposal
    return answer


@method(heavy=True)
def agent_alias_propose(params, emit):
    store = catalog.Catalog()
    try:
        proposal = agents.alias_proposal(store, params.get("alias", ""),
                                         params.get("canonical", ""), params.get("root_id"))
    except (agents.AgentError, catalog.CatalogError) as error:
        raise RpcError(str(error), "agent") from error
    args = {"alias": proposal["alias"], "canonical": proposal["canonical"],
            "root_id": proposal["root_id"]}
    plan = {"root_id": proposal["root_id"], "changes": proposal["changes"],
            "agent": "alias_normalization", "alias": proposal["alias"],
            "canonical": proposal["canonical"], "items": proposal["items"]}
    return _agent_queue(store, "alias_propose", "tags_apply_preview", args, plan, proposal)


@method(heavy=True)
def agent_playlist_propose(params, emit):
    store = catalog.Catalog()
    try:
        proposal = agents.playlist_proposal(store, params.get("root_id"), params.get("prompt", ""),
                                            params.get("seeds", []), params.get("mode", ""),
                                            params.get("length", 0))
    except (agents.AgentError, catalog.CatalogError, curator.CurateError) as error:
        raise RpcError(str(error), "agent") from error
    args = {"root_id": proposal["root_id"], "prompt": str(params.get("prompt", ""))[:200],
            "seeds": (params.get("seeds") or [])[:2], "mode": proposal["mode"]}
    plan = {"root_id": proposal["root_id"], "name": proposal["name"],
            "tracks": proposal["tracks"], "folder": proposal["folder"],
            "agent": "playlist_propose", "rationale": proposal["rationale"],
            "warnings": proposal["warnings"]}
    return _agent_queue(store, "playlist_propose", "playlist_create", args, plan, proposal)


@method(heavy=True)
def agent_profile_refresh(params, emit):
    store = catalog.Catalog()
    entity_type = str(params.get("entity_type") or "artist").casefold()
    name = str(params.get("name") or "").strip()
    artist = str(params.get("artist") or "").strip()
    if entity_type not in ("artist", "album") or not name:
        raise RpcError("choose artist or album and a name", "agent")
    args = {"entity_type": entity_type, "name": name, "artist": artist}
    key = (metadata._cache_key(name, "") if entity_type == "artist"
           else metadata._cache_key(artist, name))
    plan = {**args, "key": key, "agent": "profile_refresh"}
    return _agent_queue(store, "profile_refresh", "metadata_refresh", args, plan)


@method()
def agent_profile_summary(params, emit):
    try:
        summary = agents.profile_summary(catalog.Catalog(), params.get("kind", "artist"),
                                         params.get("name", ""), params.get("artist", ""))
    except agents.AgentError as error:
        raise RpcError(str(error), "agent") from error
    catalog.Catalog().mcp_audit("local-app", "agent_profile_summary",
                                {"kind": params.get("kind"), "name": params.get("name")},
                                "bounded profile")
    return {"summary": summary}


@method()
def agent_operations_list(params, emit):
    return {"items": catalog.Catalog().agent_operations_list(params.get("limit", 100))}


@method(heavy=True)
def agent_undo(params, emit):
    try:
        answer = agents.undo(catalog.Catalog(), params.get("operation"), "local-app")
    except agents.AgentError as error:
        raise RpcError(str(error), "undo") from error
    emit(f"Undid {answer['kind']} from agent approval")
    return answer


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
        send({"id": request_id if isinstance(request_id, (str, int, float, type(None))) else None,
              "ok": False, "error": {"message": what, "code": "bad"}})
        return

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
        send({"id": request_id, "ok": False,
              "error": {"message": str(error), "code": error.code}})
    except (core.CompanionError, catalog.CatalogError, editor.EditError, PathEscape) as error:
        code = "bad" if isinstance(error, PathEscape) else "error"
        send({"id": request_id, "ok": False, "error": {"message": str(error), "code": code}})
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
