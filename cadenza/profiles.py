"""Standalone profile assembly.

The local catalog is the source of truth for library facts. External facts come only
from the local metadata cache; nothing here performs a network request or writes a tag.
Tag corrections are suggestions with an exact file/field/value, always previewed and
applied through the normal backup/undo path by the caller.
"""
from __future__ import annotations

from . import catalog, metadata

NOTE_KINDS = ("artist", "album", "track")
# Writable registry names, not catalog column aliases (albumartist, not album_artist).
CORRECTABLE = ("artist", "albumartist")
MAX_CORRECTIONS = 50
MAX_LOCAL = 500


def _kind(params):
    kind = params.get("library_kind")
    return {"library_kind": kind} if kind in catalog.ROOT_KINDS else {}


def _note(store, kind, key):
    return store.profile_note(kind, key) if kind in NOTE_KINDS else {"note": "", "updated_ns": 0}


def _external(kind, name, artist=""):
    """Cache-only read; returns {} when nothing has been fetched yet."""
    key = metadata._cache_key(name, "") if kind == "artist" else metadata._cache_key(artist, name)
    return metadata.cached(kind, key) or {}


def _local_artist(store, name, params):
    query = {"any_artist": name, "page_size": MAX_LOCAL, "sort": "artist", **_kind(params)}
    albums = store.groups(
        "albums", {"any_artist": name, "page_size": MAX_LOCAL, "sort": "plays", **_kind(params)})["items"]
    return store.query(query)["items"], albums


def _suggestions(store, name, canonical, tracks):
    """Grey-listed artist-name corrections, one entry per file and writable field.

    Only fields that already have a value are suggested; a missing albumartist tag is
    never silently invented. Values come from the tag values the catalog recorded at
    scan time, so no file is opened here.
    """
    if not canonical or not name or canonical.casefold() == name.casefold():
        return []
    ids = [int(track["file_id"]) for track in tracks if track.get("file_id")]
    current = {}
    if ids:
        placeholders = ",".join("?" for _ in ids)
        with store.connection() as db:
            for row in db.execute(
                f"SELECT file_id, field, value FROM tag_values "
                f"WHERE field IN ('artist', 'albumartist') AND file_id IN ({placeholders})",
                ids).fetchall():
                current.setdefault(row["file_id"], {})[row["field"]] = row["value"]
    rows = []
    for track in tracks:
        values = current.get(int(track["file_id"]), {}) if track.get("file_id") else {}
        for field in CORRECTABLE:
            value = values.get(field, "")
            if value and value.casefold() != canonical.casefold():
                rows.append({
                    "field": field, "from": value, "to": canonical,
                    "path": track["path"], "relative": track.get("relative", ""),
                    "root_path": track.get("root_path", ""),
                })
            if len(rows) >= MAX_CORRECTIONS:
                return rows
    return rows


def _related(store, name, params):
    """Local co-occurrence and genre neighbours with a plain-text reason."""
    if not name:
        return []
    with store.connection() as db:
        rows = db.execute(
            "SELECT t2.artist AS artist, COUNT(*) AS shared "
            "  FROM tracks t JOIN tracks t2 ON t2.album=t.album "
            "    AND t2.artist<>t.artist AND t.album<>'' "
            " WHERE t.artist=? AND t2.artist<>'' "
            " GROUP BY t2.artist ORDER BY shared DESC, t2.artist COLLATE NOCASE LIMIT 8",
            (name,)).fetchall()
        genres = [row["genre"] for row in db.execute(
            "SELECT DISTINCT genre FROM tracks WHERE artist=? AND genre<>''", (name,)).fetchall()]
        if genres:
            placeholders = ",".join("?" for _ in genres)
            more = db.execute(
                f"SELECT artist, COUNT(*) AS shared FROM tracks "
                f"WHERE genre IN ({placeholders}) AND artist<>? AND artist<>'' "
                f"GROUP BY artist ORDER BY shared DESC, artist COLLATE NOCASE LIMIT 8",
                (*genres, name)).fetchall()
        else:
            more = []
    found = {}
    for row in rows:
        found[row["artist"]] = {"artist": row["artist"], "shared": row["shared"],
                                "reason": "Same album"}
    for row in more:
        found.setdefault(row["artist"], {"artist": row["artist"], "shared": row["shared"],
                                         "reason": "Same genre"})
    return sorted(found.values(), key=lambda item: (-item["shared"], item["artist"].casefold()))[:12]


