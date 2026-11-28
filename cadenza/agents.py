"""Deterministic, bounded agent workflows with reversible writes.

An agent may interpret a request and propose a plan. It never invents file IDs,
chooses a final playlist order, writes a tag directly, or sends a library dump to
a model. Every proposal is queued for local approval; after approval the exact
before state is recorded so the change can be undone from the MCP panel.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import catalog, curator, editor, metadata, paths, profiles

ALIAS_LIMIT = 50
PROFILE_TRACK_LIMIT = 12
PROFILE_TEXT_LIMIT = 400
FACT_LIMIT = 24


class AgentError(Exception):
    """A bounded workflow was given bad or oversized input."""


def alias_proposal(store, alias, canonical, root_id=None, limit=ALIAS_LIMIT):
    """Propose grey-listed artist/albumartist corrections from local tag values."""
    alias = str(alias or "").strip()
    canonical = str(canonical or "").strip()
    if not alias or not canonical:
        raise AgentError("choose both the current alias and the canonical name")
    if alias.casefold() == canonical.casefold():
        raise AgentError("alias and canonical name are already the same")
    root = store.get_root(int(root_id)) if root_id not in (None, "") else None
    scope = {"page_size": 500, **({"library_kind": root["kind"]} if root else {})}
    tracks = []
    seen_paths = set()
    for field in ("artist", "album_artist"):
        for item in store.query({**scope, field: alias})["items"]:
            if item.get("path") not in seen_paths:
                seen_paths.add(item.get("path"))
                tracks.append(item)
    suggestions = profiles._suggestions(store, alias, canonical, tracks)
    changes = {}
    rows = []
    root_id = int(root["id"]) if root else 0
    for item in suggestions[:max(1, min(ALIAS_LIMIT, int(limit or ALIAS_LIMIT)))]:
        track = store.track_by_path(item["path"])
        if not track:
            continue
        if root and int(track.get("root_id") or 0) != int(root["id"]):
            continue
        if not root_id:
            root_id = int(track.get("root_id") or 0)
        if not root_id:
            continue
        file_id = str(track["file_id"])
        changes.setdefault(file_id, {})[item["field"]] = item["to"]
        rows.append({"file_id": int(track["file_id"]), "field": item["field"],
                     "from": item["from"], "to": item["to"],
                     "relative": item.get("relative") or track.get("relative", "")})
    if not rows or not root_id:
        raise AgentError("no local artist or albumartist tags need this correction")
    return {
        "kind": "alias_normalization", "alias": alias, "canonical": canonical,
        "root_id": root_id,
        "changes": changes, "items": rows, "count": len(rows),
        "rationale": f"Only existing artist/albumartist tags matching “{alias}” are proposed.",
    }


def _compact_facts(facts):
    result = {}
    for key, value in (facts or {}).items():
        if len(result) >= FACT_LIMIT:
            break
        if isinstance(value, str) and len(value) > PROFILE_TEXT_LIMIT:
            value = value[:PROFILE_TEXT_LIMIT].rstrip() + "…"
        result[str(key)[:80]] = value
    return result


def _sources(item):
    return [{"source": str(row.get("source", ""))[:80],
             "url": str(row.get("url") or row.get("source_url") or "")[:500],
             "fetched_ns": int(row.get("fetched_ns") or 0),
             "license": str(row.get("license", ""))[:120],
             "attribution": str(row.get("attribution", ""))[:200]}
            for row in (item.get("sources") or [])[:12]]


def profile_summary(store, kind, name, artist="", params=None):
    """Bounded, cache-only profile context suitable for an agent to summarise."""
    kind = str(kind or "artist").casefold()
    params = params or {}
    if kind == "artist":
        profile = profiles.artist_profile(str(name or "").strip(), params)
        local = {
            "albums": [item.get("name", "") for item in profile["albums"][:PROFILE_TRACK_LIMIT]],
            "top_tracks": [{"title": item.get("title", ""), "artist": item.get("artist", ""),
                            "plays": item.get("play_count", 0)}
                           for item in profile["top_tracks"][:PROFILE_TRACK_LIMIT]],
            "related_artists": [item["artist"] for item in profile["related_artists"][:8]],
            "missing_releases": [item.get("title", "")
                                 for item in profile["missing_releases"][:8]],
        }
    elif kind == "album":
        profile = profiles.album_profile(str(artist or "").strip(), str(name or "").strip(), params)
        local = {
            "tracks": [{"title": item.get("title", ""), "artist": item.get("artist", "")}
                       for item in profile["tracks"][:PROFILE_TRACK_LIMIT]],
            "health": profile["health"],
        }
    elif kind == "track":
        profile = profiles.track_profile(str(name or "").strip(), params)
        if not profile:
            raise AgentError("track is not in the catalog")
        local = {
            "title": profile["track"].get("title", ""),
            "artist": profile["track"].get("artist", ""),
            "album": profile["track"].get("album", ""),
            "copies": len(profile["copies"]),
            "similar": [item.get("title", "") for item in profile["similar"][:8]],
        }
    else:
        raise AgentError("profile kind must be artist, album or track")
    facts = _compact_facts(profile.get("facts"))
    bio = str(profile.get("bio") or "")[:PROFILE_TEXT_LIMIT]
    if bio and len(profile.get("bio") or "") > PROFILE_TEXT_LIMIT:
        bio = bio.rstrip() + "…"
    return {
        "kind": kind, "name": profile.get("name", ""), "cached": bool(profile.get("cached")),
        "facts": facts, "bio": bio, "sources": _sources(profile),
        "local": local, "note": str((profile.get("note") or {}).get("note", ""))[:2000],
        "source_label": "Local catalog + cached metadata; no network request was made.",
    }


def playlist_proposal(store, root_id, prompt, seeds, mode="", length=0, options=None):
    """Local prompt parser + deterministic scorer; no file IDs are trusted from LLM text."""
    root = store.get_root(int(root_id))
    parsed = curator.parse_prompt(prompt)
    seed_paths = [store.track_by_path(str(path))["path"] for path in (seeds or [])
                  if store.track_by_path(str(path))]
    if not seed_paths:
        raise AgentError("choose at least one seed track from the catalog")
    chosen_mode = str(mode or ("two_seed" if len(seed_paths) > 1 else "artist_radio"))
    if chosen_mode in ("two_seed", "genre_bridge") and len(seed_paths) < 2:
        raise AgentError("this playlist mode needs two seed tracks")
    params = {
        "root_id": int(root["id"]), "library_kind": root["kind"],
        "mode": chosen_mode, "seed_paths": seed_paths,
        "length": int(length or parsed.get("length") or 24),
        "name": parsed.get("name") or "Curated Mix",
        "constraints": parsed.get("constraints") or {},
        **(options or {}),
    }
    draft = curator.curate(params)
    tracks = []
    for item in draft["items"]:
        row = store.track_by_path(item["path"])
        if row and int(row.get("root_id") or 0) == int(root["id"]):
            tracks.append(row["path"])
    if not tracks:
        raise AgentError("the draft has no tracks in this library root")
    return {
        "kind": "playlist", "root_id": int(root["id"]), "name": draft["name"][:80],
        "mode": draft["mode"], "tracks": tracks, "items": draft["items"],
        "warnings": draft.get("warnings", [])[:20],
        "rationale": {"source": parsed.get("source", "local"),
                      "notes": parsed.get("notes", [])[:20],
                      "constraints": parsed.get("constraints", {})},
        "folder": "Playlists",
    }


def cache_snapshot(store, entity_type, key):
    """Exactly what is in the metadata cache before an agent refresh."""
    with store.connection() as db:
        facts = [dict(row) for row in db.execute(
            "SELECT * FROM metadata_facts WHERE entity_type=? AND entity_key=?",
            (entity_type, key)).fetchall()]
        images = [dict(row) for row in db.execute(
            "SELECT * FROM metadata_images WHERE entity_type=? AND entity_key=?",
            (entity_type, key)).fetchall()]
    return {"entity_type": entity_type, "key": key, "facts": facts, "images": images}


def restore_cache(store, snapshot):
    entity_type = str(snapshot.get("entity_type") or "")
    key = str(snapshot.get("key") or "")
    with store.connection() as db:
        db.execute("DELETE FROM metadata_facts WHERE entity_type=? AND entity_key=?",
                   (entity_type, key))
        db.execute("DELETE FROM metadata_images WHERE entity_type=? AND entity_key=?",
                   (entity_type, key))
        for row in snapshot.get("facts") or []:
            db.execute(
                "INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value, "
                "source_url, fetched_ns, license, attribution) VALUES(?,?,?,?,?,?,?,?,?)",
                (entity_type, key, row.get("source_id"), row.get("fact"), row.get("value", ""),
                 row.get("source_url", ""), int(row.get("fetched_ns") or 0),
                 row.get("license", ""), row.get("attribution", "")))
        for row in snapshot.get("images") or []:
            db.execute(
                "INSERT INTO metadata_images(entity_type, entity_key, source_id, url, path, "
                "license, attribution, fetched_ns) VALUES(?,?,?,?,?,?,?,?)",
                (entity_type, key, row.get("source_id"), row.get("url", ""),
                 row.get("path", ""), row.get("license", ""), row.get("attribution", ""),
                 int(row.get("fetched_ns") or 0)))
        db.commit()


def edge_snapshot(store, edge_id):
    with store.connection() as db:
        row = db.execute("SELECT * FROM graph_edges WHERE id=?", (int(edge_id),)).fetchone()
    return dict(row) if row else None


def restore_edge(store, before, after=None):
    with store.connection() as db:
        if before and before.get("id"):
            db.execute("DELETE FROM graph_edges WHERE id=?", (int(before["id"]),))
            columns = [key for key in before if key != "id"]
            db.execute(
                f"INSERT INTO graph_edges({', '.join(['id'] + columns)}) "
                f"VALUES({', '.join('?' for _ in range(len(columns) + 1))})",
                [int(before["id"])] + [before[key] for key in columns])
        elif after and after.get("edge_id"):
            db.execute("DELETE FROM graph_edges WHERE id=?", (int(after["edge_id"]),))
        db.commit()


def playlist_target(root, name, folder="Playlists"):
    target_dir, _ = paths.safe_relative(root, folder or "Playlists", "folder")
    safe = "".join(char for char in str(name or "") if char not in '\\/:*?"<>|').strip()
    if not safe:
        raise AgentError("playlist name is empty")
    target = target_dir / f"{safe}.m3u8"
    relative = paths.safe_relative(root, target, "playlist")[1]
    return target, relative


def record(store, approval_id, host, kind, target, before, after):
    """Attach a reversible operation to an approved agent write."""
    return store.agent_operation_create(kind, target, before, after, approval_id, host)


def undo(store, operation_id, host="local-app"):
    """Apply the inverse of one recorded agent write, then audit it."""
    row = store.agent_operation_get(operation_id)
    if not row:
        raise AgentError("unknown agent operation")
    if row["undone"]:
        raise AgentError("agent operation was already undone")
    before = json.loads(row["before_json"] or "{}")
    after = json.loads(row["after_json"] or "{}")
    kind = row["kind"]
    if kind == "file_operation":
        operation = str(after.get("operation") or "")
        if not operation:
            raise AgentError("agent operation has no file backup")
        restored = editor.undo(operation)
        summary = f"file backup {operation}"
    elif kind == "metadata_cache":
        restore_cache(store, before)
        restored = len(before.get("facts") or []) + len(before.get("images") or [])
        summary = "restored metadata cache"
    elif kind == "graph_edge":
        restore_edge(store, before.get("edge"), after.get("result"))
        restored = 1
        summary = "restored graph edge"
    elif kind == "playlist_file":
        root = str(before.get("root") or after.get("root") or "")
        relative = str(before.get("relative") or after.get("relative") or "")
        if not root or not relative:
            raise AgentError("playlist operation has no root")
        target, _ = paths.safe_relative(root, relative, "playlist")
        if before.get("exists"):
            content = str(before.get("content") or "")
            temporary = target.with_name(f".cadenza-undo-{os.getpid()}-{time.time_ns()}.m3u8")
            temporary.write_text(content, encoding="utf-8")
            os.replace(temporary, target)
        elif target.exists():
            target.unlink()
        restored = 1
        summary = "restored playlist file"
    else:
        raise AgentError(f"unknown agent operation type {kind}")
    store.agent_operation_finish(operation_id)
    store.mcp_audit(host, "agent_undo", {"operation": operation_id},
                    f"{summary} for approval {row['approval_id'] or 'local'}")
    return {"restored": restored, "kind": kind, "operation": operation_id}
