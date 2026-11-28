"""Opt-in external album metadata and cover thumbnails, with local provenance.

Nothing here runs during a library scan. A lookup only happens when the user asks
for one, and it writes to Cadenza's metadata cache rather than the music files.
Every fact and image keeps its source URL, fetch time and license/attribution so
the UI can show where it came from.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import catalog

USER_AGENT = "Cadenza/0.1 (+https://github.com/minicoopinator/cadenza)"
CACHE_TTL_NS = 30 * 24 * 60 * 60 * 1_000_000_000
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 8 * 1024 * 1024
THUMB_SIDE = 500
MB_API = "https://musicbrainz.org/ws/2/release/"
MB_ARTIST_API = "https://musicbrainz.org/ws/2/artist/"
MB_RELEASE_GROUP_API = "https://musicbrainz.org/ws/2/release-group/"
CAA_API = "https://coverartarchive.org/release/"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"

SOURCES = (
    {"name": "MusicBrainz", "url": "https://musicbrainz.org", "license": "CC BY-SA",
     "attribution": "MusicBrainz", "terms": "Attribution required; at most one request per second."},
    {"name": "Cover Art Archive", "url": "https://coverartarchive.org", "license": "CC BY-SA",
     "attribution": "Cover Art Archive contributors", "terms": "Thumbnails are cached locally; embedding requires user approval."},
    {"name": "Wikidata", "url": "https://www.wikidata.org", "license": "CC0",
     "attribution": "Wikidata contributors", "terms": "Structured facts are public domain."},
    {"name": "Wikipedia", "url": "https://en.wikipedia.org", "license": "CC BY-SA",
     "attribution": "Wikipedia contributors", "terms": "Biography extracts are attributed and cached locally."},
)

_lock = threading.Lock()
_last_request = 0.0


class MetadataError(Exception):
    pass


def _seed(db):
    for source in SOURCES:
        db.execute(
            "INSERT OR IGNORE INTO metadata_sources(name, url, license, attribution, terms) "
            "VALUES(?, ?, ?, ?, ?)",
            (source["name"], source["url"], source["license"], source["attribution"], source["terms"]))


def sources():
    with catalog.Catalog().connection() as db:
        _seed(db)
        db.commit()
        rows = db.execute("SELECT name, url, license, attribution, terms FROM metadata_sources "
                          "ORDER BY name").fetchall()
    return [dict(row) for row in rows]


def _source_id(db, name):
    row = db.execute("SELECT id FROM metadata_sources WHERE name=?", (name,)).fetchone()
    return row["id"] if row else None


def _fetch(url, accept="application/json", limit=MAX_JSON_BYTES, timeout=15):
    parsed = urlparse_safe(url)
    headers = {"Accept": accept, "User-Agent": USER_AGENT}
    global _last_request
    with _lock:
        wait = 1.05 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
    try:
        with urlopen(Request(parsed, headers=headers), timeout=timeout) as response:
            data = response.read(limit + 1)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise MetadataError(f"metadata source returned HTTP {error.code}: {error.reason}") from error
    except (URLError, OSError, ValueError) as error:
        raise MetadataError(f"can't reach metadata source: {error}") from error
    if len(data) > limit:
        raise MetadataError("metadata response is too large")
    return data


def urlparse_safe(url):
    from urllib.parse import urlparse
    parsed = urlparse(str(url))
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise MetadataError("metadata source returned an unsafe URL")
    return str(url)


def _thumbnail(data):
    from PIL import Image, UnidentifiedImageError
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise MetadataError(f"cover art can't be read: {error}") from error
    if max(image.size) > THUMB_SIDE:
        image.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.convert("RGB").save(output, "JPEG", quality=85, optimize=True)
    return output.getvalue()


def image_data_url(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


def _cache_key(artist, album, barcode=None):
    parts = [str(artist or "").strip().casefold(), str(album or "").strip().casefold()]
    if barcode:
        parts.append(str(barcode).strip())
    return "\x1f".join(parts)


def _read_cache(entity_key, refresh=False, entity_type="album"):
    now = time.time_ns()
    with catalog.Catalog().connection() as db:
        _seed(db)
        rows = db.execute(
            "SELECT s.name AS source, f.fact, f.value, f.source_url, f.fetched_ns, "
            "       f.license, f.attribution "
            "  FROM metadata_facts f JOIN metadata_sources s ON s.id=f.source_id "
            " WHERE f.entity_type=? AND f.entity_key=?", (entity_type, entity_key)).fetchall()
        images = db.execute(
            "SELECT s.name AS source, i.url, i.path, i.fetched_ns, i.license, i.attribution "
            "  FROM metadata_images i JOIN metadata_sources s ON s.id=i.source_id "
            " WHERE i.entity_type=? AND i.entity_key=?", (entity_type, entity_key)).fetchall()
    if not rows or refresh or any(now - row["fetched_ns"] > CACHE_TTL_NS for row in rows):
        return None
    facts = {}
    provenance = {}
    for row in rows:
        facts[row["fact"]] = row["value"]
        provenance.setdefault(row["source"], {
            "source": row["source"], "url": row["source_url"],
            "fetched_ns": row["fetched_ns"], "license": row["license"],
            "attribution": row["attribution"],
        })
    result_images = []
    for row in images:
        result_images.append({
            "source": row["source"], "url": row["url"], "data_url": image_data_url(row["path"]),
            "fetched_ns": row["fetched_ns"], "license": row["license"],
            "attribution": row["attribution"],
        })
    result = {"facts": facts, "sources": list(provenance.values()), "images": result_images,
              "fetched_ns": min((row["fetched_ns"] for row in rows), default=0), "cached": True}
    if entity_type == "artist" and facts.get("discography"):
        try:
            result["discography"] = json.loads(facts["discography"])
        except (TypeError, ValueError):
            result["discography"] = []
    return result


def cached(entity_type, key):
    """Read a metadata cache entry without any network access."""
    return _read_cache(key, entity_type=entity_type)


def lookup_album(artist, album, barcode=None, refresh=False, progress=None):
    """Look up one album in MusicBrainz and Cover Art Archive, then cache it."""
    artist = str(artist or "").strip()
    album = str(album or "").strip()
    if not artist and not album:
        raise MetadataError("choose an artist or album first")
    key = _cache_key(artist, album, barcode)
    cached = None if refresh else _read_cache(key)
    if cached:
        return cached
    if progress:
        progress(f"Looking up “{album or artist}” on MusicBrainz…")

    query = []
    if album:
        query.append(f'release:"{album}"')
    if artist:
        query.append(f'artist:"{artist}"')
    if barcode:
        query.append(f'barcode:"{barcode}"')
    url = MB_API + "?" + urlencode({"query": " AND ".join(query) or "Artist", "fmt": "json", "limit": 3})
    raw = _fetch(url)
    try:
        releases = json.loads(raw.decode("utf-8", "replace")).get("releases", []) if raw else []
    except (ValueError, AttributeError, TypeError) as error:
        raise MetadataError("MusicBrainz returned invalid JSON") from error
    if not releases:
        facts = {"title": album, "artist": artist, "status": "not found"}
        source_url = url
        release = None
    else:
        release = releases[0]
        source_url = f"https://musicbrainz.org/release/{release.get('id', '')}"
        label = ""
        if release.get("label-info"):
            label = str((release["label-info"][0] or {}).get("label", {}).get("name") or "")
        facts = {
            "title": str(release.get("title") or album),
            "artist": str((release.get("artist-credit") or [{}])[0].get("name") or artist),
            "date": str(release.get("date") or ""),
            "country": str(release.get("country") or ""),
            "status": str(release.get("status") or ""),
            "barcode": str(release.get("barcode") or barcode or ""),
            "label": label,
            "format": str((release.get("media") or [{}])[0].get("format") or ""),
            "tracks": str((release.get("media") or [{}])[0].get("track-count") or
                          release.get("track-count") or ""),
            "mbid": str(release.get("id") or ""),
        }
    fetched = time.time_ns()
    images = []
    if release and release.get("id"):
        if progress:
            progress("Checking Cover Art Archive…")
        cover_json = _fetch(CAA_API + str(release["id"]))
        try:
            covers = json.loads(cover_json.decode("utf-8", "replace")) if cover_json else {}
        except (ValueError, AttributeError) as error:
            raise MetadataError("Cover Art Archive returned invalid JSON") from error
        front = next((item for item in covers.get("images", [])
                      if isinstance(item, dict) and item.get("front")), None)
        if front:
            thumbnails = front.get("thumbnails") or {}
            thumb_url = thumbnails.get("small") or thumbnails.get("large") or front.get("image")
            if thumb_url:
                raw_image = _fetch(thumb_url, accept="image/*", limit=MAX_IMAGE_BYTES)
                if raw_image:
                    jpeg = _thumbnail(raw_image)
                    digest = hashlib.sha256(jpeg).hexdigest()[:24]
                    image_dir = Path(catalog.default_db_path()).parent / "metadata" / "images"
                    image_dir.mkdir(parents=True, exist_ok=True)
                    image_path = image_dir / f"{digest}.jpg"
                    if not image_path.exists():
                        temp = image_path.with_suffix(".tmp")
                        temp.write_bytes(jpeg)
                        os.replace(temp, image_path)
                    images.append({
                        "url": str(thumb_url), "path": str(image_path),
                        "license": str(front.get("license") or SOURCES[1]["license"]),
                        "attribution": SOURCES[1]["attribution"],
                    })
    with catalog.Catalog().connection() as db:
        _seed(db)
        mbid = _source_id(db, "MusicBrainz")
        caa = _source_id(db, "Cover Art Archive")
        for fact, value in facts.items():
            if value == "":
                continue
            db.execute(
                "INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value, "
                "source_url, fetched_ns, license, attribution) VALUES('album', ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(entity_type, entity_key, source_id, fact) DO UPDATE SET "
                "value=excluded.value, source_url=excluded.source_url, fetched_ns=excluded.fetched_ns, "
                "license=excluded.license, attribution=excluded.attribution",
                (key, mbid, fact, value, source_url, fetched, SOURCES[0]["license"], SOURCES[0]["attribution"]))
        for image in images:
            db.execute(
                "INSERT INTO metadata_images(entity_type, entity_key, source_id, url, path, "
                "license, attribution, fetched_ns) VALUES('album', ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(entity_type, entity_key, source_id, url) DO UPDATE SET "
                "path=excluded.path, license=excluded.license, attribution=excluded.attribution, "
                "fetched_ns=excluded.fetched_ns",
                (key, caa, image["url"], image["path"], image["license"],
                 image["attribution"], fetched))
        db.commit()
    return {
        "facts": facts,
        "sources": [
            {"source": SOURCES[0]["name"], "url": source_url, "fetched_ns": fetched,
             "license": SOURCES[0]["license"], "attribution": SOURCES[0]["attribution"]},
            *[{"source": SOURCES[1]["name"], "url": item["url"], "fetched_ns": fetched,
               "license": item["license"], "attribution": item["attribution"]} for item in images],
        ],
        "images": [{**item, "data_url": image_data_url(item["path"]), "fetched_ns": fetched}
                   for item in images],
        "fetched_ns": fetched,
        "cached": False,
    }


def _artist_search(name, progress):
    """MusicBrainz artist identity and a Compact Disc-style release list."""
    url = MB_ARTIST_API + "?" + urlencode(
        {"query": f'artist:"{name}"', "fmt": "json", "limit": 1})
    raw = _fetch(url)
    try:
        artists = json.loads(raw.decode("utf-8", "replace")).get("artists", []) if raw else []
    except (ValueError, AttributeError, TypeError) as error:
        raise MetadataError("MusicBrainz returned invalid JSON") from error
    artist = artists[0] if artists else None
    facts = {"name": name, "status": "not found"}
    source_url = url
    discography = []
    if artist:
        source_url = f"https://musicbrainz.org/artist/{artist.get('id', '')}"
        life = artist.get("life-span") or {}
        facts = {
            "name": str(artist.get("name") or name),
            "sort_name": str(artist.get("sort-name") or ""),
            "type": str(artist.get("type") or ""),
            "country": str(artist.get("country") or ""),
            "area": str((artist.get("area") or {}).get("name") or ""),
            "begin": str(life.get("begin") or ""),
            "end": str(life.get("end") or ""),
            "mbid": str(artist.get("id") or ""),
            "status": "found",
        }
        if artist.get("id"):
            if progress:
                progress("Reading the MusicBrainz discography…")
            group_url = MB_RELEASE_GROUP_API + "?" + urlencode(
                {"artist": artist["id"], "fmt": "json", "limit": 50})
            group_raw = _fetch(group_url)
            try:
                groups = (json.loads(group_raw.decode("utf-8", "replace")).get("release-groups", [])
                          if group_raw else [])
            except (ValueError, AttributeError, TypeError) as error:
                raise MetadataError("MusicBrainz returned invalid release groups") from error
            discography = [
                {"title": str(item.get("title") or ""),
                 "year": str((item.get("first-release-date") or "")[:4]),
                 "type": str(item.get("primary-type") or ""),
                 "mbid": str(item.get("id") or ""),
                 "source_url": (f"https://musicbrainz.org/release-group/{item.get('id')}"
                                if item.get("id") else "")}
                for item in groups if isinstance(item, dict)
            ]
            if discography:
                facts["discography"] = json.dumps(discography, ensure_ascii=False)
    return facts, source_url, discography


def _wikidata_and_bio(name, progress):
    """Wikipedia intro text plus a Wikidata identifier, both attributed."""
    facts = {}
    sources = {}
    images = []
    if progress:
        progress("Looking for a biography…")
    wiki_url = WIKIPEDIA_API + "?" + urlencode({
        "action": "query", "prop": "extracts|pageimages", "exintro": 1, "explaintext": 1,
        "format": "json", "redirects": 1, "titles": name,
    })
    raw = _fetch(wiki_url)
    try:
        pages = json.loads(raw.decode("utf-8", "replace")).get("query", {}).get("pages", {}) if raw else {}
    except (ValueError, AttributeError, TypeError) as error:
        raise MetadataError("Wikipedia returned invalid JSON") from error
    for page in pages.values():
        if not isinstance(page, dict) or page.get("missing") is not None:
            continue
        if page.get("extract"):
            facts["bio"] = str(page["extract"]).strip()
            facts["bio_title"] = str(page.get("title") or name)
            facts["wikipedia_url"] = "https://en.wikipedia.org/wiki/" + str(
                page.get("title") or name).replace(" ", "_")
            sources["Wikipedia"] = facts["wikipedia_url"]
        thumbnail = page.get("thumbnail") or {}
        thumb_url = thumbnail.get("source") if isinstance(thumbnail, dict) else None
        if thumb_url:
            thumb_url = urlparse_safe(thumb_url)
            image = _fetch(thumb_url, accept="image/*", limit=MAX_IMAGE_BYTES)
            if image:
                jpeg = _thumbnail(image)
                digest = hashlib.sha256(jpeg).hexdigest()[:24]
                image_dir = Path(catalog.default_db_path()).parent / "metadata" / "images"
                image_dir.mkdir(parents=True, exist_ok=True)
                image_path = image_dir / f"{digest}.jpg"
                if not image_path.exists():
                    temp = image_path.with_suffix(".tmp")
                    temp.write_bytes(jpeg)
                    os.replace(temp, image_path)
                images.append({"url": thumb_url, "path": str(image_path),
                               "license": "CC BY-SA",
                               "attribution": "Wikipedia contributors"})
        break
    q_url = WIKIDATA_API + "?" + urlencode({
        "action": "wbsearchentities", "search": name, "language": "en",
        "format": "json", "limit": 1,
    })
    q_raw = _fetch(q_url)
    try:
        hits = json.loads(q_raw.decode("utf-8", "replace")).get("search", []) if q_raw else []
    except (ValueError, AttributeError, TypeError) as error:
        raise MetadataError("Wikidata returned invalid JSON") from error
    if hits and hits[0].get("id"):
        qid = str(hits[0]["id"])
        facts["wikidata_id"] = qid
        facts["wikidata_url"] = f"https://www.wikidata.org/wiki/{qid}"
        sources["Wikidata"] = facts["wikidata_url"]
    return facts, sources, images


def lookup_artist(name, refresh=False, progress=None):
    """Opt-in artist lookup: identity, discography, bio and attribution.

    Only the local metadata cache is written.  Nothing here changes a music file
    or an artist tag; the UI always shows source and licence before an apply.
    """
    name = str(name or "").strip()
    if not name:
        raise MetadataError("choose an artist first")
    key = _cache_key(name, "")
    cached = None if refresh else _read_cache(key, entity_type="artist")
    if cached:
        return cached
    facts, mb_url, discography = _artist_search(name, progress)
    wiki_facts, wiki_sources, wiki_images = _wikidata_and_bio(name, progress)
    facts.update(wiki_facts)
    fetched = time.time_ns()
    provenance = []
    with catalog.Catalog().connection() as db:
        _seed(db)
        ids = {source["name"]: _source_id(db, source["name"]) for source in SOURCES}
        for fact, value in facts.items():
            if not value:
                continue
            source_name = ("Wikipedia" if fact in ("bio", "bio_title", "wikipedia_url")
                           else "Wikidata" if fact.startswith("wikidata")
                           else "MusicBrainz")
            source_url = wiki_sources.get(source_name) or mb_url
            provenance.append({"source": source_name, "url": source_url,
                               "fetched_ns": fetched,
                               "license": next(s["license"] for s in SOURCES
                                               if s["name"] == source_name),
                               "attribution": next(s["attribution"] for s in SOURCES
                                                   if s["name"] == source_name)})
            db.execute(
                "INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value, "
                "source_url, fetched_ns, license, attribution) VALUES('artist', ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(entity_type, entity_key, source_id, fact) DO UPDATE SET "
                "value=excluded.value, source_url=excluded.source_url, fetched_ns=excluded.fetched_ns, "
                "license=excluded.license, attribution=excluded.attribution",
                (key, ids[source_name], fact, value, source_url, fetched,
                 next(s["license"] for s in SOURCES if s["name"] == source_name),
                 next(s["attribution"] for s in SOURCES if s["name"] == source_name)))
        for image in wiki_images:
            db.execute(
                "INSERT INTO metadata_images(entity_type, entity_key, source_id, url, path, "
                "license, attribution, fetched_ns) VALUES('artist', ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(entity_type, entity_key, source_id, url) DO UPDATE SET "
                "path=excluded.path, license=excluded.license, attribution=excluded.attribution, "
                "fetched_ns=excluded.fetched_ns",
                (key, ids["Wikipedia"], image["url"], image["path"], image["license"],
                 image["attribution"], fetched))
        db.commit()
    # A compact deduplicated source list is much easier to show in the UI than
    # one provenance row per fact.
    unique = {}
    for item in provenance:
        unique.setdefault(item["source"], item)
    return {
        "facts": facts,
        "discography": discography,
        "sources": list(unique.values()),
        "images": [{**item, "data_url": image_data_url(item["path"]), "fetched_ns": fetched}
                   for item in wiki_images],
        "fetched_ns": fetched,
        "cached": False,
    }
