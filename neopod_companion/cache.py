"""Incremental build cache.

Tags are cached per file (size + mtime), cover renders per image (hash of the art bytes).
It only skips work whose inputs are provably unchanged; library.db and covers.bin come out
byte-identical to an uncached build (tests enforce this). The cache lives outside the card.
"""
import contextlib
import dataclasses
import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

from . import vendor  # noqa: F401
import cover_export
import library_index

RACY_NS = 3_000_000_000  # FAT times have 2 s resolution; don't trust a stamp this fresh
VENDOR = Path(__file__).resolve().parent / "vendor"
PARSER_FILES = ("library_index.py", "tag_skim.py", "cover_export.py", "echo_sync.py")
SCHEMA = "cache-v2"  # bump when the cached record shapes change


def default_cache_dir():
    return Path(os.environ.get("NEOPOD_COMPANION_HOME", Path.home() / ".neopod-companion")) / "cache"


def parser_version():
    """Changes when parsers or renderers change, so stale covers are never reused."""
    digest = hashlib.sha1(SCHEMA.encode("ascii"))
    for name in PARSER_FILES:
        digest.update((VENDOR / name).read_bytes())
    for module_name in ("PIL", "mutagen"):
        try:
            module = __import__(module_name, fromlist=["__version__"])
            version = getattr(module, "__version__", None) or getattr(module, "version_string", "")
        except Exception:
            version = ""
        digest.update(f"{module_name}:{version}\0".encode("utf-8"))
    return digest.hexdigest()


class BuildCache:
    def __init__(self, root, cache_dir=None, enabled=True):
        self.enabled = enabled
        self.track_hits = self.track_misses = self.cover_hits = self.cover_misses = 0
        self._used_paths, self._used_hashes = set(), set()
        self._art_hash = None
        if not enabled:
            return
        directory = Path(cache_dir) if cache_dir else default_cache_dir()
        directory.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(str(Path(root).resolve()).encode()).hexdigest()[:16]
        self.path = directory / f"{key}.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS tracks (path TEXT PRIMARY KEY, size INTEGER,
                mtime_ns INTEGER, seen_ns INTEGER, info TEXT);
            CREATE TABLE IF NOT EXISTS covers (hash TEXT PRIMARY KEY, record BLOB);
        """)
        version = parser_version()
        row = self.db.execute("SELECT v FROM meta WHERE k='parser'").fetchone()
        if row is None or row[0] != version:
            self.clear()
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('parser', ?)", (version,))
            self.db.commit()

    def clear(self):
        self.db.execute("DELETE FROM tracks")
        self.db.execute("DELETE FROM covers")
        self.db.commit()

    # ---- tags
    def _read_track(self, original):
        def read_track(root, path):
            relative = path.relative_to(root).as_posix()
            self._used_paths.add(relative)
            stat = path.stat()
            row = self.db.execute("SELECT size, mtime_ns, seen_ns, info FROM tracks WHERE path=?",
                                  (relative,)).fetchone()
            if (row and row[0] == stat.st_size and row[1] == stat.st_mtime_ns
                    and stat.st_mtime_ns < row[2] - RACY_NS):
                self.track_hits += 1
                return library_index.TrackInfo(**json.loads(row[3]))
            info = original(root, path)
            self.track_misses += 1
            self.db.execute("INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?)",
                            (relative, stat.st_size, stat.st_mtime_ns, time.time_ns(),
                             json.dumps(dataclasses.asdict(info))))
            return info
        return read_track

    # ---- covers
    def _locate_art(self, original):
        def locate_art(root, relative_paths):
            art = original(root, relative_paths)
            self._art_hash = hashlib.sha1(art.data).hexdigest() if art is not None else None
            return art
        return locate_art

    def cover_record(self, image):
        key = self._art_hash
        if key is not None:
            row = self.db.execute("SELECT record FROM covers WHERE hash=?", (key,)).fetchone()
            if row:
                self.cover_hits += 1
                self._used_hashes.add(key)
                return bytes(row[0])
        record = cover_export.cover_record(image)
        self.cover_misses += 1
        if key is not None:
            self._used_hashes.add(key)
            self.db.execute("INSERT OR REPLACE INTO covers VALUES (?,?)", (key, record))
        return record

    @contextlib.contextmanager
    def active(self):
        """Patch the vendored scan so unchanged files and images are served from the cache."""
        if not self.enabled:
            yield self
            return
        original_read, original_locate = library_index.read_track, cover_export.locate_art
        library_index.read_track = self._read_track(original_read)
        cover_export.locate_art = self._locate_art(original_locate)
        try:
            yield self
        finally:
            library_index.read_track = original_read
            cover_export.locate_art = original_locate

    def save_manifest(self, digests):
        """Remember the last successful library so a build preview can show a diff."""
        if not self.enabled:
            return
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('manifest', ?)",
                        (json.dumps(digests, sort_keys=True),))
        self.db.commit()

    def load_manifest(self):
        if not self.enabled:
            return {}
        row = self.db.execute("SELECT v FROM meta WHERE k='manifest'").fetchone()
        if not row:
            return {}
        try:
            value = json.loads(row[0])
            return value if isinstance(value, dict) else {}
        except (TypeError, ValueError):
            return {}

    def finish(self, scanned_tracks=True, scanned_covers=True):
        """Drop entries for files/images that no longer exist, then commit."""
        if not self.enabled:
            return
        if scanned_tracks:
            self.db.execute("CREATE TEMP TABLE IF NOT EXISTS used (path TEXT PRIMARY KEY)")
            self.db.execute("DELETE FROM used")
            self.db.executemany("INSERT OR IGNORE INTO used VALUES (?)",
                                ((p,) for p in self._used_paths))
            self.db.execute("DELETE FROM tracks WHERE path NOT IN (SELECT path FROM used)")
        if scanned_covers:
            self.db.execute("CREATE TEMP TABLE IF NOT EXISTS used_h (hash TEXT PRIMARY KEY)")
            self.db.execute("DELETE FROM used_h")
            self.db.executemany("INSERT OR IGNORE INTO used_h VALUES (?)",
                                ((h,) for h in self._used_hashes))
            self.db.execute("DELETE FROM covers WHERE hash NOT IN (SELECT hash FROM used_h)")
        self.db.commit()

    def close(self):
        if self.enabled:
            self.db.close()

    def stats(self):
        return {"tracks_reused": self.track_hits, "tracks_read": self.track_misses,
                "covers_reused": self.cover_hits, "covers_rendered": self.cover_misses}
