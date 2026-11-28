"""Persistent, incremental music catalog.

The catalog is the centre of Cadenza.  A scan only parses files whose path, size,
timestamps or parser version changed; unchanged files are skipped entirely.  All
metadata lives in a local SQLite database with FTS5 full-text search.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import art, operations, tag_io

PARSER_VERSION = "cadenza-2"
# One-time migration marker per root: older scans stored has_cover=0 for every file.
COVER_PRESENCE_KEY = "cover_presence_v1"
DEFAULT_DB_NAME = "catalog.sqlite3"
# Commit periodically during a large scan so an interrupted run keeps its work.
SCAN_COMMIT_BATCH = 500
TASTE_FIELDS = ("favorite", "liked", "play_count", "skip_count", "last_played_ns")
ROOT_KINDS = ("music", "audiobook")
HASH_CHUNK = 96 * 1024


def quick_hash(path):
    """Bounded size-aware fingerprint used to reconcile moved/renamed files."""
    path = Path(path)
    digest = hashlib.blake2b(digest_size=16)
    size = path.stat().st_size
    digest.update(str(size).encode("ascii"))
    with path.open("rb") as handle:
        digest.update(handle.read(HASH_CHUNK))
        if size > HASH_CHUNK * 2:
            handle.seek(-HASH_CHUNK, os.SEEK_END)
            digest.update(handle.read(HASH_CHUNK))
    return digest.hexdigest()


class CatalogError(Exception):
    pass


def default_db_path():
    base = Path(os.environ.get("CADENZA_HOME", Path.home() / ".cadenza"))
    return base / DEFAULT_DB_NAME


@dataclass
class ScanResult:
    root_id: int
    parsed: int = 0
    reused: int = 0
    added: int = 0
    changed: int = 0
    missing: int = 0
    unreadable: int = 0
    covers_backfilled: int = 0
    seconds: float = 0.0

    def as_dict(self):
        return {
            "root_id": self.root_id, "parsed": self.parsed, "reused": self.reused,
            "added": self.added, "changed": self.changed, "missing": self.missing,
            "unreadable": self.unreadable, "covers_backfilled": self.covers_backfilled,
            "seconds": round(self.seconds, 3),
        }


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS roots (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_scan_ns INTEGER,
    parser_version TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'music'
);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
    path TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    ext TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    ctime_ns INTEGER NOT NULL,
    quick_hash TEXT,
    seen_ns INTEGER,
    missing INTEGER NOT NULL DEFAULT 0,
    added_ns INTEGER NOT NULL,
    modified_ns INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS files_root_missing ON files(root_id, missing);
CREATE TABLE IF NOT EXISTS tracks (
    file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    artist TEXT NOT NULL DEFAULT '',
    album_artist TEXT NOT NULL DEFAULT '',
    album TEXT NOT NULL DEFAULT '',
    genre TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL DEFAULT '',
    year INTEGER,
    track_no INTEGER,
    track_total INTEGER,
    disc_no INTEGER,
    disc_total INTEGER,
    duration_ms INTEGER,
    bitrate INTEGER,
    sample_rate INTEGER,
    channels INTEGER,
    codec TEXT NOT NULL DEFAULT '',
    rating REAL,
    favorite INTEGER NOT NULL DEFAULT 0,
    liked INTEGER,
    play_count INTEGER NOT NULL DEFAULT 0,
    skip_count INTEGER NOT NULL DEFAULT 0,
    last_played_ns INTEGER,
    has_cover INTEGER NOT NULL DEFAULT 0,
    has_lyrics INTEGER NOT NULL DEFAULT 0,
    disease_flags TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS tracks_artist ON tracks(artist);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album);
CREATE INDEX IF NOT EXISTS tracks_genre ON tracks(genre);
CREATE INDEX IF NOT EXISTS tracks_year ON tracks(year);
CREATE INDEX IF NOT EXISTS files_added ON files(added_ns);
CREATE INDEX IF NOT EXISTS tracks_plays ON tracks(play_count DESC);
CREATE INDEX IF NOT EXISTS tracks_played ON tracks(last_played_ns DESC);
CREATE INDEX IF NOT EXISTS tracks_liked ON tracks(liked);
CREATE TABLE IF NOT EXISTS tag_values (
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY(file_id, field, position)
);
CREATE INDEX IF NOT EXISTS tag_values_field ON tag_values(field, value);
CREATE TABLE IF NOT EXISTS mcp_audit (
    id INTEGER PRIMARY KEY,
    created_ns INTEGER NOT NULL,
    host TEXT NOT NULL DEFAULT '',
    tool TEXT NOT NULL,
    args_json TEXT NOT NULL DEFAULT '{}',
    result_summary TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS mcp_approvals (
    id TEXT PRIMARY KEY,
    created_ns INTEGER NOT NULL,
    host TEXT NOT NULL DEFAULT '',
    tool TEXT NOT NULL,
    args_json TEXT NOT NULL DEFAULT '{}',
    plan_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS mcp_servers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1
);
-- Cached tool registry for external MCP servers. Tools are discovered only on an
-- explicit refresh; disabled servers disappear from every list immediately.
CREATE TABLE IF NOT EXISTS mcp_tools (
    server_id INTEGER NOT NULL REFERENCES mcp_servers(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    schema_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(server_id, name)
);
-- Undo metadata for agent/MCP writes that do not use the file backup manifests.
CREATE TABLE IF NOT EXISTS agent_operations (
    id TEXT PRIMARY KEY,
    created_ns INTEGER NOT NULL,
    approval_id TEXT NOT NULL DEFAULT '',
    host TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    before_json TEXT NOT NULL DEFAULT '{}',
    after_json TEXT NOT NULL DEFAULT '{}',
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS metadata_sources (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL DEFAULT '',
    attribution TEXT NOT NULL DEFAULT '',
    terms TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS metadata_facts (
    entity_type TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES metadata_sources(id) ON DELETE CASCADE,
    fact TEXT NOT NULL,
    value TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    fetched_ns INTEGER NOT NULL,
    license TEXT NOT NULL DEFAULT '',
    attribution TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(entity_type, entity_key, source_id, fact)
);
CREATE TABLE IF NOT EXISTS metadata_images (
    id INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES metadata_sources(id) ON DELETE CASCADE,
    url TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL DEFAULT '',
    attribution TEXT NOT NULL DEFAULT '',
    fetched_ns INTEGER NOT NULL,
    UNIQUE(entity_type, entity_key, source_id, url)
);
-- Local-only profile notes. Never written to music files or external services.
CREATE TABLE IF NOT EXISTS profile_notes (
    entity_type TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    updated_ns INTEGER NOT NULL,
    PRIMARY KEY(entity_type, entity_key)
);
-- Music Map. Edges carry their source and evidence; hidden edges stay hidden.
CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    root_path TEXT NOT NULL DEFAULT '',
    local_track_count INTEGER NOT NULL DEFAULT 0,
    mbid TEXT NOT NULL DEFAULT '',
    wikidata_qid TEXT NOT NULL DEFAULT '',
    disliked INTEGER NOT NULL DEFAULT 0,
    degree INTEGER NOT NULL DEFAULT 0,
    centrality REAL NOT NULL DEFAULT 0,
    updated_ns INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS graph_edges (
    id INTEGER PRIMARY KEY,
    from_id TEXT NOT NULL,
    to_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 1,
    confidence REAL NOT NULL DEFAULT 1,
    source TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    evidence TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL DEFAULT '',
    attribution TEXT NOT NULL DEFAULT '',
    fetched_ns INTEGER NOT NULL DEFAULT 0,
    user_confirmed INTEGER NOT NULL DEFAULT 0,
    user_hidden INTEGER NOT NULL DEFAULT 0,
    UNIQUE(from_id, to_id, relation, source)
);
CREATE INDEX IF NOT EXISTS graph_edges_from ON graph_edges(from_id, relation);
CREATE INDEX IF NOT EXISTS graph_edges_to ON graph_edges(to_id, relation);
CREATE INDEX IF NOT EXISTS graph_nodes_kind ON graph_nodes(kind, name COLLATE NOCASE);
-- User-defined tag hygiene rules. The whole validated rule lives in config_json so
-- new fields do not need another migration; id/name/enabled support CRUD and sorting.
CREATE TABLE IF NOT EXISTS hygiene_rules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    config_json TEXT NOT NULL,
    updated_ns INTEGER NOT NULL
);
-- Optional metadata providers are off until the user enables them. Keys are stored
-- only as {env:NAME} placeholders and resolved from the environment at call time.
CREATE TABLE IF NOT EXISTS metadata_providers (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    config_json TEXT NOT NULL DEFAULT '{}',
    updated_ns INTEGER NOT NULL DEFAULT 0
);
"""