def artist_profile(name, params=None):
    """Artist page: local library facts plus cached external provenance."""
    params = params or {}
    store = catalog.Catalog()
    tracks, albums = _local_artist(store, name, params)
    external = _external("artist", name)
    facts = external.get("facts", {})
    discography = external.get("discography") or []
    by_name = {str(item.get("name", "")).casefold(): item for item in albums}
    discography = [dict(item) for item in discography]
    missing = []
    for item in discography:
        local = by_name.get(str(item.get("title", "")).casefold())
        item["in_library"] = bool(local)
        item["library_artist"] = (local or {}).get("artist", "")
        if not item["in_library"]:
            missing.append(item)
    top = store.query({"any_artist": name, "page_size": 10, "sort": "plays",
                       **_kind(params)})["items"]
    return {
        "kind": "artist", "name": name,
        "canonical_name": facts.get("name") or name,
        "facts": facts, "sources": external.get("sources", []),
        "images": external.get("images", []), "bio": facts.get("bio", ""),
        "discography": discography,
        "missing_releases": missing,
        "albums": albums,
        "top_tracks": top,
        "related_artists": _related(store, name, params),
        "corrections": _suggestions(store, name, facts.get("name"), tracks),
        "note": _note(store, "artist", name),
        "cached": bool(external),
    }


def album_profile(artist, album, params=None):
    """Album page: release facts, local tracklist, health and image provenance."""
    params = params or {}
    store = catalog.Catalog()
    detail = store.album_detail(artist, album, {"page_size": MAX_LOCAL, **_kind(params)})
    tracks = store.query({"any_artist": artist, "album": album, "page_size": MAX_LOCAL,
                          **_kind(params)})["items"]
    external = _external("album", album, artist)
    facts = external.get("facts", {})
    credit = next((str(row.get("album_artist") or "") for row in tracks
                   if row.get("album_artist")), artist)
    compilation = credit.casefold() in ("various artists", "various", "compilation")
    health = {
        "missing_genre": sum(1 for track in tracks if not track.get("genre")),
        "missing_date": sum(1 for track in tracks if not track.get("year")),
        "missing_cover": sum(1 for track in tracks if not track.get("has_cover")),
        "missing_lyrics": sum(1 for track in tracks if not track.get("has_lyrics")),
    }
    return {
        "kind": "album", "name": album, "artist": artist,
        "album_artist": credit, "compilation": compilation,
        "facts": facts, "sources": external.get("sources", []),
        "images": external.get("images", []),
        "tracks": detail["tracks"],
        "shared": detail["shared"],
        "local_tracks": tracks,
        "health": health,
        "note": _note(store, "album", f"{artist}\x1f{album}"),
        "cached": bool(external),
    }


def track_profile(path, params=None):
    """Track page: all local copies, taste signals, notes and cache-only context."""
    params = params or {}
    store = catalog.Catalog()
    track = store.track_by_path(path)
    if not track:
        return None
    with store.connection() as db:
        rows = db.execute(
            "SELECT f.id AS file_id, f.path, r.path AS root_path, t.title, t.artist, "
            "       t.album, t.album_artist, t.year, t.duration_ms, t.genre, t.track_no, "
            "       t.play_count, t.rating, t.liked, t.has_cover, t.has_lyrics "
            "  FROM tracks t JOIN files f ON f.id=t.file_id "
            "  JOIN roots r ON r.id=f.root_id "
            " WHERE t.title=? AND t.artist=? AND f.missing=0 "
            " ORDER BY t.play_count DESC, f.path COLLATE NOCASE LIMIT 20",
            (track.get("title") or "", track.get("artist") or "")).fetchall()
    copies = [store._item_from_row(row) for row in rows]
    similar = []
    if track.get("genre"):
        similar = [item for item in store.query({"genre": track["genre"], "page_size": 16,
                                                 "sort": "plays", **_kind(params)})["items"]
                   if item["path"] != track["path"]][:10]
    return {
        "kind": "track", "name": track.get("title") or track.get("relative", ""),
        "track": track, "copies": copies, "similar": similar,
        "note": _note(store, "track", track["path"]),
    }
