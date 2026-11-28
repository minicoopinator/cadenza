"""Local MCP server for Cadenza: read-only by default, approval-gated writes.

The MCP SDK is imported lazily in :func:`build_server`, so a clean install can
still tag and browse without it. Write tools never touch audio files: they queue
a plan in the local catalog and return an approval id. Only this process can
execute a plan, and only after the desktop app has approved it, so a remote MCP
host cannot write to the library on its own.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import __version__, catalog, cleanup, core, editor, playlists, pristine

# Keep this list in sync with the read-only tool names below. Anything not here
# that mutates files must go through queue_approval().
READ_TOOLS = (
    "catalog_stats", "catalog_query", "catalog_search", "track_get",
    "playlist_list", "hygiene_preview", "pristine_preview", "sources_list",
)
WRITE_TOOLS = (
    "hygiene_apply_preview", "pristine_apply_preview", "tags_apply_preview",
    "playlist_create",
)

# Offline description of providers. Nothing is contacted here.
SOURCES = (
    {"name": "local library", "kind": "local", "writes_tags": False},
    {"name": "MusicBrainz", "kind": "metadata", "writes_tags": False},
    {"name": "Wikidata", "kind": "metadata", "writes_tags": False},
    {"name": "Wikipedia", "kind": "metadata", "writes_tags": False},
    {"name": "Wikimedia Commons", "kind": "images", "writes_tags": False},
    {"name": "Cover Art Archive", "kind": "images", "writes_tags": False},
    {"name": "LRCLIB", "kind": "lyrics", "writes_tags": False},
)


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def _host(ctx):
    """Report the connecting host for the audit trail, never for authorization."""
    try:
        params = getattr(ctx.session, "client_params", None)
        info = getattr(params, "client_info", None)
        return str(getattr(info, "name", "") or "local-stdio")[:200]
    except Exception:
        return "local-stdio"


def _audit(ctx, tool, args=None, summary=""):
    catalog.Catalog().mcp_audit(_host(ctx), tool, args or {}, summary)


def _root_path(root_id):
    root = catalog.Catalog().get_root(int(root_id))
    if not root:
        raise ValueError(f"unknown library root {root_id}")
    return root["path"]


def queue_approval(tool, args, host, plan):
    """Create a pending write plan. Callers must return the id, not apply it."""
    if tool not in WRITE_TOOLS:
        raise ValueError(f"{tool} is not an approval-gated write")
    return catalog.Catalog().mcp_approval_create(tool, args, host, plan)


def _finish(approval_id, summary):
    with catalog.Catalog().connection() as db:
        db.execute("UPDATE mcp_approvals SET status='applied' WHERE id=? AND status='approved'",
                   (approval_id,))
        db.commit()


def execute_approval(approval_id):
    """Apply a plan that the local app already approved. No path is trusted raw."""
    record = catalog.Catalog().mcp_approval_get(approval_id)
    if not record or record["status"] != "approved":
        raise editor.EditError("approval is not active")
    args = _as_dict(json.loads(record["args_json"] or "{}"))
    plan = _as_dict(json.loads(record["plan_json"] or "{}"))
    tool = record["tool"]
    store = catalog.Catalog()

    if tool == "hygiene_apply_preview":
        result = cleanup.remove(_root_path(plan["root_id"]), plan.get("paths", []))
    elif tool == "pristine_apply_preview":
        result = pristine.apply(_root_path(plan["root_id"]), plan.get("items", []))
        store.refresh_paths([str(Path(_root_path(plan["root_id"])) / path)
                             for path in result["changed"]])
    elif tool == "tags_apply_preview":
        changes = {}
        for file_id, fields in _as_dict(plan.get("changes")).items():
            track = store.track(file_id)
            if track:
                changes[track["relative"]] = {key: value for key, value in
                                              _as_dict(fields).items() if key in editor.FIELDS}
        result = editor.apply(_root_path(plan["root_id"]), changes)
        store.refresh_paths([str(Path(_root_path(plan["root_id"])) / path)
                             for path in result.changed])
        result = {"operation": result.operation, "changed": result.changed,
                  "skipped": result.skipped}
    elif tool == "playlist_create":
        result = core.write_playlist(_root_path(plan["root_id"]), plan.get("name", ""),
                                     plan.get("tracks", []), plan.get("folder", "Playlists"),
                                     overwrite=False)
        result = {"file": result.name, "count": len(plan.get("tracks", []))}
    else:
        raise editor.EditError(f"unknown approval type {tool}")

    _finish(approval_id, tool)
    store.mcp_audit(record["host"], f"approved:{tool}", args,
                    f"applied approval {approval_id}")
    return result


def build_server():
    """Construct the MCP server. Importing this module does not require the SDK."""
    from mcp.server.mcpserver import Context, MCPServer

    # Inspect evaluates the deferred annotations in each tool's module globals.
    # Context is imported here to keep the SDK optional at module import time.
    globals()["Context"] = Context

    server = MCPServer(
        "cadenza", version=__version__,
        instructions=(
            "Read-only local music catalog tools by default. Writes are proposals: "
            "they return an approval id that must be approved in the Cadenza app "
            "before any file is changed."
        ),
    )

    @server.tool(description="Catalog counts, parser version and database location.")
    def catalog_stats(ctx: Context) -> dict:
        result = catalog.Catalog().stats()
        _audit(ctx, "catalog_stats", {}, f"{result['tracks']} tracks")
        return result

    @server.tool(description="Search or filter the catalog. No free-form filesystem paths.")
    def catalog_query(ctx: Context, q: str = "", artist: str = "", album: str = "",
                      genre: str = "", sort: str = "path", page: int = 1,
                      page_size: int = 50) -> dict:
        params = {"q": q, "sort": sort, "page": page, "page_size": min(200, max(1, page_size))}
        params.update({field: value for field, value in
                       (("artist", artist), ("album", album), ("genre", genre)) if value})
        result = catalog.Catalog().query(params)
        _audit(ctx, "catalog_query", params, f"{len(result['items'])} of {result['total']}")
        return {"items": result["items"], "total": result["total"], "page": result["page"],
                "has_more": result["has_more"]}

    @server.tool(description="Full-text search over titles, artists, albums and tags.")
    def catalog_search(ctx: Context, text: str, limit: int = 20) -> list:
        params = {"q": text, "page_size": min(100, max(1, limit))}
        result = catalog.Catalog().query(params)["items"]
        _audit(ctx, "catalog_search", params, f"{len(result)} hits")
        return result

    @server.tool(description="One track by catalog file id, never by filesystem path.")
    def track_get(ctx: Context, file_id: int) -> dict | None:
        result = catalog.Catalog().track(file_id)
        _audit(ctx, "track_get", {"file_id": file_id}, "found" if result else "missing")
        return result

    @server.tool(description="List playlists in one library root, by catalog root id.")
    def playlist_list(ctx: Context, root_id: int) -> list:
        root = catalog.Catalog().get_root(int(root_id))
        if not root:
            raise ValueError(f"unknown library root {root_id}")
        tracks = catalog.Catalog().all_tracks()
        result = [{"relative": item.relative, "name": item.name, "tracks": item.tracks,
                   "missing": item.missing}
                  for item in playlists.list_playlists(root["path"],
                                                       [row["path"] for row in tracks])]
        _audit(ctx, "playlist_list", {"root_id": root_id}, f"{len(result)} playlists")
        return result

    @server.tool(description="Preview clutter in one library root. Read-only.")
    def hygiene_preview(ctx: Context, root_id: int) -> list:
        result = cleanup.scan(_root_path(root_id))
        _audit(ctx, "hygiene_preview", {"root_id": root_id}, f"{len(result)} items")
        return result

    @server.tool(description="Preview downloader and spam tag frames. Read-only.")
    def pristine_preview(ctx: Context, root_id: int) -> list:
        result = pristine.scan(_root_path(root_id))
        _audit(ctx, "pristine_preview", {"root_id": root_id}, f"{len(result)} frames")
        return result

    @server.tool(description="List configured metadata sources and their capabilities.")
    def sources_list(ctx: Context) -> list:
        _audit(ctx, "sources_list", {}, f"{len(SOURCES)} sources")
        return list(SOURCES)

    def _queue(ctx, tool, args, plan):
        approval_id = queue_approval(tool, args, _host(ctx), plan)
        _audit(ctx, tool, args, f"pending approval {approval_id}")
        return {"approval_id": approval_id, "status": "pending",
                "message": "Approve this change in Cadenza before it is applied."}

    @server.tool(description="Propose removing previewed clutter. Creates a pending approval.")
    def hygiene_apply_preview(ctx: Context, root_id: int, paths: list[str]) -> dict:
        return _queue(ctx, "hygiene_apply_preview", {"root_id": root_id, "paths": paths},
                      {"root_id": root_id, "paths": paths})

    @server.tool(description="Propose removing previewed tag frames. Creates a pending approval.")
    def pristine_apply_preview(ctx: Context, root_id: int, items: list[dict]) -> dict:
        clean = [{"path": item.get("path"), "frame": item.get("frame")}
                 for item in items if isinstance(item, dict)]
        return _queue(ctx, "pristine_apply_preview", {"root_id": root_id, "items": clean},
                      {"root_id": root_id, "items": clean})

    @server.tool(description="Propose tag edits by catalog file id. Creates a pending approval.")
    def tags_apply_preview(ctx: Context, root_id: int, changes: dict) -> dict:
        clean = {str(key): {str(field): value for field, value in _as_dict(fields).items()
                            if field in editor.FIELDS}
                 for key, fields in _as_dict(changes).items()}
        return _queue(ctx, "tags_apply_preview", {"root_id": root_id, "changes": clean},
                      {"root_id": root_id, "changes": clean})

    @server.tool(description="Propose a .m3u8 playlist. Creates a pending approval.")
    def playlist_create(ctx: Context, root_id: int, name: str, file_ids: list[int],
                        folder: str = "Playlists") -> dict:
        store = catalog.Catalog()
        tracks = [track["path"] for file_id in file_ids
                  if (track := store.track(file_id))]
        plan = {"root_id": root_id, "name": name, "tracks": tracks, "folder": folder}
        return _queue(ctx, "playlist_create",
                      {"root_id": root_id, "name": name, "file_ids": file_ids}, plan)

    return server


def main():
    build_server().run("stdio")


if __name__ == "__main__":
    main()