class Catalog:
    def __init__(self, db_path=None):
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.has_fts = False
        self._initialise()

    def _connect(self):
        connection = sqlite3.connect(str(self.db_path), timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=30000")
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            connection.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            # Another connection may be switching modes at the same moment. WAL is
            # persistent once set, so there is nothing to retry here.
            pass
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection

    @contextmanager
    def connection(self):
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    def _initialise(self):
        with self.connection() as db:
            db.executescript(SCHEMA)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(tracks)")}
            for column in TASTE_FIELDS:
                if column not in columns:
                    db.execute(f"ALTER TABLE tracks ADD COLUMN {column} "
                               + ("INTEGER" if column != "last_played_ns" else "INTEGER"))
            root_columns = {row["name"] for row in db.execute("PRAGMA table_info(roots)")}
            if "kind" not in root_columns:
                db.execute("ALTER TABLE roots ADD COLUMN kind TEXT NOT NULL DEFAULT 'music'")
            db.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('schema', '1')")
            db.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('parser_version', ?)",
                       (PARSER_VERSION,))
            try:
                db.executescript("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(
                        title, artist, album_artist, album, genre, date,
                        content='tracks', content_rowid='file_id',
                        tokenize='unicode61 remove_diacritics 2'
                    );
                    CREATE TRIGGER IF NOT EXISTS tracks_ai AFTER INSERT ON tracks BEGIN
                        INSERT INTO tracks_fts(rowid, title, artist, album_artist, album, genre, date)
                        VALUES (new.file_id, new.title, new.artist, new.album_artist,
                                new.album, new.genre, new.date);
                    END;
                    CREATE TRIGGER IF NOT EXISTS tracks_ad AFTER DELETE ON tracks BEGIN
                        INSERT INTO tracks_fts(tracks_fts, rowid, title, artist, album_artist,
                                               album, genre, date)
                        VALUES ('delete', old.file_id, old.title, old.artist, old.album_artist,
                                old.album, old.genre, old.date);
                    END;
                    CREATE TRIGGER IF NOT EXISTS tracks_au AFTER UPDATE ON tracks BEGIN
                        INSERT INTO tracks_fts(tracks_fts, rowid, title, artist, album_artist,
                                               album, genre, date)
                        VALUES ('delete', old.file_id, old.title, old.artist, old.album_artist,
                                old.album, old.genre, old.date);
                        INSERT INTO tracks_fts(rowid, title, artist, album_artist, album, genre, date)
                        VALUES (new.file_id, new.title, new.artist, new.album_artist,
                                new.album, new.genre, new.date);
                    END;
                """)
                self.has_fts = True
            except sqlite3.OperationalError:
                # A SQLite build without FTS5 still gets a usable, slower catalog.
                self.has_fts = False
            db.commit()

    # ---- roots ----------------------------------------------------------------------------

    def add_root(self, path, label=None, kind=None):
        path = Path(path).expanduser()
        try:
            path = path.resolve(strict=True)
        except OSError as error:
            raise CatalogError(f"folder is unavailable: {error}") from error
        if not path.is_dir():
            raise CatalogError(f"{path} is not a folder")
        if kind is not None and kind not in ROOT_KINDS:
            raise CatalogError(f"unknown library kind: {kind}")
        with self.connection() as db:
            existing = db.execute("SELECT id FROM roots WHERE path=?", (str(path),)).fetchone()
            if existing:
                if kind is None:
                    db.execute("UPDATE roots SET label=?, enabled=1 WHERE id=?",
                               (label or "", existing["id"]))
                else:
                    db.execute("UPDATE roots SET label=?, enabled=1, kind=? WHERE id=?",
                               (label or "", kind, existing["id"]))
                root_id = existing["id"]
            else:
                cursor = db.execute(
                    "INSERT INTO roots(path, label, enabled, parser_version, kind) "
                    "VALUES(?, ?, 1, '', ?)",
                    (str(path), label or "", kind or "music"))
                root_id = cursor.lastrowid
            db.commit()
        return self.get_root(root_id)

    def get_root(self, root_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM roots WHERE id=?", (root_id,)).fetchone()
        if row is None:
            raise CatalogError(f"unknown library root {root_id}")
        return dict(row)

    def list_roots(self):
        with self.connection() as db:
            rows = db.execute("""
                SELECT r.*,
                       (SELECT COUNT(*) FROM files f WHERE f.root_id=r.id AND f.missing=0) AS tracks,
                       (SELECT COUNT(DISTINCT t.album_artist || char(0) || t.album)
                          FROM files f JOIN tracks t ON t.file_id=f.id
                         WHERE f.root_id=r.id AND f.missing=0) AS albums
                  FROM roots r ORDER BY r.id
            """).fetchall()
        return [dict(row) for row in rows]

    def remove_root(self, root_id):
        with self.connection() as db:
            cursor = db.execute("DELETE FROM roots WHERE id=?", (root_id,))
            db.commit()
            if not cursor.rowcount:
                raise CatalogError(f"unknown library root {root_id}")
        return {"removed": root_id}

    def set_root_enabled(self, root_id, enabled):
        with self.connection() as db:
            cursor = db.execute("UPDATE roots SET enabled=? WHERE id=?", (int(bool(enabled)), root_id))
            db.commit()
            if not cursor.rowcount:
                raise CatalogError(f"unknown library root {root_id}")
        return self.get_root(root_id)

    def set_root_kind(self, root_id, kind):
        if kind not in ROOT_KINDS:
            raise CatalogError(f"unknown library kind: {kind}")
        with self.connection() as db:
            cursor = db.execute("UPDATE roots SET kind=? WHERE id=?", (kind, root_id))
            db.commit()
            if not cursor.rowcount:
                raise CatalogError(f"unknown library root {root_id}")
        return self.get_root(root_id)

    # ---- scanning --------------------------------------------------------------------------

    def _root_for_path(self, path):
        text = str(Path(path).resolve())
        with self.connection() as db:
            rows = db.execute("SELECT id, path FROM roots WHERE enabled=1").fetchall()
        matches = [row for row in rows
                   if text == row["path"] or text.startswith(row["path"] + os.sep)]
        if not matches:
            raise CatalogError(f"{text} is not inside a library root")
        return max(matches, key=lambda row: len(row["path"]))

    def _upsert_file(self, db, root_id, path, info, now):
        stat = path.stat()
        row = db.execute("SELECT id, size, mtime_ns, ctime_ns FROM files WHERE path=?",
                         (str(path),)).fetchone()
        same = bool(row and row["size"] == stat.st_size
                    and row["mtime_ns"] == stat.st_mtime_ns
                    and row["ctime_ns"] == stat.st_ctime_ns)
        db.execute("""
            INSERT INTO files(root_id, path, filename, ext, size, mtime_ns, ctime_ns,
                              seen_ns, missing, added_ns, modified_ns)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                root_id=excluded.root_id, size=excluded.size,
                mtime_ns=excluded.mtime_ns, ctime_ns=excluded.ctime_ns,
                seen_ns=excluded.seen_ns, missing=0, modified_ns=excluded.modified_ns
        """, (root_id, str(path), path.name, path.suffix.lower(), stat.st_size,
              stat.st_mtime_ns, stat.st_ctime_ns, now, now, now))
        # SQLite's lastrowid is not reliable after ON CONFLICT DO UPDATE; it can
        # point at an unrelated row inserted earlier in this connection.
        file_id = db.execute("SELECT id FROM files WHERE path=?", (str(path),)).fetchone()["id"]
        db.execute("DELETE FROM tag_values WHERE file_id=?", (file_id,))
        db.executemany(
            "INSERT INTO tag_values(file_id, field, value, position) VALUES(?, ?, ?, ?)",
            [(file_id, field, value, position)
             for field, position, value in tag_io.iter_tag_values(info["tags"])])
        info = {key: value for key, value in info.items()
                if key not in ("tags", "_relative")}
        columns = list(info)
        # Re-reading a file must not erase listening history or taste signals.
        updates = [c for c in columns if c not in TASTE_FIELDS]
        db.execute(
            "INSERT INTO tracks(file_id, {cols}) VALUES(?, {marks}) "
            "ON CONFLICT(file_id) DO UPDATE SET {updates}".format(
                cols=", ".join(columns),
                marks=", ".join("?" for _ in columns),
                updates=", ".join(f"{c}=excluded.{c}" for c in updates)),
            (file_id, *[info[c] for c in columns]))
        return file_id, same

    def _scan_one_root(self, db, root, progress):
        started = time.monotonic()
        now = time.time_ns()
        result = ScanResult(root["id"])
        root_path = Path(root["path"])
        existing = {row["path"]: row for row in db.execute(
            "SELECT id, path, size, mtime_ns, ctime_ns, missing FROM files WHERE root_id=?",
            (root["id"],)).fetchall()}
        marker = f"{COVER_PRESENCE_KEY}:{root['id']}"
        backfill_covers = db.execute(
            "SELECT 1 FROM meta WHERE key=?", (marker,)).fetchone() is None
        seen = set()
        parsed = 0
        for path in tag_io.visible_files(root_path):
            seen.add(str(path))
            parsed += 1
            if (parsed - 1) % SCAN_COMMIT_BATCH == 0:
                # Commit the previous batch before reading the next file. A 47k-file
                # library takes long enough that losing all work on interruption is
                # unacceptable; incremental scans reuse these rows.
                db.commit()
            if progress and parsed % 500 == 0:
                progress(f"Checked {parsed:,} files in {root_path.name}…")
            row = existing.get(str(path))
            try:
                stat = path.stat()
            except OSError:
                continue
            if (row and row["size"] == stat.st_size and row["mtime_ns"] == stat.st_mtime_ns
                    and row["ctime_ns"] == stat.st_ctime_ns
                    and root["parser_version"] == PARSER_VERSION
                    and db.execute("SELECT 1 FROM tracks WHERE file_id=?", (row["id"],)).fetchone()):
                result.reused += 1
                if backfill_covers:
                    stale = db.execute(
                        "SELECT 1 FROM tracks WHERE file_id=? AND has_cover=0",
                        (row["id"],)).fetchone()
                    if stale and art.has_cover(path):
                        db.execute("UPDATE tracks SET has_cover=1 WHERE file_id=?", (row["id"],))
                        result.covers_backfilled += 1
                continue
            try:
                info = tag_io.read_track_info(path, root=root_path)
            except (tag_io.TagReadError, OSError):
                result.unreadable += 1
                db.execute("""
                    INSERT INTO files(root_id, path, filename, ext, size, mtime_ns, ctime_ns,
                                      seen_ns, missing, added_ns, modified_ns)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET seen_ns=excluded.seen_ns, missing=0,
                        size=excluded.size, mtime_ns=excluded.mtime_ns,
                        ctime_ns=excluded.ctime_ns, modified_ns=excluded.modified_ns
                """, (root["id"], str(path), path.name, path.suffix.lower(), stat.st_size,
                      stat.st_mtime_ns, stat.st_ctime_ns, now, now, now))
                continue
            _file_id, same = self._upsert_file(db, root["id"], path, info, now)
            result.parsed += 1
            if same and row:
                result.changed += 1
            else:
                result.added += 1
        missing = [path for path, row in existing.items()
                   if row["missing"] == 0 and path not in seen]
        if missing:
            missing_set = set(missing)
            db.executemany("UPDATE files SET missing=1 WHERE id=?",
                           [(row["id"],) for path, row in existing.items() if path in missing_set])
            result.missing = len(missing)
        if backfill_covers:
            db.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (marker, str(now)))
        db.execute("UPDATE roots SET last_scan_ns=?, parser_version=? WHERE id=?",
                   (now, PARSER_VERSION, root["id"]))
        result.seconds = time.monotonic() - started
        return result

    def scan(self, root_id=None, path=None, progress=None):
        """Scan one root, or every enabled root.  Only changed files are parsed."""
        with self.connection() as db:
            if root_id is not None:
                row = db.execute("SELECT * FROM roots WHERE id=?", (root_id,)).fetchone()
                if row is None:
                    raise CatalogError(f"unknown library root {root_id}")
                roots = [dict(row)]
            elif path is not None:
                wanted = Path(path).expanduser().resolve()
                row = db.execute("SELECT * FROM roots WHERE path=?", (str(wanted),)).fetchone()
                if row is None:
                    raise CatalogError(f"{wanted} is not a library root")
                roots = [dict(row)]
            else:
                roots = [dict(row) for row in db.execute(
                    "SELECT * FROM roots WHERE enabled=1 ORDER BY id").fetchall()]
            if not roots:
                raise CatalogError("no library roots configured")
            results = []
            for root in roots:
                if progress:
                    progress(f"Scanning {root['path']}…")
                results.append(self._scan_one_root(db, root, progress))
                db.commit()
        return {"roots": [result.as_dict() for result in results],
                "parsed": sum(r.parsed for r in results),
                "reused": sum(r.reused for r in results),
                "added": sum(r.added for r in results),
                "changed": sum(r.changed for r in results),
                "missing": sum(r.missing for r in results),
                "unreadable": sum(r.unreadable for r in results),
                "covers_backfilled": sum(r.covers_backfilled for r in results),
                "seconds": round(sum(r.seconds for r in results), 3)}

    def rename_paths(self, pairs):
        """Update catalog rows in place after a rename, keeping file_id and taste.

        Re-indexing alone would insert a new row at the new path and mark the old
        one missing, losing likes, play counts and graph identity. Staging every
        old path through a unique temporary name also makes a swap safe.
        """
        pairs = [(Path(old).resolve(), Path(new).resolve()) for old, new in (pairs or [])]
        if not pairs:
            return {"renamed": 0}
        staged = []
        with self.connection() as db:
            now = time.time_ns()
            roots = db.execute("SELECT id, path FROM roots WHERE enabled=1").fetchall()
            for old, new in pairs:
                row = db.execute("SELECT id FROM files WHERE path=?", (str(old),)).fetchone()
                if row is None:
                    continue
                temporary = str(old.with_name(
                    f".cadenza-rename-{uuid.uuid4().hex[:8]}{old.suffix}"))
                db.execute("UPDATE files SET path=? WHERE id=?", (temporary, row["id"]))
                staged.append((row["id"], temporary, new, old))
            for file_id, _temporary, new, _old in staged:
                root = next((item for item in roots
                             if str(new) == item["path"]
                             or str(new).startswith(item["path"] + os.sep)), None)
                if root is None:
                    raise CatalogError(f"{new} is not inside a library root")
                collision = db.execute("SELECT id, missing FROM files WHERE path=?",
                                       (str(new),)).fetchone()
                if collision and collision["id"] != file_id:
                    if not collision["missing"]:
                        raise CatalogError(f"a catalog row already exists for {new}")
                    # The file at this path did not exist before the rename; the
                    # old row is a stale 'missing' entry from an earlier move.
                    db.execute("DELETE FROM files WHERE id=?", (collision["id"],))
                stat = new.stat()
                db.execute("""
                    UPDATE files SET path=?, filename=?, ext=?, size=?, mtime_ns=?,
                    ctime_ns=?, seen_ns=?, missing=0, quick_hash=?, modified_ns=?
                    WHERE id=?
                """, (str(new), new.name, new.suffix.lower(), stat.st_size,
                      stat.st_mtime_ns, stat.st_ctime_ns, now, quick_hash(new), now, file_id))
                try:
                    info = tag_io.read_track_info(new, root=root["path"])
                    self._upsert_file(db, root["id"], new, info, now)
                except Exception:
                    # The path is reconciled; stale tag values are preferable to
                    # losing listening history for an unreadable file.
                    pass
            db.commit()
        return {"renamed": len(staged)}

    def refresh_paths(self, paths):
        """Re-index specific files after an edit; used by the tag engine."""
        if not paths:
            return {"refreshed": 0}
        refreshed = 0
        with self.connection() as db:
            now = time.time_ns()
            for raw in paths:
                path = Path(raw)
                if not path.is_absolute():
                    path = Path.cwd() / path
                path = path.resolve()
                if not path.is_file():
                    row = db.execute("SELECT id FROM files WHERE path=?", (str(path),)).fetchone()
                    if row:
                        db.execute("UPDATE files SET missing=1 WHERE id=?", (row["id"],))
                    continue
                try:
                    root = self._root_for_path(path)
                except CatalogError:
                    continue
                info = tag_io.read_track_info(path, root=Path(root["path"]))
                self._upsert_file(db, root["id"], path, info, now)
                refreshed += 1
            db.commit()
        return {"refreshed": refreshed}

    def feedback(self, path, played=False, skipped=False, liked=None, favorite=None,
                 clear_liked=False):
        """Record a play, skip or taste signal for one catalogued track."""
        absolute = str(Path(path).expanduser().resolve())
        with self.connection() as db:
            row = db.execute("SELECT id FROM files WHERE path=?", (absolute,)).fetchone()
            if row is None:
                raise CatalogError(f"track is not in the catalog: {path}")
            sets, values = [], []
            if played:
                sets.append("play_count=play_count+1")
                sets.append("last_played_ns=?")
                values.append(time.time_ns())
            if skipped:
                sets.append("skip_count=skip_count+1")
            if clear_liked:
                sets.append("liked=NULL")
            elif liked is not None:
                sets.append("liked=?")
                values.append(int(bool(liked)))
            if favorite is not None:
                sets.append("favorite=?")
                values.append(int(bool(favorite)))
            if sets:
                db.execute(f"UPDATE tracks SET {', '.join(sets)} WHERE file_id=?",
                           [*values, row["id"]])
                db.commit()
            track = db.execute(
                "SELECT file_id, liked, play_count, skip_count, favorite, last_played_ns "
                "FROM tracks WHERE file_id=?", (row["id"],)).fetchone()
        return dict(track)

    # ---- querying --------------------------------------------------------------------------

    def _fts_expression(self, text):
        terms = str(text or "").split()
        return " AND ".join('"' + term.replace('"', '""') + '"*' for term in terms)

    def _library_where(self, params):
        """Shared filters for tracks, grouped views and folder browsing."""
        params = params or {}
        where = ["f.missing=0"]
        values = []
        if params.get("library_kind") in ROOT_KINDS:
            where.append("f.root_id IN (SELECT id FROM roots WHERE kind=?)")
            values.append(params["library_kind"])
        if params.get("root_id") is not None:
            where.append("f.root_id=?")
            values.append(int(params["root_id"]))
        text = str(params.get("q") or "").strip()
        if text:
            if self.has_fts:
                where.append("t.file_id IN (SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH ?)")
                values.append(self._fts_expression(text))
            else:
                where.append("(" + " OR ".join(
                    f"LOWER(COALESCE(t.{'album_artist' if field == 'albumartist' else field}, '')) LIKE ?"
                    for field in tag_io.SEARCH_FIELDS
                ) + " OR LOWER(f.path) LIKE ?)")
                values.extend(["%" + text.lower() + "%"] * (len(tag_io.SEARCH_FIELDS) + 1))
        for field in ("artist", "album_artist", "album", "genre", "codec"):
            if params.get(field):
                where.append(f"t.{field}=?")
                values.append(params[field])
        if params.get("any_artist"):
            where.append("(t.artist=? OR t.album_artist=?)")
            values.extend([params["any_artist"], params["any_artist"]])
        if params.get("year_from") is not None:
            where.append("t.year>=?")
            values.append(int(params["year_from"]))
        if params.get("year_to") is not None:
            where.append("t.year<=?")
            values.append(int(params["year_to"]))
        for field in ("favorite", "liked", "has_cover", "has_lyrics"):
            if params.get(field) is not None:
                column = f"COALESCE(t.{field}, 0)" if field == "liked" else f"t.{field}"
                where.append(f"{column}=?")
                values.append(int(bool(params[field])))
        if params.get("disliked") is not None:
            where.append("t.liked=0" if params["disliked"] else "COALESCE(t.liked, 0)<>0")
        if params.get("rating_min") is not None:
            where.append("t.rating>=?")
            values.append(float(params["rating_min"]))
        if params.get("min_plays") is not None:
            where.append("t.play_count>=?")
            values.append(int(params["min_plays"]))
        if params.get("added_from") is not None:
            where.append("f.added_ns>=?")
            values.append(int(params["added_from"]))
        if params.get("played_from") is not None:
            where.append("t.last_played_ns>=?")
            values.append(int(params["played_from"]))
        if params.get("tag_field"):
            field = str(params["tag_field"]).strip().lower()
            value = str(params.get("tag_value") or "").strip()
            where.append("EXISTS (SELECT 1 FROM tag_values tv WHERE tv.file_id=t.file_id "
                         "AND tv.field=?)")
            values.append(field)
            if value:
                where.append("EXISTS (SELECT 1 FROM tag_values tv WHERE tv.file_id=t.file_id "
                             "AND tv.field=? AND LOWER(tv.value) LIKE ?)")
                values.extend([field, "%" + value.lower() + "%"])
        if params.get("folder"):
            folder = str(params["folder"]).rstrip("/\\")
            where.append("(f.path=? OR substr(f.path, 1, ?)=?)")
            values.extend([folder, len(folder) + 1, folder + os.sep])
        return " AND ".join(where), values

    @staticmethod
    def _paging(params):
        page = max(1, int(params.get("page", 1)))
        page_size = min(1000, max(1, int(params.get("page_size", 100))))
        return page, page_size, (page - 1) * page_size

    @staticmethod
    def _relative(path, root_path):
        if not path:
            return ""
        try:
            return Path(path).relative_to(root_path).as_posix()
        except (ValueError, TypeError):
            return Path(path).name

    @classmethod
    def _item_from_row(cls, row):
        item = dict(row)
        item["relative"] = cls._relative(item.get("path") or item.get("sample_path"),
                                         item.get("root_path"))
        return item

    def _all_roots(self, db):
        return [dict(row) for row in db.execute(
            "SELECT id, path, label FROM roots WHERE enabled=1 ORDER BY id").fetchall()]

    @staticmethod
    def _with_initial(clause, values, expression, initial):
        initial = str(initial or "").strip()
        if not initial:
            return clause, values
        if initial == "#":
            letter = f"UPPER(SUBSTR({expression}, 1, 1))"
            return clause + f" AND ({letter}<'A' OR {letter}>'Z')", values
        return clause + f" AND UPPER(SUBSTR({expression}, 1, 1))=?", [*values, initial[:1].upper()]

    @classmethod
    def _cover_relative(cls, row, roots):
        keys = row.keys()
        path = (row["cover_path"] if "cover_path" in keys else None) or \
               (row["sample_path"] if "sample_path" in keys else None)
        if not path:
            return ""
        for root in roots:
            if path == root["path"] or path.startswith(root["path"] + os.sep):
                return cls._relative(path, root["path"])
        return Path(path).name

    def query(self, params=None):
        params = params or {}
        clause, values = self._library_where(params)
        clause, values = self._with_initial(
            clause, values, "COALESCE(NULLIF(TRIM(t.title), ''), t.artist)", params.get("initial"))
        sorts = {
            "title": "t.title COLLATE NOCASE, t.artist COLLATE NOCASE",
            "artist": "t.artist COLLATE NOCASE, t.album COLLATE NOCASE, t.track_no",
            "album": "t.album COLLATE NOCASE, t.disc_no, t.track_no",
            "genre": "t.genre COLLATE NOCASE, t.title COLLATE NOCASE",
            "year": "t.year DESC, t.artist COLLATE NOCASE",
            "duration": "t.duration_ms DESC",
            "recent": "f.modified_ns DESC",
            "added": "f.added_ns DESC",
            "plays": "t.play_count DESC, t.last_played_ns DESC",
            "played": "t.last_played_ns DESC",
            "rating": "t.rating DESC, t.title COLLATE NOCASE",
            "likes": "t.liked DESC, t.title COLLATE NOCASE",
            "path": "f.path COLLATE NOCASE",
        }
        order = sorts.get(params.get("sort", "path"), sorts["path"])
        # A header click supplies an explicit direction. Without it, the sort names keep their
        # established "best first" defaults (newest, highest rated, most played, ...).
        direction = str(params.get("sort_dir", "")).lower()
        if direction in ("asc", "desc"):
            fields = {
                "title": ["t.title COLLATE NOCASE", "t.artist COLLATE NOCASE"],
                "artist": ["t.artist COLLATE NOCASE", "t.album COLLATE NOCASE", "t.track_no"],
                "album": ["t.album COLLATE NOCASE", "t.disc_no", "t.track_no"],
                "genre": ["t.genre COLLATE NOCASE", "t.title COLLATE NOCASE"],
                "year": ["t.year", "t.artist COLLATE NOCASE"],
                "duration": ["t.duration_ms"],
                "recent": ["f.modified_ns"],
                "added": ["f.added_ns"],
                "plays": ["t.play_count", "t.last_played_ns"],
                "played": ["t.last_played_ns"],
                "rating": ["t.rating", "t.title COLLATE NOCASE"],
                "likes": ["t.liked", "t.title COLLATE NOCASE"],
                "path": ["f.path COLLATE NOCASE"],
            }
            suffix = " DESC" if direction == "desc" else " ASC"
            order = ", ".join(f"{field}{suffix}" for field in fields.get(
                params.get("sort", "path"), fields["path"]))
        page, page_size, offset = self._paging(params)
        with self.connection() as db:
            total = db.execute(
                f"SELECT COUNT(*) FROM tracks t JOIN files f ON f.id=t.file_id WHERE {clause}",
                values).fetchone()[0]
            rows = db.execute(f"""
                SELECT f.id AS file_id, f.path, f.root_id, r.path AS root_path,
                       f.size, f.mtime_ns, f.added_ns, t.*
                  FROM tracks t JOIN files f ON f.id=t.file_id JOIN roots r ON r.id=f.root_id
                 WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?
            """, [*values, page_size, offset]).fetchall()
        return {"items": [self._item_from_row(row) for row in rows], "total": total,
                "page": page, "page_size": page_size,
                "has_more": offset + len(rows) < total}

    # ---- grouped library views --------------------------------------------------------------

    def _group_sql(self, kind):
        if kind == "artists":
            name = "COALESCE(NULLIF(TRIM(t.artist), ''), NULLIF(TRIM(t.album_artist), ''), 'Unknown artist')"
            artist = name
            albums = "COUNT(DISTINCT t.album)"
            group_by = name
        elif kind == "albums":
            name = "COALESCE(NULLIF(TRIM(t.album), ''), 'Unknown album')"
            artist = "COALESCE(NULLIF(TRIM(t.album_artist), ''), NULLIF(TRIM(t.artist), ''), 'Unknown artist')"
            albums = "1"
            group_by = f"{artist}, {name}"
        else:
            raise CatalogError(f"unknown library view: {kind}")
        return name, artist, albums, group_by

    def groups(self, kind, params=None):
        """Server-side artist/album aggregates for large libraries."""
        params = params or {}
        name, artist, albums, group_by = self._group_sql(kind)
        clause, values = self._library_where(params)
        clause, values = self._with_initial(clause, values, name, params.get("initial"))
        sorts = {
            "name": "n COLLATE NOCASE",
            "tracks": "track_count DESC, n COLLATE NOCASE",
            "albums": "album_count DESC, n COLLATE NOCASE",
            "plays": "play_count DESC, n COLLATE NOCASE",
            "played": "last_played_ns DESC, n COLLATE NOCASE",
            "added": "added_ns DESC, n COLLATE NOCASE",
            "liked": "liked_count DESC, n COLLATE NOCASE",
        }
        order = sorts.get(params.get("sort", "name"), sorts["name"])
        page, page_size, offset = self._paging(params)
        query = f"""
            SELECT {name} AS n, {artist} AS artist,
                   COUNT(*) AS track_count, {albums} AS album_count,
                   COALESCE(SUM(CASE WHEN t.liked=1 THEN 1 ELSE 0 END), 0) AS liked_count,
                   COALESCE(SUM(t.play_count), 0) AS play_count,
                   COALESCE(SUM(t.skip_count), 0) AS skip_count,
                   MAX(t.last_played_ns) AS last_played_ns,
                   MIN(f.added_ns) AS added_ns,
                   MAX(CASE WHEN t.has_cover=1 THEN f.path END) AS cover_path,
                   MIN(f.path) AS sample_path
              FROM tracks t JOIN files f ON f.id=t.file_id
             WHERE {clause}
             GROUP BY {group_by}
             ORDER BY {order} LIMIT ? OFFSET ?
        """
        with self.connection() as db:
            roots = self._all_roots(db)
            total = db.execute(
                f"SELECT COUNT(*) FROM (SELECT 1 FROM tracks t JOIN files f ON f.id=t.file_id "
                f"WHERE {clause} GROUP BY {group_by})", values).fetchone()[0]
            rows = db.execute(query, [*values, page_size, offset]).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["name"] = item.pop("n")
            item["cover_relative"] = self._cover_relative(row, roots)
            item["relative"] = self._relative(row["sample_path"],
                                              self._root_path_for(row["sample_path"], roots))
            items.append(item)
        return {"items": items, "total": total, "page": page, "page_size": page_size,
                "has_more": offset + len(items) < total, "kind": kind}

    def album_detail(self, artist, album, params=None):
        """Every track of one album with all tags, plus values shared by the whole album.

        The editor uses ``shared`` for album-level fields and ``tracks`` for the
        fine-grained track stepper, so one screen can do both kinds of edit.
        """
        params = dict(params or {})
        # A compilation's album artist is a credit, not the performer of every
        # track, so match either credit instead of filtering only on t.artist.
        params.pop("artist", None)
        params.pop("any_artist", None)
        params.update({"any_artist": artist or None, "album": album, "page_size": 1000})
        clause, values = self._library_where(params)
        with self.connection() as db:
            rows = db.execute(f"""
                SELECT f.id AS file_id, f.path, r.path AS root_path,
                       t.title, t.track_no, t.disc_no, t.duration_ms, t.rating,
                       t.liked, t.play_count
                  FROM tracks t JOIN files f ON f.id=t.file_id JOIN roots r ON r.id=f.root_id
                 WHERE {clause}
                 ORDER BY t.disc_no, t.track_no, f.path
            """, values).fetchall()
            tag_rows = db.execute(f"""
                SELECT tv.file_id, tv.field, tv.value, tv.position
                  FROM tag_values tv
                  JOIN tracks t ON t.file_id=tv.file_id
                  JOIN files f ON f.id=t.file_id
                 WHERE {clause}
                 ORDER BY tv.file_id, tv.field, tv.position
            """, values).fetchall()
        by_file = {}
        for row in tag_rows:
            by_file.setdefault(row["file_id"], {}).setdefault(row["field"], []).append(row["value"])
        items = []
        for row in rows:
            item = dict(row)
            item["relative"] = self._relative(row["path"], row["root_path"])
            item["tags"] = by_file.get(row["file_id"], {})
            items.append(item)
        shared = {}
        if items:
            fields = set().union(*(set(item["tags"]) for item in items))
            for field in fields:
                first = items[0]["tags"].get(field) or []
                if first and all((item["tags"].get(field) or []) == first for item in items):
                    shared[field] = first if len(first) > 1 else first[0]
        return {"artist": str(artist or ""), "album": str(album or ""),
                "tracks": items, "shared": shared}

    @staticmethod
    def _root_path_for(path, roots):
        for root in roots:
            if path and (path == root["path"] or path.startswith(root["path"] + os.sep)):
                return root["path"]
        return ""

    def letters(self, kind, params=None):
        """Initial letters available in a grouped view, for A–Z navigation."""
        params = params or {}
        name, _artist, _albums, _group_by = self._group_sql(kind)
        clause, values = self._library_where(params)
        with self.connection() as db:
            rows = db.execute(f"""
                SELECT UPPER(SUBSTR(n, 1, 1)) AS letter, COUNT(*) AS total
                  FROM (SELECT {name} AS n FROM tracks t JOIN files f ON f.id=t.file_id
                         WHERE {clause} GROUP BY {name})
                 GROUP BY letter ORDER BY letter
            """, values).fetchall()
        return [{"letter": row["letter"] or "#", "count": row["total"]} for row in rows]

    def folders(self, params=None):
        """Immediate folders under a root or directory, with catalog-backed counts."""
        params = params or {}
        clause, values = self._library_where({key: value for key, value in params.items()
                                              if key not in ("folder", "sort")})
        with self.connection() as db:
            roots = self._all_roots(db)
            rows = db.execute(f"""
                SELECT f.path, f.root_id, r.path AS root_path
                  FROM tracks t JOIN files f ON f.id=t.file_id JOIN roots r ON r.id=f.root_id
                 WHERE {clause}
            """, values).fetchall()
        folder = params.get("folder")
        if folder:
            root = self._root_for_path(folder)
            base = Path(folder).resolve()
            root_path = root["path"]
        elif params.get("root_id") is not None:
            root = next((item for item in roots if item["id"] == int(params["root_id"])), None)
            if not root:
                raise CatalogError(f"unknown library root {params['root_id']}")
            base = Path(root["path"])
            root_path = root["path"]
        else:
            base = None
            root_path = None
        children = {}
        direct = 0
        for row in rows:
            if base is None:
                # All roots: group by the first directory inside each root.
                path = row["path"]
                candidate = next((Path(item["path"]) for item in roots
                                  if path == item["path"] or path.startswith(item["path"] + os.sep)), None)
                if candidate is None:
                    continue
                parts = self._relative(path, candidate).split("/")
                if len(parts) < 2:
                    continue
                child = candidate / parts[0]
                parent = candidate
            else:
                try:
                    relative = Path(row["path"]).relative_to(base).as_posix()
                except ValueError:
                    continue
                if not relative:
                    continue
                parts = relative.split("/")
                if len(parts) == 1:
                    direct += 1
                    continue
                child = base / parts[0]
                parent = base
            entry = children.setdefault(str(child), {
                "path": str(child), "name": child.name, "root_id": row["root_id"],
                "root_path": row["root_path"], "tracks": 0, "direct_tracks": 0,
            })
            entry["tracks"] += 1
            if len(parts) == 2:
                entry["direct_tracks"] += 1
        folders = sorted(children.values(), key=lambda item: item["name"].casefold())
        current = None
        if base is not None:
            current = {"path": str(base), "name": base.name if str(base) != root_path else "Library root",
                       "root_id": self._root_for_path(base)["id"], "root_path": root_path,
                       "direct_tracks": direct, "folders": len(folders)}
        return {"current": current, "folders": folders}

    def highlights(self, params=None, limit=12):
        """Latest albums, most played and recently played entries for Discover."""
        params = params or {}
        clause, values = self._library_where(params)
        limit = min(24, max(1, int(limit)))
        with self.connection() as db:
            roots = self._all_roots(db)
            album_rows = db.execute(f"""
                SELECT COALESCE(NULLIF(TRIM(t.album), ''), 'Unknown album') AS name,
                       COALESCE(NULLIF(TRIM(t.album_artist), ''), NULLIF(TRIM(t.artist), ''), '') AS artist,
                       COUNT(*) AS track_count, MIN(f.added_ns) AS added_ns,
                       MAX(CASE WHEN t.has_cover=1 THEN f.path END) AS cover_path,
                       MIN(f.path) AS sample_path
                  FROM tracks t JOIN files f ON f.id=t.file_id
                 WHERE {clause} AND COALESCE(TRIM(t.album), '')<>''
                 GROUP BY artist, name ORDER BY added_ns DESC LIMIT ?
            """, [*values, limit]).fetchall()
            def tracks(extra, order):
                return db.execute(f"""
                    SELECT f.id AS file_id, f.path, f.root_id, r.path AS root_path,
                           f.size, f.mtime_ns, t.*
                      FROM tracks t JOIN files f ON f.id=t.file_id JOIN roots r ON r.id=f.root_id
                     WHERE {clause} AND {extra} ORDER BY {order} LIMIT ?
                """, [*values, limit]).fetchall()
            most_rows = tracks("t.play_count>0", "t.play_count DESC, t.last_played_ns DESC")
            recent_rows = tracks("t.last_played_ns IS NOT NULL", "t.last_played_ns DESC")
        latest = []
        for row in album_rows:
            item = dict(row)
            item["cover_relative"] = self._cover_relative(row, roots)
            item["relative"] = self._relative(row["sample_path"],
                                              self._root_path_for(row["sample_path"], roots))
            latest.append(item)
        return {
            "latest_albums": latest,
            "most_played": [self._item_from_row(row) for row in most_rows],
            "recently_played": [self._item_from_row(row) for row in recent_rows],
        }

    def stats(self, library_kind=None):
        where, values = "", []
        if library_kind in ROOT_KINDS:
            where, values = "WHERE r.kind=?", [library_kind]
        with self.connection() as db:
            row = db.execute(f"""
                SELECT COUNT(*) AS files,
                       SUM(CASE WHEN f.missing=0 THEN 1 ELSE 0 END) AS tracks,
                       SUM(CASE WHEN f.missing=1 THEN 1 ELSE 0 END) AS missing,
                       SUM(COALESCE((SELECT duration_ms FROM tracks WHERE file_id=f.id), 0)) AS duration_ms
                  FROM files f JOIN roots r ON r.id=f.root_id {where}
            """, values).fetchone()
            scoped = ("FROM tracks t JOIN files f ON f.id=t.file_id "
                      "JOIN roots r ON r.id=f.root_id " + where)
            artists = db.execute(f"SELECT COUNT(DISTINCT t.artist) {scoped}", values).fetchone()[0]
            albums = db.execute(
                f"SELECT COUNT(DISTINCT t.album_artist || char(0) || t.album) {scoped}",
                values).fetchone()[0]
            roots = db.execute(
                f"SELECT COUNT(*) FROM roots {'WHERE kind=?' if where else ''}", values).fetchone()[0]
        return {
            "files": row["files"] or 0, "tracks": row["tracks"] or 0,
            "missing": row["missing"] or 0, "artists": artists, "albums": albums,
            "roots": roots, "duration_ms": row["duration_ms"] or 0,
            "parser_version": PARSER_VERSION, "fts": self.has_fts,
            "database": str(self.db_path),
        }

    def track(self, file_id):
        """One track by catalog id, or ``None``. Never takes a filesystem path."""
        with self.connection() as db:
            row = db.execute(
                "SELECT f.id AS file_id, f.path, f.root_id, r.path AS root_path, "
                "f.size, f.mtime_ns, t.* FROM tracks t "
                "JOIN files f ON f.id=t.file_id JOIN roots r ON r.id=f.root_id "
                "WHERE f.id=? AND f.missing=0", (int(file_id),)).fetchone()
        if not row:
            return None
        item = dict(row)
        try:
            item["relative"] = Path(item["path"]).relative_to(item["root_path"]).as_posix()
        except ValueError:
            item["relative"] = Path(item["path"]).name
        return item

    def track_by_path(self, path):
        """One catalog track by its resolved absolute path, or ``None``."""
        return self.track_by_file_id(self._file_id_for_path(path))

    def _file_id_for_path(self, path):
        with self.connection() as db:
            row = db.execute("SELECT id FROM files WHERE path=?",
                             (str(Path(path).resolve()),)).fetchone()
        return int(row["id"]) if row else None

    def track_by_file_id(self, file_id):
        return self.track(file_id) if file_id else None

    def profile_note(self, entity_type, entity_key):
        """Local note for a profile entity; never touches tags."""
        with self.connection() as db:
            row = db.execute(
                "SELECT note, updated_ns FROM profile_notes "
                "WHERE entity_type=? AND entity_key=?", (entity_type, entity_key)).fetchone()
        return {"note": row["note"] if row else "",
                "updated_ns": row["updated_ns"] if row else 0}

    def set_profile_note(self, entity_type, entity_key, note):
        now = time.time_ns()
        with self.connection() as db:
            db.execute(
                "INSERT INTO profile_notes(entity_type, entity_key, note, updated_ns) "
                "VALUES(?, ?, ?, ?) ON CONFLICT(entity_type, entity_key) DO UPDATE SET "
                "note=excluded.note, updated_ns=excluded.updated_ns",
                (entity_type, entity_key, str(note or ""), now))
            db.commit()
        return self.profile_note(entity_type, entity_key)

    # ---- User-defined hygiene rules ------------------------------------------------------

    def hygiene_rules(self):
        """Validated rule objects, ordered by name. Never interprets config_json."""
        with self.connection() as db:
            rows = db.execute(
                "SELECT config_json FROM hygiene_rules ORDER BY name COLLATE NOCASE, id").fetchall()
        rules = []
        for row in rows:
            try:
                rule = json.loads(row["config_json"])
            except (TypeError, ValueError):
                continue
            if isinstance(rule, dict):
                rules.append(rule)
        return rules

    def save_hygiene_rule(self, rule):
        with self.connection() as db:
            db.execute("""
                INSERT INTO hygiene_rules(id, name, enabled, config_json, updated_ns)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name, enabled=excluded.enabled,
                    config_json=excluded.config_json, updated_ns=excluded.updated_ns
            """, (rule["id"], rule["name"], int(bool(rule.get("enabled", True))),
                  json.dumps(rule, ensure_ascii=False), time.time_ns()))
            db.commit()
        return rule

    def delete_hygiene_rule(self, rule_id):
        with self.connection() as db:
            cursor = db.execute("DELETE FROM hygiene_rules WHERE id=?", (str(rule_id),))
            db.commit()
        return bool(cursor.rowcount)

    # ---- Optional metadata providers ------------------------------------------------------

    def metadata_provider_rows(self):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT name, enabled, config_json, updated_ns FROM metadata_providers "
                "ORDER BY name").fetchall()]

    def save_metadata_provider(self, name, enabled, config):
        with self.connection() as db:
            db.execute("""
                INSERT INTO metadata_providers(name, enabled, config_json, updated_ns)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled,
                    config_json=excluded.config_json, updated_ns=excluded.updated_ns
            """, (str(name), int(bool(enabled)),
                  json.dumps(config or {}, ensure_ascii=False), time.time_ns()))
            db.commit()
        return {"name": str(name), "enabled": bool(enabled), "config": config or {}}

    # ---- MCP audit and approvals ---------------------------------------------------------

    def mcp_audit(self, host, tool, args=None, summary=""):
        """Record one MCP call with secrets masked. Host identity is never authority."""
        # Local import keeps catalog independent of the optional client module and
        # avoids a circular import. Every audit row, from local or external hosts,
        # goes through the same redaction before it reaches SQLite.
        from . import mcp_client
        safe_args = mcp_client.redact(args or {})
        with self.connection() as db:
            db.execute(
                "INSERT INTO mcp_audit(created_ns, host, tool, args_json, result_summary) "
                "VALUES(?, ?, ?, ?, ?)",
                (time.time_ns(), str(host or "")[:200], str(tool)[:120],
                 json.dumps(safe_args, ensure_ascii=False, default=str)[:8000],
                 str(summary)[:2000]))
            db.commit()

    def mcp_audit_list(self, limit=100):
        with self.connection() as db:
            rows = db.execute(
                "SELECT id, created_ns, host, tool, args_json, result_summary "
                "FROM mcp_audit ORDER BY id DESC LIMIT ?",
                (min(1000, max(1, int(limit))),)).fetchall()
        return [dict(row) for row in rows]

    def mcp_approval_create(self, tool, args=None, host="", plan=None):
        """Queue a proposed write; nothing is applied until it is approved locally."""
        approval_id = uuid.uuid4().hex
        with self.connection() as db:
            db.execute(
                "INSERT INTO mcp_approvals(id, created_ns, host, tool, args_json, plan_json, status) "
                "VALUES(?, ?, ?, ?, ?, ?, 'pending')",
                (approval_id, time.time_ns(), str(host or "")[:200], str(tool)[:120],
                 json.dumps(args or {}, ensure_ascii=False, default=str)[:8000],
                 json.dumps(plan or {}, ensure_ascii=False, default=str)[:8000]))
            db.commit()
        return approval_id

    def mcp_approval_list(self, pending_only=True):
        clause = "WHERE status='pending'" if pending_only else ""
        with self.connection() as db:
            rows = db.execute(
                f"SELECT * FROM mcp_approvals {clause} ORDER BY created_ns DESC LIMIT 200"
            ).fetchall()
        return [dict(row) for row in rows]

    def mcp_approval_get(self, approval_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM mcp_approvals WHERE id=?",
                             (str(approval_id),)).fetchone()
        return dict(row) if row else None

    def mcp_approval_decide(self, approval_id, approved):
        """Mark a queued write approved or rejected. Only the app can call this."""
        with self.connection() as db:
            cursor = db.execute(
                "UPDATE mcp_approvals SET status=? WHERE id=? AND status='pending'",
                ("approved" if approved else "rejected", str(approval_id)))
            db.commit()
        return bool(cursor.rowcount)

    def mcp_servers_list(self):
        with self.connection() as db:
            rows = db.execute("SELECT * FROM mcp_servers ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def mcp_server_add(self, name, config):
        with self.connection() as db:
            cursor = db.execute(
                "INSERT INTO mcp_servers(name, config_json, enabled) VALUES(?, ?, 1)",
                (str(name)[:200], json.dumps(config or {}, ensure_ascii=False)))
            server_id = cursor.lastrowid
            db.commit()
        return self.mcp_server_get(server_id)

    def mcp_server_get(self, server_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM mcp_servers WHERE id=?",
                             (int(server_id),)).fetchone()
        return dict(row) if row else None

    def mcp_server_update(self, server_id, name=None, config=None, enabled=None):
        current = self.mcp_server_get(server_id)
        if not current:
            return None
        with self.connection() as db:
            db.execute("UPDATE mcp_servers SET name=?, config_json=?, enabled=? WHERE id=?",
                       (str(name) if name is not None else current["name"],
                        json.dumps(config, ensure_ascii=False) if config is not None else current["config_json"],
                        int(bool(enabled)) if enabled is not None else current["enabled"],
                        int(server_id)))
            db.commit()
        return self.mcp_server_get(server_id)

    def mcp_server_remove(self, server_id):
        with self.connection() as db:
            cursor = db.execute("DELETE FROM mcp_servers WHERE id=?", (int(server_id),))
            db.commit()
        return bool(cursor.rowcount)

    def mcp_tools_list(self, server_id=None, enabled_only=False):
        """Cached external tools, newest server first; no connection is made here."""
        clauses = []
        params = []
        if server_id is not None:
            clauses.append("t.server_id=?")
            params.append(int(server_id))
        if enabled_only:
            clauses.append("s.enabled=1")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as db:
            rows = db.execute(
                f"SELECT t.server_id, s.name AS server_name, s.enabled, t.name, "
                f"       t.description, t.schema_json "
                f"  FROM mcp_tools t JOIN mcp_servers s ON s.id=t.server_id {where} "
                f" ORDER BY s.name, t.name", params).fetchall()
        return [dict(row) for row in rows]

    def mcp_tools_replace(self, server_id, tools):
        """Replace one server's cached tools in a single transaction."""
        with self.connection() as db:
            db.execute("DELETE FROM mcp_tools WHERE server_id=?", (int(server_id),))
            for tool in tools or []:
                db.execute(
                    "INSERT INTO mcp_tools(server_id, name, description, schema_json) "
                    "VALUES(?, ?, ?, ?)",
                    (int(server_id), str(tool.get("name", ""))[:200],
                     str(tool.get("description", ""))[:2000],
                     json.dumps(tool.get("inputSchema") or tool.get("schema_json") or {},
                                ensure_ascii=False, default=str)[:8000]))
            db.commit()
        return self.mcp_tools_list(server_id)

    def agent_operation_create(self, kind, target="", before=None, after=None,
                               approval_id="", host=""):
        """Record a reversible agent write. The caller applies the inverse on undo."""
        operation_id = operations.new_operation()
        with self.connection() as db:
            db.execute(
                "INSERT INTO agent_operations(id, created_ns, approval_id, host, kind, target, "
                "before_json, after_json, undone) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (operation_id, time.time_ns(), str(approval_id), str(host or "")[:200],
                 str(kind)[:80], str(target)[:400],
                 json.dumps(before or {}, ensure_ascii=False, default=str)[:20000],
                 json.dumps(after or {}, ensure_ascii=False, default=str)[:20000]))
            db.commit()
        return operation_id

    def agent_operation_get(self, operation_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM agent_operations WHERE id=?",
                             (str(operation_id),)).fetchone()
        return dict(row) if row else None

    def agent_operations_list(self, limit=100):
        with self.connection() as db:
            rows = db.execute(
                "SELECT o.id, o.created_ns, o.approval_id, o.host, o.kind, o.target, "
                "       o.before_json, o.after_json, o.undone, a.tool "
                "  FROM agent_operations o LEFT JOIN mcp_approvals a ON a.id=o.approval_id "
                " ORDER BY o.created_ns DESC LIMIT ?",
                (min(1000, max(1, int(limit))),)).fetchall()
        return [dict(row) for row in rows]

    def agent_operation_finish(self, operation_id):
        with self.connection() as db:
            cursor = db.execute("UPDATE agent_operations SET undone=1 WHERE id=? AND undone=0",
                                (str(operation_id),))
            db.commit()
        return bool(cursor.rowcount)

    def all_tracks(self, limit=None):
        """Compact track list for the playlist builder."""
        params = {"page_size": limit or 100000, "sort": "path"}
        return self.query(params)["items"]
