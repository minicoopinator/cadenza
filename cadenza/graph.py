"""Local knowledge graph and deterministic path finding for the Music Map.

Local catalog facts and playlists are the default edge sources. External
relationships are only read from the local metadata cache; refreshing them is a
separate, explicit, attributed network action. Nothing here writes tags, and
hidden edges are never considered by degree counts or path search.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import math
import os
import time
from collections import Counter, defaultdict
from urllib.parse import urlencode

from . import catalog, metadata, playlists

MODES = ("library", "known", "mixed")
MODE_LABELS = {"library": "Only my library", "known": "Known music graph", "mixed": "Mixed"}
LOCAL_SOURCES = ("local library", "local playlist", "user")
EXTERNAL_SOURCES = ("MusicBrainz", "Wikidata")
USER_RELATIONS = ("performed_by", "contains_track", "collaborated_with", "influenced_by",
                  "similar_to", "same_genre", "playlist_cooccurrence", "local_library_neighbor",
                  "member_of", "covered_by", "remix_of", "sampled_by", "same_label", "same_scene")
MAX_DEPTH = 8
MAX_PATHS = 5
MAX_NEIGHBORS = 40
MAX_EXPANSIONS = 30000


class GraphError(Exception):
    """Invalid graph input; the RPC layer maps this to ``bad``."""


def _compact(*parts):
    text = "\x1f".join(str(part or "").strip() for part in parts).casefold()
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]


def artist_id(name):
    return "artist:" + _compact(name)


def album_id(artist, album):
    return "album:" + _compact(artist, album)


def genre_id(name):
    return "genre:" + _compact(name)


def file_id(file_id_value):
    return "file:" + str(int(file_id_value))


def _node(node_id, kind, name, detail="", path="", root_path="", local_track_count=0,
          mbid="", wikidata_qid="", disliked=0):
    return {"id": node_id, "kind": kind, "name": str(name or "")[:200],
            "detail": str(detail or "")[:200], "path": path, "root_path": root_path,
            "local_track_count": int(local_track_count or 0), "mbid": mbid,
            "wikidata_qid": wikidata_qid, "disliked": int(bool(disliked))}


def _relation_name(raw):
    text = str(raw or "").casefold()
    if "influenc" in text:
        return "influenced_by"
    if "collab" in text or "member" in text or "band" in text or "lineup" in text:
        return "collaborated_with"
    if "sampl" in text:
        return "sampled_by"
    if "cover" in text:
        return "covered_by"
    if "remix" in text:
        return "remix_of"
    if "label" in text:
        return "same_label"
    if "scene" in text or "genre" in text:
        return "same_scene"
    return "similar_to"


def _bounded_pairs(groups, limit=8):
    """Yield (left, right, shared) pairs without ever building a huge clique."""
    for members in groups:
        if len(members) < 2:
            continue
        selected = sorted(members, key=lambda item: (-item[1], str(item[0])))
        if len(selected) > 40:
            selected = selected[:40]
        for index, (left, weight_a) in enumerate(selected):
            for right, weight_b in selected[index + 1:]:
                yield left, right, min(weight_a, weight_b)


def rebuild(store=None, emit=None, external=True):
    """Rebuild all non-user edges from local facts and the cached metadata."""
    store = store or catalog.Catalog()
    emit and emit("Reading the local catalog")
    with store.connection() as db:
        rows = db.execute("""
            SELECT f.id AS file_id, f.path, r.path AS root_path, t.artist, t.album_artist,
                   t.album, t.genre, t.title, t.year, t.liked
              FROM tracks t JOIN files f ON f.id=t.file_id JOIN roots r ON r.id=f.root_id
             WHERE f.missing=0
        """).fetchall()
        flags = {(row["from_id"], row["to_id"], row["relation"], row["source"]):
                 (row["user_hidden"], row["user_confirmed"])
                 for row in db.execute("SELECT from_id, to_id, relation, source, user_hidden, "
                                       "user_confirmed FROM graph_edges WHERE user_hidden=1 "
                                       "OR user_confirmed=1").fetchall()}
    nodes = {}
    edges = {}
    album_artists = defaultdict(set)
    genre_artists = defaultdict(set)
    artist_tracks = Counter()
    playlist_artists = defaultdict(list)

    def add_node(node):
        key = node["id"]
        if key in nodes:
            nodes[key]["local_track_count"] += node["local_track_count"]
            nodes[key]["disliked"] = node["disliked"] or nodes[key]["disliked"]
            return
        nodes[key] = node

    def add_edge(left, right, relation, source, weight=1.0, confidence=1.0, evidence="",
                 source_url="", license="", attribution="", fetched_ns=0):
        if not left or not right or left == right:
            return
        key = (left, right, relation, source)
        existing = edges.get(key)
        if existing:
            existing["weight"] = min(1.0, existing["weight"] + min(0.2, weight * 0.2))
            if evidence and evidence not in existing["evidence"]:
                existing["evidence"] = (existing["evidence"] + "; " + evidence)[:400]
            return
        hidden, confirmed = flags.get(key, (0, 0))
        edges[key] = {"from_id": left, "to_id": right, "relation": relation,
                      "weight": round(max(0.05, min(1.0, weight)), 3),
                      "confidence": round(max(0.0, min(1.0, confidence)), 3),
                      "source": source, "source_url": source_url, "evidence": evidence[:400],
                      "license": license, "attribution": attribution,
                      "fetched_ns": int(fetched_ns or 0),
                      "user_hidden": int(hidden), "user_confirmed": int(confirmed)}

    for row in rows:
        path = row["path"]
        name = row["artist"] or row["album_artist"] or ""
        album = row["album"] or ""
        genre = row["genre"] or ""
        title = row["title"] or os.path.basename(path)
        fid = file_id(row["file_id"])
        disliked = 1 if row["liked"] == 0 else 0
        add_node(_node(fid, "file", title, name, path=path, root_path=row["root_path"],
                       local_track_count=1, disliked=disliked))
        aid = artist_id(name) if name else ""
        if aid:
            add_node(_node(aid, "artist", name, local_track_count=1))
            artist_tracks[aid] += 1
            add_edge(fid, aid, "performed_by", "local library",
                     evidence=f"Tag artist on {os.path.basename(path)}")
        abid = album_id(name, album) if album else ""
        if abid:
            add_node(_node(abid, "album", album, name, local_track_count=1))
            add_edge(abid, fid, "contains_track", "local library",
                     evidence=f"Local file {os.path.basename(path)}")
            if aid:
                add_edge(abid, aid, "performed_by", "local library",
                         evidence=f"Album credited to {name}")
                album_artists[abid].add(aid)
        gid = genre_id(genre) if genre else ""
        if gid:
            add_node(_node(gid, "genre", genre))
            if aid:
                add_edge(aid, gid, "same_genre", "local library", 0.6,
                         evidence=f"Tagged genre {genre}")
                genre_artists[genre].add(aid)
            if abid:
                add_edge(abid, gid, "same_genre", "local library", 0.5,
                         evidence=f"Album genre {genre}")

    emit and emit(f"Local tracks indexed: {len(rows)}")

    # Local neighbours: artists who share an album or a genre, bounded per group.
    album_lists = [[(aid, 1) for aid in artists] for artists in album_artists.values()]
    for left, right, shared in _bounded_pairs(album_lists, limit=8):
        add_edge(left, right, "local_library_neighbor", "local library",
                 min(1.0, shared * 0.25), evidence=f"{shared} shared album(s)")
    genre_lists = [[(aid, artist_tracks[aid]) for aid in artists]
                   for artists in genre_artists.values()]
    for left, right, _ in _bounded_pairs(genre_lists, limit=6):
        if not edges.get((left, right, "local_library_neighbor", "local library")):
            add_edge(left, right, "local_library_neighbor", "local library", 0.45,
                     evidence="Same local genre")

    # Playlist co-occurrence, reading only the portable .m3u8 files.
    path_to_artist = {row["path"]: (row["artist"] or row["album_artist"] or "")
                      for row in rows}
    with store.connection() as db:
        root_paths = [row["path"] for row in db.execute("SELECT path FROM roots WHERE enabled=1")]
    for root_path in root_paths:
        try:
            found = playlists.list_playlists(root_path, path_to_artist.keys())
        except OSError:
            continue
        for playlist in found:
            playing = []
            for path in playlist.tracks:
                artist = path_to_artist.get(path, "")
                if artist:
                    aid = artist_id(artist)
                    if aid not in playing:
                        playing.append(aid)
            for left, right, _ in _bounded_pairs([[(aid, 1) for aid in playing]], limit=10):
                add_edge(left, right, "playlist_cooccurrence", "local playlist", 0.8,
                         evidence=f"Together on {playlist.name}")

    if external:
        emit and emit("Reading cached external relationships")
        _external_edges(store, artist_id, add_node, add_edge)

    emit and emit(f"Saving {len(nodes)} nodes and {len(edges)} edges")
    now = time.time_ns()
    with store.connection() as db:
        db.execute("DELETE FROM graph_edges WHERE source != 'user'")
        db.executemany(
            "INSERT INTO graph_nodes(id, kind, name, detail, path, root_path, "
            "local_track_count, mbid, wikidata_qid, disliked, degree, centrality, updated_ns) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,0,0,?) "
            "ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, name=excluded.name, "
            "detail=excluded.detail, path=excluded.path, root_path=excluded.root_path, "
            "local_track_count=excluded.local_track_count, mbid=excluded.mbid, "
            "wikidata_qid=excluded.wikidata_qid, disliked=excluded.disliked, "
            "updated_ns=excluded.updated_ns",
            [(node["id"], node["kind"], node["name"], node["detail"], node["path"],
              node["root_path"], node["local_track_count"], node["mbid"],
              node["wikidata_qid"], node["disliked"], now) for node in nodes.values()])
        db.executemany(
            "INSERT INTO graph_edges(from_id, to_id, relation, weight, confidence, source, "
            "source_url, evidence, license, attribution, fetched_ns, user_confirmed, user_hidden) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(from_id, to_id, relation, source) DO UPDATE SET "
            "weight=excluded.weight, confidence=excluded.confidence, "
            "source_url=excluded.source_url, evidence=excluded.evidence, "
            "license=excluded.license, attribution=excluded.attribution, "
            "fetched_ns=excluded.fetched_ns",
            [(edge["from_id"], edge["to_id"], edge["relation"], edge["weight"],
              edge["confidence"], edge["source"], edge["source_url"], edge["evidence"],
              edge["license"], edge["attribution"], edge["fetched_ns"],
              edge["user_confirmed"], edge["user_hidden"]) for edge in edges.values()])
        # Old nodes from deleted/moved files otherwise survive in search results
        # and summary counts even though no edge can reach them.
        db.execute("DELETE FROM graph_nodes WHERE id NOT IN "
                   "(SELECT from_id FROM graph_edges UNION SELECT to_id FROM graph_edges)")
        db.execute("""
            UPDATE graph_nodes SET degree = (
                SELECT COUNT(DISTINCT CASE WHEN graph_edges.from_id=graph_nodes.id
                                          THEN graph_edges.to_id ELSE graph_edges.from_id END)
                  FROM graph_edges
                 WHERE (graph_edges.from_id=graph_nodes.id OR graph_edges.to_id=graph_nodes.id)
                   AND graph_edges.user_hidden=0), updated_ns=?
        """, (now,))
        db.execute("""
            UPDATE graph_nodes SET centrality = ROUND(MIN(1.0,
                COALESCE((SELECT MAX(graph_edges.weight) FROM graph_edges
                           WHERE graph_edges.from_id=graph_nodes.id
                              OR graph_edges.to_id=graph_nodes.id), 0)), 3)
        """)
        stored_nodes = db.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0]
        db.commit()
    return {"nodes": stored_nodes, "edges": len(edges)}


def _external_edges(store, artist_node, add_node, add_edge):
    with store.connection() as db:
        rows = db.execute("""
            SELECT f.entity_key, f.fact, f.value, f.source_url, f.fetched_ns,
                   f.license, f.attribution, s.name AS source
              FROM metadata_facts f JOIN metadata_sources s ON s.id=f.source_id
             WHERE f.entity_type='artist'
               AND f.fact IN ('graph_mb_relations', 'graph_wikidata_influences')
        """).fetchall()
    for row in rows:
        try:
            items = json.loads(row["value"] or "[]")
        except (TypeError, ValueError):
            continue
        if not isinstance(items, list):
            continue
        from_id = artist_id_from_key(row["entity_key"])
        if not from_id:
            continue
        for item in items[:40]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            target = artist_node(name)
            add_node(_node(target, "artist", name, mbid=str(item.get("mbid") or ""),
                           wikidata_qid=str(item.get("qid") or "")))
            left, right = from_id, target
            if str(item.get("direction") or "").casefold() == "backward":
                left, right = right, left
            add_edge(left, right, _relation_name(item.get("type")), row["source"], 0.75,
                     0.9, evidence=str(item.get("evidence") or item.get("type") or "")[:200],
                     source_url=row["source_url"], license=row["license"],
                     attribution=row["attribution"], fetched_ns=row["fetched_ns"])


def artist_id_from_key(entity_key):
    """Convert the profile cache key back to a graph artist node id."""
    name = str(entity_key or "").split("\x1f", 1)[0]
    return artist_id(name) if name.strip() else ""


def search(store=None, q="", kind=None, limit=20):
    """Small local node lookup for the canvas search and link dialogs."""
    store = store or catalog.Catalog()
    needle = str(q or "").strip()
    sql = "SELECT * FROM graph_nodes WHERE 1=1"
    values = []
    if needle:
        sql += " AND (name LIKE ? OR detail LIKE ?)"
        values.extend([f"%{needle}%", f"%{needle}%"])
    if kind in ("artist", "album", "file", "genre"):
        sql += " AND kind=?"
        values.append(kind)
    sql += (" ORDER BY CASE kind WHEN 'artist' THEN 0 WHEN 'album' THEN 1 "
            "WHEN 'genre' THEN 2 ELSE 3 END, local_track_count DESC, name COLLATE NOCASE LIMIT ?")
    values.append(max(1, min(100, int(limit or 20))))
    with store.connection() as db:
        return [dict(row) for row in db.execute(sql, values)]


def summary(store=None):
    store = store or catalog.Catalog()
    with store.connection() as db:
        nodes = db.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0]
        edges = db.execute("SELECT COUNT(*) FROM graph_edges WHERE user_hidden=0").fetchone()[0]
        hidden = db.execute("SELECT COUNT(*) FROM graph_edges WHERE user_hidden=1").fetchone()[0]
        sources = [dict(row) for row in db.execute(
            "SELECT source, COUNT(*) AS count FROM graph_edges WHERE user_hidden=0 "
            "GROUP BY source ORDER BY count DESC, source")]
        kinds = [dict(row) for row in db.execute(
            "SELECT kind, COUNT(*) AS count FROM graph_nodes GROUP BY kind "
            "ORDER BY count DESC, kind")]
    # Header counts must describe data the canvas can actually traverse: hidden
    # edges and orphan nodes are stored but deliberately not shown.
    graph = adjacency(store)
    edge_ids = {edge["id"] for links in graph.values() for _, edge in links}
    visible_nodes = set(graph)
    for links in graph.values():
        visible_nodes.update(target for target, _ in links)
    return {"nodes": nodes, "edges": edges, "hidden": hidden, "sources": sources,
            "kinds": kinds, "visible_nodes": len(visible_nodes),
            "visible_edges": len(edge_ids)}


def resolve(store, value, kind=None):
    """Resolve a node id or a human name to a graph node."""
    text = str(value or "").strip()
    if not text:
        raise GraphError("choose a node first")
    with store.connection() as db:
        if ":" in text and text.split(":", 1)[0] in ("artist", "album", "file", "genre"):
            row = db.execute("SELECT * FROM graph_nodes WHERE id=?", (text,)).fetchone()
            if row:
                return dict(row)
        rows = db.execute("SELECT * FROM graph_nodes WHERE name=? COLLATE NOCASE ORDER BY "
                          "CASE kind WHEN 'artist' THEN 0 WHEN 'album' THEN 1 ELSE 2 END, id LIMIT 20",
                          (text,)).fetchall()
        if kind:
            preferred = [row for row in rows if row["kind"] == kind]
            rows = preferred or rows
        if rows:
            return dict(rows[0])
        # A library artist can exist before the graph has been built.
        found = store.query({"artist": text, "page_size": 1})["items"]
        if found:
            return _node(artist_id(text), "artist", text, local_track_count=1)
    raise GraphError(f"node not in the graph: {text}")


def _allowed(source, mode):
    if mode == "library":
        return source in LOCAL_SOURCES
    if mode == "known":
        return source in EXTERNAL_SOURCES
    return True


def adjacency(store, mode="mixed", exclude_disliked=False):
    if mode not in MODES:
        raise GraphError(f"unknown path mode: {mode}")
    with store.connection() as db:
        rows = db.execute("""
            SELECT e.id, e.from_id, e.to_id, e.relation, e.weight, e.confidence, e.source,
                   e.source_url, e.evidence, e.license, e.attribution, e.fetched_ns,
                   e.user_confirmed, n.kind AS from_kind, n.disliked AS from_disliked,
                   m.kind AS to_kind, m.disliked AS to_disliked
              FROM graph_edges e
              JOIN graph_nodes n ON n.id=e.from_id
              JOIN graph_nodes m ON m.id=e.to_id
             WHERE e.user_hidden=0
        """).fetchall()
    graph = defaultdict(list)
    for row in rows:
        if not _allowed(row["source"], mode):
            continue
        left, right = dict(row), dict(row)
        right["from_id"], right["to_id"] = row["to_id"], row["from_id"]
        right["from_kind"], right["to_kind"] = row["to_kind"], row["from_kind"]
        right["from_disliked"], right["to_disliked"] = row["to_disliked"], row["from_disliked"]
        for edge in (left, right):
            if exclude_disliked and edge["from_disliked"]:
                continue
            if exclude_disliked and edge["to_disliked"]:
                continue
            graph[edge["from_id"]].append((edge["to_id"], edge))
    return graph


def neighbors(store, node, depth=1, mode="mixed", limit=MAX_NEIGHBORS):
    start = resolve(store, node)["id"]
    depth = max(1, min(MAX_DEPTH, int(depth or 1)))
    graph = adjacency(store, mode)
    found = {start: 0}
    frontier = [start]
    edges = []
    for level in range(depth):
        nxt = []
        for current in frontier:
            for target, edge in sorted(graph.get(current, []), key=lambda item: item[0]):
                if edge["id"] not in {item["id"] for item in edges}:
                    edges.append(edge)
                if target not in found:
                    found[target] = level + 1
                    nxt.append(target)
        frontier = sorted(nxt)
        if not frontier:
            break
    with store.connection() as db:
        placeholders = ",".join("?" for _ in found)
        nodes = [dict(row) for row in db.execute(
            f"SELECT * FROM graph_nodes WHERE id IN ({placeholders}) ORDER BY id", list(found))]
    nodes.sort(key=lambda item: (item["id"] != start, item["id"]))
    for item in nodes:
        item["hops"] = found[item["id"]]
    visible = nodes[:max(1, min(200, int(limit or MAX_NEIGHBORS)))]
    visible_ids = {item["id"] for item in visible}
    linked_edges = [edge for edge in edges
                    if edge["from_id"] in visible_ids and edge["to_id"] in visible_ids]
    if len(linked_edges) > 250:
        # A plain slice can leave later visible nodes unattached on the canvas.
        by_node = defaultdict(list)
        for edge in linked_edges:
            by_node[edge["from_id"]].append(edge)
            by_node[edge["to_id"]].append(edge)
        chosen, seen = [], set()
        for item in visible:
            for edge in by_node.get(item["id"], []):
                if edge["id"] not in seen:
                    chosen.append(edge)
                    seen.add(edge["id"])
                    break
        for edge in linked_edges:
            if len(chosen) >= 250:
                break
            if edge["id"] not in seen:
                chosen.append(edge)
                seen.add(edge["id"])
        linked_edges = chosen[:250]
    return {"node": start, "mode": mode, "depth": depth,
            "nodes": visible, "edges": linked_edges, "total": len(found) - 1}


def degrees(store, node, depth=3, mode="mixed"):
    start = resolve(store, node)["id"]
    depth = max(1, min(MAX_DEPTH, int(depth or 3)))
    graph = adjacency(store, mode)
    seen = {start: 0}
    frontier = [start]
    for level in range(depth):
        nxt = []
        for current in frontier:
            for target, _ in graph.get(current, []):
                if target not in seen:
                    seen[target] = level + 1
                    nxt.append(target)
        frontier = sorted(nxt)
    buckets = Counter(seen.values())
    return {"node": start, "depth": depth, "mode": mode,
            "counts": {str(level): buckets.get(level, 0) for level in range(1, depth + 1)},
            "total": len(seen) - 1}


def _cost(edge):
    weight = max(0.05, float(edge["weight"] or 0.1))
    confidence = max(0.1, float(edge["confidence"] or 0.5))
    return max(0.2, 1.0 / (weight * confidence))


def _best_path(graph, start, goal, blocked_edges=()):
    blocked = set(blocked_edges)
    best = {start: (0.0, ())}
    heap = [(0.0, (), start)]
    expansions = 0
    while heap and expansions < MAX_EXPANSIONS:
        cost, path, current = heapq.heappop(heap)
        if current == goal:
            return cost, path
        if best.get(current, (math.inf, ()))[0] < cost - 1e-9:
            continue
        expansions += 1
        for target, edge in graph.get(current, []):
            if edge["id"] in blocked or target in path:
                continue
            next_cost = cost + _cost(edge)
            next_path = path + ((current, target, edge["id"]),)
            if next_cost < best.get(target, (math.inf, ()))[0] - 1e-9:
                best[target] = (next_cost, next_path)
                heapq.heappush(heap, (next_cost, next_path, target))
    return None, ()


def paths(store, from_node, to_node, options=None):
    options = options or {}
    mode = str(options.get("mode") or "mixed")
    depth = max(1, min(MAX_DEPTH, int(options.get("max_depth") or 6)))
    limit = max(1, min(MAX_PATHS, int(options.get("limit") or 3)))
    source = resolve(store, from_node)
    target = resolve(store, to_node)
    graph = adjacency(store, mode, exclude_disliked=options.get("exclude_disliked", False))
    if source["id"] not in graph and target["id"] not in graph:
        return {"from": source, "to": target, "mode": mode, "paths": [],
                "message": "No visible edges for this mode. Rebuild the graph first."}
    result = []
    blocked = set()
    for _ in range(limit):
        cost, steps = _best_path(graph, source["id"], target["id"], blocked)
        if not steps or len(steps) > depth:
            break
        edge_ids = [step[2] for step in steps]
        blocked.update(edge_ids)
        node_ids = [source["id"]] + [step[1] for step in steps]
        with store.connection() as db:
            placeholders = ",".join("?" for _ in edge_ids)
            detail = [dict(row) for row in db.execute(
                f"SELECT * FROM graph_edges WHERE id IN ({placeholders})", edge_ids)]
            labels = []
            disliked_nodes = []
            for node_id in node_ids:
                row = db.execute("SELECT name, disliked FROM graph_nodes WHERE id=?",
                                 (node_id,)).fetchone()
                fallback = (source["name"] if node_id == source["id"]
                            else target["name"] if node_id == target["id"] else node_id)
                labels.append(row["name"] if row and row["name"] else fallback)
                disliked_nodes.append(bool(row["disliked"]) if row else False)
        by_id = {row["id"]: row for row in detail}
        ordered = [by_id[step[2]] for step in steps if step[2] in by_id]
        chips = []
        for edge in ordered:
            chips.extend([edge["relation"].replace("_", " "), edge["source"]])
        result.append({"nodes": node_ids, "labels": labels,
                       "disliked_nodes": disliked_nodes,
                       "edges": ordered, "hops": len(steps), "cost": round(cost, 3),
                       "chips": list(dict.fromkeys(chips)),
                       "sources": list(dict.fromkeys(edge["source"] for edge in ordered))})
    return {"from": source, "to": target, "mode": mode, "paths": result,
            "degrees": {"from": degrees(store, source["id"], min(depth, 3), mode)["total"],
                        "to": degrees(store, target["id"], min(depth, 3), mode)["total"]}}


def path_tracks(store, params=None):
    """Turn a visible path into an ordered, editable list of local tracks."""
    params = params or {}
    node_ids = [str(item) for item in (params.get("nodes") or []) if item]
    if not node_ids and params.get("paths"):
        first = params["paths"][0] if isinstance(params["paths"][0], dict) else {}
        node_ids = [str(item) for item in (first.get("nodes") or []) if item]
    if len(node_ids) < 2:
        raise GraphError("choose a path first")
    limit = max(1, min(60, int(params.get("limit") or 40)))
    with store.connection() as db:
        placeholders = ",".join("?" for _ in node_ids)
        nodes = {row["id"]: dict(row) for row in db.execute(
            f"SELECT * FROM graph_nodes WHERE id IN ({placeholders})", node_ids)}
    items = []
    seen = set()
    for position, node_id in enumerate(node_ids, 1):
        node = nodes.get(node_id)
        if not node or node["disliked"]:
            continue
        kind = node["kind"]
        if kind == "file":
            row = store.track(int(node["id"].split(":", 1)[1]))
            found = [row] if row else []
        elif kind == "artist":
            found = store.query({"artist": node["name"], "page_size": limit})["items"]
        elif kind == "album":
            params = {"album": node["name"], "page_size": limit}
            if node.get("detail"):
                params["artist"] = node["detail"]
            found = store.query(params)["items"]
        elif kind == "genre":
            found = store.query({"genre": node["name"], "page_size": limit})["items"]
        else:
            continue
        for row in found:
            path = row["path"]
            if path in seen:
                continue
            seen.add(path)
            items.append({"path": path, "relative": row.get("relative", ""),
                          "title": row.get("title", ""), "artist": row.get("artist", ""),
                          "album": row.get("album", ""), "year": row.get("year"),
                          "duration_ms": row.get("duration_ms"), "score": 1.0,
                          "reason": f"Path step {position}: {kind} {node['name']}",
                          "chips": [kind, f"step {position}", node["name"]]})
            if len(items) >= limit:
                return {"items": items, "total": len(items), "nodes": node_ids}
    if not items:
        raise GraphError("the selected path has no local tracks to queue")
    return {"items": items, "total": len(items), "nodes": node_ids}


def explain(store, params=None):
    params = params or {}
    node_ids = [str(item) for item in (params.get("nodes") or []) if item]
    if len(node_ids) >= 2:
        source = resolve(store, node_ids[0])["id"]
        target = resolve(store, node_ids[-1])["id"]
        graph = adjacency(store, "mixed")
        with store.connection() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT * FROM graph_edges WHERE user_hidden=0")]
        steps = []
        for left, right in zip(node_ids, node_ids[1:]):
            options = [edge for a, edge in graph.get(left, []) if a == right]
            options += [edge for edge in rows if {edge["from_id"], edge["to_id"]} == {left, right}]
            if not options:
                raise GraphError(f"no visible edge between {left} and {right}")
            best = min(options, key=_cost)
            steps.append(best)
        cost = sum(_cost(edge) for edge in steps)
        return _explanation(source, target, steps, cost)
    found = paths(store, params.get("from_node"), params.get("to_node"), params)
    if not found["paths"]:
        raise GraphError("no visible path to explain")
    return _explanation(found["from"]["id"], found["to"]["id"], found["paths"][0]["edges"],
                        found["paths"][0]["cost"])


def _explanation(source, target, edges, cost):
    steps = []
    for edge in edges:
        reason = edge["evidence"] or f"{edge['relation'].replace('_', ' ')} from {edge['source']}"
        steps.append({"from_id": edge["from_id"], "to_id": edge["to_id"],
                      "relation": edge["relation"], "source": edge["source"],
                      "source_url": edge["source_url"], "evidence": reason,
                      "license": edge["license"], "attribution": edge["attribution"],
                      "chip": edge["relation"].replace("_", " ")})
    names = list(dict.fromkeys(step["source"] for step in steps))
    return {"from": source, "to": target, "hops": len(steps), "cost": round(cost, 3),
            "summary": " → ".join(names) if names else "Local catalog",
            "steps": steps, "sources": names}


def update_edge(store, params=None):
    params = params or {}
    action = str(params.get("action") or "").casefold()
    with store.connection() as db:
        if action in ("hide", "unhide"):
            edge_id = int(params.get("edge_id") or 0)
            if not edge_id:
                raise GraphError("choose an edge to change")
            hidden = 1 if action == "hide" else 0
            db.execute("UPDATE graph_edges SET user_hidden=? WHERE id=?", (hidden, edge_id))
            db.commit()
            return {"edge_id": edge_id, "user_hidden": hidden}
        if action == "link":
            left = resolve(store, params.get("from_node"))["id"]
            right = resolve(store, params.get("to_node"))["id"]
            relation = str(params.get("relation") or "user_linked").strip().casefold().replace(" ", "_")
            if relation not in USER_RELATIONS and relation != "user_linked":
                raise GraphError(f"unsupported relation: {relation}")
            evidence = str(params.get("evidence") or "Added by you")[:300]
            db.execute("""
                INSERT INTO graph_edges(from_id, to_id, relation, weight, confidence, source,
                                        source_url, evidence, license, attribution, fetched_ns,
                                        user_confirmed, user_hidden)
                VALUES(?,?,?,1.0,1.0,'user','',?,'','user',?,1,0)
                ON CONFLICT(from_id, to_id, relation, source) DO UPDATE SET
                    evidence=excluded.evidence, user_confirmed=1, user_hidden=0
            """, (left, right, relation, evidence, time.time_ns()))
            db.commit()
            return {"from_id": left, "to_id": right, "relation": relation, "source": "user"}
    raise GraphError(f"unknown edge action: {action}")


def external_refresh(store=None, params=None, emit=None):
    """Opt-in, attributed lookup of MB relationships and Wikidata influences."""
    store = store or catalog.Catalog()
    params = params or {}
    name = str(params.get("name") or "").strip()
    node = params.get("node")
    if not name and node:
        name = resolve(store, node)["name"]
    if not name:
        raise GraphError("choose an artist to refresh")
    key = metadata._cache_key(name, "")
    emit and emit(f"Looking up relationships for {name}")
    mb_url = metadata.MB_ARTIST_API + "?" + urlencode(
        {"query": f'artist:"{name}"', "fmt": "json", "limit": 1})
    mb_relations = []
    source_url = mb_url
    try:
        raw = metadata._fetch(mb_url)
        hits = json.loads(raw.decode("utf-8", "replace")).get("artists", []) if raw else []
        artist = hits[0] if hits else {}
        source_url = f"https://musicbrainz.org/artist/{artist.get('id','')}" if artist else mb_url
        for relation in artist.get("relations", []) or []:
            target = {}
            for field in ("artist", "release-group", "work", "label"):
                value = relation.get(field)
                if isinstance(value, dict) and value.get("name"):
                    target = value
                    break
            if not target:
                continue
            mb_relations.append({"name": str(target.get("name") or ""),
                                 "mbid": str(target.get("id") or ""),
                                 "type": str(relation.get("type") or "associated with"),
                                 "direction": str(relation.get("direction") or "forward"),
                                 "evidence": str(relation.get("type") or "MusicBrainz relationship")})
    except (metadata.MetadataError, ValueError, AttributeError, TypeError, OSError):
        mb_relations = []
    wikidata = []
    qid = ""
    try:
        q_url = metadata.WIKIDATA_API + "?" + urlencode({
            "action": "wbsearchentities", "search": name, "language": "en",
            "format": "json", "limit": 1})
        q_raw = metadata._fetch(q_url)
        hits = json.loads(q_raw.decode("utf-8", "replace")).get("search", []) if q_raw else []
        qid = str(hits[0].get("id") or "") if hits else ""
        if qid:
            emit and emit("Reading cached Wikidata influence claims")
            entity_url = f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
            entity_raw = metadata._fetch(entity_url)
            entity = ((json.loads(entity_raw.decode("utf-8", "replace")).get("entities") or {}).get(qid)
                      if entity_raw else {}) or {}
            wanted = set()
            for prop in ("P737", "P1552", "P463"):  # influenced by, influences, member of
                for claim in (entity.get("claims") or {}).get(prop, []) or []:
                    value = (((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
                    if isinstance(value, dict) and value.get("id"):
                        wanted.add(str(value["id"]))
            wanted = sorted(wanted)[:20]
            if wanted:
                label_url = metadata.WIKIDATA_API + "?" + urlencode({
                    "action": "wbgetentities", "ids": "|".join(wanted), "props": "labels",
                    "languages": "en", "format": "json"})
                label_raw = metadata._fetch(label_url)
                labels = (json.loads(label_raw.decode("utf-8", "replace")).get("entities") or {}) if label_raw else {}
                for item_id in wanted:
                    label = ((labels.get(item_id) or {}).get("labels") or {}).get("en") or {}
                    target_name = str(label.get("value") or "")
                    if target_name:
                        wikidata.append({"qid": item_id, "name": target_name,
                                         "type": "influenced by", "evidence": f"Wikidata {item_id}"})
    except (metadata.MetadataError, ValueError, AttributeError, TypeError, OSError):
        wikidata = []
    fetched = time.time_ns()
    written = {}
    with store.connection() as db:
        metadata._seed(db)
        for fact_name, items, source_name, url in (
                ("graph_mb_relations", mb_relations, "MusicBrainz", source_url),
                ("graph_wikidata_influences", wikidata, "Wikidata",
                 f"https://www.wikidata.org/wiki/{qid}" if qid else "")):
            if not items:
                continue
            info = next(source for source in metadata.SOURCES if source["name"] == source_name)
            db.execute("""
                INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value,
                                           source_url, fetched_ns, license, attribution)
                VALUES('artist', ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entity_type, entity_key, source_id, fact) DO UPDATE SET
                    value=excluded.value, source_url=excluded.source_url,
                    fetched_ns=excluded.fetched_ns, license=excluded.license,
                    attribution=excluded.attribution
            """, (key, metadata._source_id(db, source_name), fact_name,
                  json.dumps(items, ensure_ascii=False), url, fetched,
                  info["license"], info["attribution"]))
            written[fact_name] = len(items)
        db.commit()
    emit and emit("Rebuilding graph edges from the cache")
    counts = rebuild(store, emit=emit)
    return {"name": name, "cached_facts": written, "graph": counts}
