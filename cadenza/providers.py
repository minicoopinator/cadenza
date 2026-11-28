"""Optional, user-enabled metadata providers with local provenance.

All three adapters are disabled by default. Keys are *never* accepted as literals:
configs may only hold ``{env:NAME}`` placeholders, resolved from the process
environment at call time. Searches are explicit, cached, attributed, and never
write to music files -- results are proposals for the normal preview/apply path.
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import urlencode

from . import catalog, editor, metadata

ENV_RE = re.compile(r"^\{env:([A-Za-z_][A-Za-z0-9_]*)\}$")
MAX_QUERY = 200
MAX_ITEMS = 20
MAX_BIO = 600

PROVIDERS = {
    "lastfm": {
        "label": "Last.fm",
        "description": "Artist tags, similar artists and a short biography.",
        "url": "https://www.last.fm/api",
        "terms_url": "https://www.last.fm/api/tos",
        "license": "Last.fm API terms",
        "attribution": "Last.fm",
        "key_env": "LASTFM_API_KEY",
        "key_label": "API key",
        "kind": "artist",
        "tag_map": {"name": "artist"},
    },
    "discogs": {
        "label": "Discogs",
        "description": "Release titles, years, labels and genres.",
        "url": "https://www.discogs.com/developers",
        "terms_url": "https://www.discogs.com/developers#page:home,header:home-general-information",
        "license": "Discogs API terms",
        "attribution": "Discogs",
        "key_env": "DISCOGS_TOKEN",
        "key_label": "Personal access token",
        "kind": "release",
        "tag_map": {"artist": "artist", "album": "album", "year": "year",
                    "label": "label", "genre": "genre"},
    },
    "acoustid": {
        "label": "AcoustID",
        "description": "Recording IDs from an existing fingerprint. Cadenza does not analyse audio.",
        "url": "https://acoustid.org",
        "terms_url": "https://acoustid.org/api",
        "license": "AcoustID API terms",
        "attribution": "AcoustID",
        "key_env": "ACOUSTID_API_KEY",
        "key_label": "Application key",
        "kind": "fingerprint",
        "tag_map": {"acoustid_id": "acoustid_id", "recording_id": "mb_recording_id"},
    },
}


class ProviderError(Exception):
    """Bad provider config, disabled provider, or an upstream lookup failure."""


def validate_config(name, config):
    """Normalise one provider config. Literal secrets are rejected outright."""
    descriptor = PROVIDERS.get(str(name or "").strip().casefold())
    if descriptor is None:
        raise ProviderError(f"unknown provider: {name or '(empty)'}")
    if not isinstance(config, dict):
        raise ProviderError("provider config must be an object")
    key = str(config.get("key") or "").strip()
    if key and not ENV_RE.fullmatch(key):
        raise ProviderError("keys must use {env:NAME} placeholders; literal secrets are rejected")
    return {"key": key}


def _row(name):
    with catalog.Catalog().connection() as db:
        row = db.execute("SELECT name, enabled, config_json, updated_ns FROM metadata_providers "
                         "WHERE name=?", (name,)).fetchone()
    return dict(row) if row else None


def providers_list():
    """Descriptors merged with saved opt-in state and masked config."""
    stored = {}
    with catalog.Catalog().connection() as db:
        for row in db.execute("SELECT name, enabled, config_json, updated_ns FROM metadata_providers"):
            stored[row["name"]] = dict(row)
    items = []
    for name, descriptor in PROVIDERS.items():
        row = stored.get(name, {})
        try:
            config = json.loads(row.get("config_json") or "{}")
        except (TypeError, ValueError):
            config = {}
        if not isinstance(config, dict):
            config = {}
        items.append({
            "name": name,
            "label": descriptor["label"],
            "description": descriptor["description"],
            "url": descriptor["url"],
            "terms_url": descriptor["terms_url"],
            "license": descriptor["license"],
            "attribution": descriptor["attribution"],
            "key_env": descriptor["key_env"],
            "key_label": descriptor["key_label"],
            "kind": descriptor["kind"],
            "enabled": bool(row.get("enabled", 0)),
            "key": str(config.get("key") or ""),  # placeholder only, never a literal
            "updated_ns": int(row.get("updated_ns") or 0),
        })
    return {"items": items}


def save_provider(name, enabled, config):
    name = str(name or "").strip().casefold()
    clean = validate_config(name, config)
    with catalog.Catalog().connection() as db:
        db.execute("""
            INSERT INTO metadata_providers(name, enabled, config_json, updated_ns)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled,
                config_json=excluded.config_json, updated_ns=excluded.updated_ns
        """, (name, int(bool(enabled)), json.dumps(clean, ensure_ascii=False),
              time.time_ns()))
        db.commit()
    return next(item for item in providers_list()["items"] if item["name"] == name)


def _settings(name):
    row = _row(name)
    if not row or not row["enabled"]:
        raise ProviderError(f"{PROVIDERS[name]['label']} is disabled; enable it in Settings")
    try:
        config = json.loads(row["config_json"] or "{}")
    except (TypeError, ValueError):
        config = {}
    clean = validate_config(name, config if isinstance(config, dict) else {})
    key = clean["key"]
    if not key:
        raise ProviderError(
            f"{PROVIDERS[name]['label']} needs a {{env:{PROVIDERS[name]['key_env']}}} placeholder")
    match = ENV_RE.fullmatch(key)
    value = os.environ.get(match.group(1), "").strip() if match else ""
    if not value:
        raise ProviderError(
            f"set {PROVIDERS[name]['key_env']} in the environment to use {PROVIDERS[name]['label']}")
    return value


def _fetch_json(url, label):
    data = metadata._fetch(url)
    if data is None:
        return {}
    try:
        return json.loads(data.decode("utf-8", "replace"))
    except (UnicodeError, ValueError) as error:
        raise ProviderError(f"{label} returned invalid JSON") from error


def _clean_text(value, limit=MAX_BIO):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", text).strip()[:limit]


def _lastfm(query, key, limit):
    url = "https://ws.audioscrobbler.com/2.0/?" + urlencode({
        "method": "artist.getinfo", "artist": query, "api_key": key,
        "format": "json", "autocorrect": 1,
    })
    payload = _fetch_json(url, "Last.fm")
    artist = payload.get("artist") or {}
    if not artist:
        return [], url
    tags = ((artist.get("tags") or {}).get("tag") or [])
    similar = ((artist.get("similar") or {}).get("artist") or [])
    bio = (artist.get("bio") or {})
    facts = {
        "name": str(artist.get("name") or query),
        "tags": ", ".join(str(tag.get("name") or "") for tag in tags if tag.get("name")),
        "similar_artists": ", ".join(str(item.get("name") or "") for item in similar
                                     if item.get("name"))[:MAX_BIO],
        "bio": _clean_text(bio.get("summary") or ""),
        "source_url": str(artist.get("url") or url),
    }
    return [{"id": facts["name"].casefold(), "title": facts["name"], "facts": facts}], url


def _discogs(query, key, limit):
    url = "https://api.discogs.com/database/search?" + urlencode({
        "q": query, "type": "release", "per_page": min(limit, MAX_ITEMS), "token": key,
    })
    payload = _fetch_json(url, "Discogs")
    items = []
    for result in (payload.get("results") or [])[:MAX_ITEMS]:
        title = str(result.get("title") or "")
        artist, _, album = title.partition(" - ")
        facts = {
            "artist": artist.strip(),
            "album": (album or title).strip(),
            "year": str(result.get("year") or ""),
            "label": ", ".join(str(value) for value in (result.get("label") or [])[:5]),
            "genre": ", ".join(str(value) for value in (result.get("genre") or [])[:5]),
            "style": ", ".join(str(value) for value in (result.get("style") or [])[:5]),
            "source_url": str(result.get("resource_url") or url),
        }
        items.append({"id": str(result.get("id") or ""), "title": title,
                      "thumbnail": str(result.get("thumb") or ""), "facts": facts})
    return items, url


def _acoustid(query, key, limit):
    # ``query`` is a fingerprint the user already has. No audio is analysed here.
    fingerprint = str(query or "").strip()
    duration = ""
    if " " in fingerprint:
        fingerprint, _, duration = fingerprint.partition(" ")
    url = "https://api.acoustid.org/v2/lookup?" + urlencode({
        "client": key, "fingerprint": fingerprint, "duration": duration or "0",
        "meta": "recordingids+recordings", "format": "json",
    })
    payload = _fetch_json(url, "AcoustID")
    items = []
    for result in (payload.get("results") or [])[:MAX_ITEMS]:
        recordings = result.get("recordings") or []
        first = recordings[0] if recordings else {}
        artists = ", ".join(str(a.get("name") or "") for a in (first.get("artists") or [])
                            if a.get("name"))
        facts = {
            "acoustid_id": str(result.get("id") or ""),
            "score": str(result.get("score") or ""),
            "recording_id": str(first.get("id") or ""),
            "title": str(first.get("title") or ""),
            "artist": artists,
            "source_url": url,
        }
        items.append({"id": facts["acoustid_id"], "title": facts["title"] or facts["acoustid_id"],
                      "facts": facts})
    return items, url


_ADAPTERS = {"lastfm": _lastfm, "discogs": _discogs, "acoustid": _acoustid}


def _cache_key(name, query):
    return f"{name}:{str(query or '').strip().casefold()}"


def _store_results(name, query, items, source_url, key):
    descriptor = PROVIDERS[name]
    display_url = source_url.replace(key, "{key}") if key else source_url
    fetched = time.time_ns()
    with catalog.Catalog().connection() as db:
        metadata._seed(db)
        db.execute(
            "INSERT OR IGNORE INTO metadata_sources(name, url, license, attribution, terms) "
            "VALUES(?, ?, ?, ?, ?)",
            (descriptor["label"], descriptor["url"], descriptor["license"],
             descriptor["attribution"], descriptor["terms_url"]))
        source_id = metadata._source_id(db, descriptor["label"])
        db.execute("DELETE FROM metadata_facts WHERE entity_type='provider' AND entity_key=?",
                   (_cache_key(name, query),))
        db.execute(
            "INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value, "
            "source_url, fetched_ns, license, attribution) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("provider", _cache_key(name, query), source_id, "results",
             json.dumps(items, ensure_ascii=False), display_url, fetched,
             descriptor["license"], descriptor["attribution"]))
        db.commit()


def search(name, query, limit=MAX_ITEMS, progress=None):
    """Read-only upstream search. Caches attributed results; never writes tags."""
    name = str(name or "").strip().casefold()
    if name not in PROVIDERS:
        raise ProviderError(f"unknown provider: {name or '(empty)'}")
    query = str(query or "").strip()
    if not query or len(query) > MAX_QUERY:
        raise ProviderError(f"query must be 1–{MAX_QUERY} characters")
    limit = max(1, min(MAX_ITEMS, int(limit)))
    key = _settings(name)
    if progress:
        progress(f"Querying {PROVIDERS[name]['label']}…")
    try:
        items, source_url = _ADAPTERS[name](query, key, limit)
    except metadata.MetadataError as error:
        raise ProviderError(str(error)) from error
    _store_results(name, query, items, source_url, key)
    descriptor = PROVIDERS[name]
    return {
        "provider": name,
        "label": descriptor["label"],
        "query": query,
        "items": items,
        "sources": [{
            "source": descriptor["label"], "url": source_url.replace(key, "{key}"),
            "license": descriptor["license"], "attribution": descriptor["attribution"],
            "terms_url": descriptor["terms_url"],
        }],
        "cached": False,
    }


def cached_search(name, query):
    """Offline read of the last attributed result set; no network access."""
    name = str(name or "").strip().casefold()
    if name not in PROVIDERS:
        raise ProviderError(f"unknown provider: {name or '(empty)'}")
    entry = metadata.cached("provider", _cache_key(name, query))
    if not entry or not entry["facts"].get("results"):
        return None
    try:
        items = json.loads(entry["facts"]["results"])
    except (TypeError, ValueError):
        return None
    descriptor = PROVIDERS[name]
    return {
        "provider": name, "label": descriptor["label"], "query": str(query or ""),
        "items": items, "sources": entry["sources"], "fetched_ns": entry["fetched_ns"],
        "cached": True,
    }


MAX_PREVIEW_TRACKS = 500


def preview_tag_changes(name, query, item_id, path, tracks):
    """Read-only mapping of one cached result onto writable tag fields.

    Nothing is written here. The returned ``changes`` are in the same shape that
    ``edits_preview``/``apply_edits`` consume, so the UI can show an old -> new diff
    and the user must still press Apply (which creates one backup and one undo).
    """
    name = str(name or "").strip().casefold()
    if name not in PROVIDERS:
        raise ProviderError(f"unknown provider: {name or '(empty)'}")
    result = cached_search(name, query)
    if not result:
        raise ProviderError("no cached result for that provider and query; search first")
    item = next((entry for entry in result["items"]
                 if str(entry.get("id")) == str(item_id)), None)
    if item is None:
        raise ProviderError("result not found in the cached search")
    proposed = {}
    for fact, field in PROVIDERS[name]["tag_map"].items():
        value = str((item.get("facts") or {}).get(fact) or "").strip()
        if value and field in editor.FIELDS:
            proposed[field] = [value]
    if not proposed:
        raise ProviderError("this result has no writable tag fields")
    if not isinstance(tracks, list) or len(tracks) > MAX_PREVIEW_TRACKS:
        raise ProviderError(f"tracks must be a list of at most {MAX_PREVIEW_TRACKS} paths")
    changes = {}
    rows = []
    for relative in tracks:
        relative = str(relative)
        try:
            current = editor.read_tags(path, relative)
        except editor.EditError as error:
            rows.append({"path": relative, "current": {}, "planned": {}, "error": str(error)})
            continue
        planned = {}
        for field, values in proposed.items():
            lowered = {value.casefold() for value in values}
            if current.get(field, "").casefold() not in lowered:
                planned[field] = values
        rows.append({"path": relative, "current": current, "planned": planned, "error": None})
        if planned:
            changes[relative] = planned
    return {
        "provider": name, "label": result["label"],
        "items": rows, "changes": changes,
        "sources": result["sources"], "fetched_ns": result.get("fetched_ns", 0),
    }
