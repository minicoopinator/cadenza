"""Deterministic playlist curation from local library facts.

Nothing here asks a network service for tracks, file IDs or an ordering. The only
optional language input is a *local* rule parser that emits a name and constraints;
the scorer and MMR selection always decide the final playlist. External "hotness"
is deliberately not used: the hotness signal is local recent-play activity, as
frozen by the chart/hotness source policy in ``hotness.py``.
"""
from __future__ import annotations

import math
import re
import time
from collections import Counter

from . import catalog, hotness

MODES = (
    "two_seed", "artist_radio", "deep_cuts", "forgotten_favorites",
    "genre_bridge", "era_map", "less_like_this",
)
MODE_LABELS = {
    "two_seed": "Two seeds",
    "artist_radio": "Artist radio",
    "deep_cuts": "Deep cuts",
    "forgotten_favorites": "Forgotten favorites",
    "genre_bridge": "Genre bridge",
    "era_map": "Era map",
    "less_like_this": "Less like this",
}
DEFAULT_CONSTRAINTS = {
    "exclude_live": False,
    "exclude_covers": False,
    "year_min": None,
    "year_max": None,
    "max_per_artist": 3,
    "only_library": True,
    "genre": "",
    "mood": "",
}
MAX_CANDIDATES = 800
POOL_SIZE = 300
STOPWORDS = frozenset("the a an and or of in on at to for with from by is it this that my your".split())
DECADE = re.compile(r"\b((?:19|20)\d0|\d0)s\b")
YEAR_RANGE = re.compile(r"\b(19\d\d|20\d\d)\s*(?:-|–|to)\s*(19\d\d|20\d\d)\b")
GENRE_WORDS = (
    "rock", "pop", "jazz", "folk", "classical", "electronic", "hiphop", "hip-hop",
    "soul", "blues", "country", "ambient", "metal", "indie", "dance", "reggae",
    "punk", "funk", "r&b", "gospel", "soundtrack",
)
MOOD_WORDS = ("moody", "sad", "happy", "calm", "energetic", "dark", "mellow", "bright")


class CurateError(Exception):
    """Bad curator input; the RPC layer maps it to the ``bad`` error code."""


def _number(value, default, low, high):
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


def _integer(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def normalise_options(params):
    """Validate and bound every option; nothing here trusts the caller blindly."""
    params = params or {}
    mode = str(params.get("mode") or "two_seed")
    if mode not in MODES:
        raise CurateError(f"unknown curation mode: {mode}")
    raw = params.get("constraints") or {}
    if not isinstance(raw, dict):
        raise CurateError("constraints must be an object")
    constraints = dict(DEFAULT_CONSTRAINTS)
    for key in DEFAULT_CONSTRAINTS:
        if key in raw:
            constraints[key] = raw[key]
    constraints["exclude_live"] = bool(constraints["exclude_live"])
    constraints["exclude_covers"] = bool(constraints["exclude_covers"])
    constraints["only_library"] = bool(constraints["only_library"])
    constraints["max_per_artist"] = _integer(constraints["max_per_artist"], 3, 1, 50)
    for key in ("year_min", "year_max"):
        constraints[key] = (int(constraints[key])
                            if str(constraints[key] or "").strip().lstrip("-").isdigit() else None)
    constraints["genre"] = str(constraints.get("genre") or "").strip()[:80]
    constraints["mood"] = str(constraints.get("mood") or "").strip()[:80]
    if "hotness_source" in params:
        try:
            hotness.validate_source(params.get("hotness_source"))
        except hotness.HotnessError as error:
            raise CurateError(str(error)) from error
    return {
        "mode": mode,
        "length": _integer(params.get("length"), 24, 1, 200),
        "familiarity": _number(params.get("familiarity"), 0.55, 0.0, 1.0),
        "adventure": _number(params.get("adventure"), 0.4, 0.0, 1.0),
        "hotness": _number(params.get("hotness"), 0.2, 0.0, 1.0),
        "constraints": constraints,
        "seeds": [str(path) for path in (params.get("seed_paths") or [])][:2],
        "pinned": [str(path) for path in (params.get("pinned") or [])][:200],
        "excluded": [str(path) for path in (params.get("excluded") or [])][:200],
        "name": str(params.get("name") or "").strip()[:80],
        "root_id": params.get("root_id"),
        "library_kind": params.get("library_kind"),
    }


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower())) - STOPWORDS


def _features(row):
    return {
        "path": row.get("path", ""),
        "artist": str(row.get("artist") or "").strip().casefold(),
        "album": str(row.get("album") or "").strip().casefold(),
        "genre": str(row.get("genre") or "").strip().casefold(),
        "year": _integer(row.get("year"), 0, 0, 2100),
        "rating": _number(row.get("rating"), 0, 0, 5),
        "liked": bool(row.get("liked")),
        "disliked": row.get("liked") == 0,
        "favorite": bool(row.get("favorite")),
        "plays": _integer(row.get("play_count"), 0, 0, 10**9),
        "skips": _integer(row.get("skip_count"), 0, 0, 10**9),
        "duration": _integer(row.get("duration_ms"), 0, 0, 10**8),
        "tokens": _tokens(row.get("title") or ""),
        "recent": _integer(row.get("last_played_ns"), 0, 0, 10**19),
        "added": _integer(row.get("added_ns"), 0, 0, 10**19),
    }


def _closeness(a, b, scale):
    return max(0.0, 1.0 - min(1.0, abs(a - b) / float(scale)))


def _similarity(a, b):
    """Tag/taste similarity in 0..1. Deterministic and explainable."""
    score = 0.0
    if a["artist"]:
        score += 0.28 * (a["artist"] == b["artist"])
    if a["album"]:
        score += 0.10 * (a["album"] == b["album"])
    if a["genre"]:
        score += 0.17 * (a["genre"] == b["genre"])
    if a["tokens"]:
        union = a["tokens"] | b["tokens"]
        score += 0.09 * (len(a["tokens"] & b["tokens"]) / len(union) if union else 0)
    if a["year"]:
        score += 0.11 * _closeness(a["year"], b["year"], 20)
    score += 0.06 * _closeness(a["rating"], b["rating"], 5)
    score += 0.05 * (a["liked"] and b["liked"] and a["favorite"] == b["favorite"])
    score += 0.06 * _closeness(math.log1p(a["plays"]), math.log1p(b["plays"]), 6)
    if a["duration"] and b["duration"]:
        score += 0.07 * _closeness(a["duration"], b["duration"], 300000)
    return min(1.0, score)


def _flags(row, tags):
    """Cheap, conservative local heuristics for the two opt-in exclusions."""
    fields = (row.get("title"), row.get("album"), tags.get("mood"),
              tags.get("comment"), tags.get("grouping"), tags.get("releasetype"))
    label = " ".join(str(value or "") for value in fields).lower()
    live = (bool(re.search(r"\b(live|in concert|en direct)\b", label))
            or tags.get("releasetype", "").casefold() == "live")
    cover = (bool(re.search(r"\b(cover version|tribute to|karaoke)\b", label))
             or tags.get("releasetype", "").casefold() == "cover")
    return live, cover


def _tag_map(store, rows, emit=None):
    found = {}
    ids = [int(row["file_id"]) for row in rows if row.get("file_id")]
    wanted = ("mood", "comment", "grouping", "releasetype")
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        placeholders = ",".join("?" for _ in chunk)
        with store.connection() as db:
            for row in db.execute(
                f"SELECT file_id, field, value FROM tag_values "
                f"WHERE field IN ({','.join('?' for _ in wanted)}) "
                f"AND file_id IN ({placeholders})", (*wanted, *chunk)).fetchall():
                found.setdefault(row["file_id"], {})[row["field"]] = row["value"]
        if emit:
            emit(f"Read tag hints {min(start + 500, len(ids))}/{len(ids)}")
    return found


def _base_params(options):
    params = {}
    if options["root_id"] is not None:
        params["root_id"] = int(options["root_id"])
    if options["library_kind"] in catalog.ROOT_KINDS:
        params["library_kind"] = options["library_kind"]
    return params


def _candidate_rows(store, options, seeds, emit):
    """Bounded, reproducible pools from the local catalog; never a network call."""
    base = _base_params(options)
    queries = [{**base, "sort": "plays", "page_size": POOL_SIZE}]
    if options["constraints"]["genre"]:
        queries.append({**base, "genre": options["constraints"]["genre"],
                        "sort": "plays", "page_size": POOL_SIZE})
    if options["constraints"]["mood"]:
        queries.append({**base, "tag_field": "mood", "tag_value": options["constraints"]["mood"],
                        "sort": "plays", "page_size": POOL_SIZE})
    if options["mode"] in ("forgotten_favorites", "deep_cuts"):
        queries.append({**base, "liked": True, "sort": "added", "page_size": POOL_SIZE})
        queries.append({**base, "rating_min": 3, "sort": "rating", "page_size": POOL_SIZE})
    for seed in seeds:
        source = _features(seed)
        if source["artist"]:
            queries.append({**base, "artist": seed.get("artist") or "",
                            "sort": "plays", "page_size": POOL_SIZE})
        if source["genre"]:
            queries.append({**base, "genre": seed.get("genre") or "",
                            "sort": "plays", "page_size": POOL_SIZE})
        if source["year"]:
            queries.append({**base, "year_from": source["year"] - 4,
                            "year_to": source["year"] + 4, "sort": "plays",
                            "page_size": POOL_SIZE})
    pool = {}
    for index, query in enumerate(queries):
        if emit:
            emit(f"Collecting candidates {index + 1}/{len(queries)}")
        for row in store.query(query)["items"]:
            pool.setdefault(row["path"], row)
    ordered = sorted(pool.values(), key=lambda row: (-int(row.get("play_count") or 0), row["path"]))
    return ordered[:MAX_CANDIDATES]


def _explain(row, features, seed_features, options, tags):
    chips = []
    for seed in seed_features:
        if features["artist"] and features["artist"] == seed["artist"]:
            chips.append({"label": "Same artist", "tone": "good"})
            break
    for seed in seed_features:
        if features["genre"] and features["genre"] == seed["genre"]:
            chips.append({"label": "Same genre", "tone": "good"})
            break
    for seed in seed_features:
        if seed["year"] and abs(features["year"] - seed["year"]) <= 5:
            chips.append({"label": "Same era", "tone": "info"})
            break
    if options["mode"] == "genre_bridge" and len(seed_features) == 2:
        chips.append({"label": "Bridge between seeds", "tone": "good"})
    if options["mode"] == "deep_cuts" and features["plays"] <= 1:
        chips.append({"label": "Deep cut", "tone": "info"})
    if options["mode"] == "forgotten_favorites" and (features["liked"] or features["rating"] >= 4):
        chips.append({"label": "Forgotten favorite", "tone": "good"})
    if options["mode"] == "less_like_this":
        chips.append({"label": "Away from seed", "tone": "warn"})
    if features["liked"] or features["favorite"]:
        chips.append({"label": "You like this", "tone": "good"})
    if features["plays"] >= 10:
        chips.append({"label": "Local favorite", "tone": "good"})
    if options["constraints"]["mood"] and options["constraints"]["mood"].casefold() in str(tags.get("mood") or "").casefold():
        chips.append({"label": "Mood match", "tone": "good"})
    if not chips:
        chips.append({"label": "Discovery pick", "tone": "info"})
    seen = set()
    unique = []
    for chip in chips:
        if chip["label"] not in seen:
            seen.add(chip["label"])
            unique.append(chip)
    return unique[:4]


def _score(row, features, seed_features, options, now, max_plays, tags):
    sims = [_similarity(features, seed) for seed in seed_features]
    if sims:
        similarity = 0.7 * max(sims) + 0.3 * min(sims)
    else:
        similarity = 0.35
    if options["mode"] == "artist_radio" and seed_features and features["artist"] == seed_features[0]["artist"]:
        similarity = max(similarity, 0.9)
    if options["mode"] == "less_like_this" and sims:
        similarity = 1.0 - similarity
    taste = (0.40 * features["rating"] / 5
             + 0.20 * features["liked"]
             + 0.15 * features["favorite"]
             + 0.15 * (math.log1p(features["plays"]) / math.log1p(max_plays + 1))
             + 0.10 * (1 - min(1, features["skips"] / max(1, features["plays"] + features["skips"]))))
    days_since_play = (now - features["recent"]) / 86_400_000_000_000 if features["recent"] else 999
    novelty = min(1.0, max(0.05, days_since_play / 180)) if features["recent"] else 0.85
    if features["plays"] <= 1:
        novelty = min(1.0, novelty + 0.2)
    hot = 0.0
    if features["recent"] and days_since_play <= 30:
        hot = min(1.0, (30 - days_since_play) / 30 * (0.4 + 0.6 * min(1, features["plays"] / 10)))
    familiarity = options["familiarity"]
    adventure = options["adventure"]
    relevance = ((0.20 + 0.40 * familiarity) * similarity
                 + 0.25 * taste
                 + (0.10 + 0.30 * adventure) * novelty
                 + 0.20 * options["hotness"] * hot)
    if options["mode"] == "deep_cuts" and features["plays"] <= 1:
        relevance += 0.12
    if options["mode"] == "forgotten_favorites" and features["liked"] and days_since_play > 90:
        relevance += 0.15
    relevance = min(1.0, relevance)
    chips = _explain(row, features, seed_features, options, tags)
    return relevance, novelty, chips


def _allowed(row, features, tags, constraints, excluded):
    if row["path"] in excluded or features["disliked"]:
        return False
    live, cover = _flags(row, tags)
    if constraints["exclude_live"] and live:
        return False
    if constraints["exclude_covers"] and cover:
        return False
    if constraints["year_min"] is not None and (not features["year"] or features["year"] < constraints["year_min"]):
        return False
    if constraints["year_max"] is not None and (not features["year"] or features["year"] > constraints["year_max"]):
        return False
    return True


def curate(params, emit=None):
    """Build one deterministic, explainable, editable draft."""
    options = normalise_options(params)
    store = catalog.Catalog()
    seeds = []
    for path in options["seeds"]:
        row = store.track_by_path(path)
        if row is None:
            raise CurateError(f"seed is not in the catalog: {path}")
        seeds.append(row)
    if options["mode"] in ("two_seed", "genre_bridge") and len(seeds) < 2:
        raise CurateError("this mode needs two seed tracks")
    if not seeds:
        raise CurateError("choose at least one seed track")

    emit and emit("Building candidate pool")
    pool = _candidate_rows(store, options, seeds, emit)
    seed_features = [_features(row) for row in seeds]
    tag_map = _tag_map(store, pool + seeds, emit)
    max_plays = max(1, max((int(row.get("play_count") or 0) for row in pool + seeds), default=1))
    now = time.time_ns()
    constraints = options["constraints"]

    warnings = []
    picked_paths = set()
    result = []
    artist_counts = Counter()

    def add(row, reason, chips, score=1.0):
        result.append({
            "path": row["path"], "relative": row.get("relative", ""),
            "title": row.get("title") or row.get("relative", ""),
            "artist": row.get("artist") or "", "album": row.get("album") or "",
            "year": row.get("year"), "duration_ms": row.get("duration_ms"),
            "score": round(score, 4), "reason": reason, "chips": chips,
        })
        picked_paths.add(row["path"])
        artist_counts[(row.get("artist") or "").casefold()] += 1

    # Pinned items are user decisions; they keep their place and bypass the artist cap.
    pool_by_path = {row["path"]: row for row in pool}
    for path in options["pinned"]:
        row = pool_by_path.get(path) or next((item for item in seeds if item["path"] == path), None)
        if row and path not in picked_paths:
            add(row, "Pinned by you", [{"label": "Pinned", "tone": "good"}])

    for row in seeds:
        if len(result) >= options["length"]:
            break
        if row["path"] in picked_paths:
            continue
        artist = (row.get("artist") or "").casefold()
        if artist and artist_counts[artist] >= constraints["max_per_artist"]:
            warnings.append(f"Seed skipped by the artist cap: {row.get('title') or row['path']}")
            continue
        tags = tag_map.get(row["file_id"], {})
        if not _allowed(row, _features(row), tags, constraints, options["excluded"]):
            warnings.append(f"Seed skipped by a hard constraint: {row.get('title') or row['path']}")
            continue
        add(row, "Seed track", [{"label": "Seed track", "tone": "good"}])

    entries = []
    for row in pool:
        if row["path"] in picked_paths:
            continue
        features = _features(row)
        tags = tag_map.get(row["file_id"], {})
        if not _allowed(row, features, tags, constraints, options["excluded"]):
            continue
        relevance, novelty, chips = _score(row, features, seed_features, options, now, max_plays, tags)
        entries.append({"row": row, "features": features, "relevance": relevance,
                        "novelty": novelty, "chips": chips})

    lam = max(0.15, min(0.95, 0.35 + 0.50 * options["familiarity"] - 0.25 * options["adventure"]))
    while len(result) < options["length"] and entries:
        selected_features = [_features(item) for item in result
                             if item["path"] not in {seed["path"] for seed in seeds}]
        selected_features.extend(seed_features)
        best = None
        for entry in entries:
            artist = entry["features"]["artist"]
            if artist and artist_counts[artist] >= constraints["max_per_artist"]:
                continue
            diversity = max((_similarity(entry["features"], other) for other in selected_features),
                            default=0.0)
            mmr = lam * entry["relevance"] - (1 - lam) * diversity
            if best is None or mmr > best[0] + 1e-9 or (
                    abs(mmr - best[0]) <= 1e-9 and entry["row"]["path"] < best[1]["row"]["path"]):
                best = (mmr, entry)
        if best is None:
            break
        entry = best[1]
        entries.remove(entry)
        add(entry["row"], ", ".join(chip["label"] for chip in entry["chips"]), entry["chips"],
            entry["relevance"])

    if not result:
        raise CurateError("no catalog tracks match these seeds and constraints")
    return {
        "mode": options["mode"],
        "name": options["name"] or MODE_LABELS[options["mode"]],
        "items": result,
        "total": len(result),
        "options": options,
        "warnings": warnings,
        "hotness_source": hotness.SOURCE,
    }


def parse_prompt(prompt):
    """Local rule parser: returns a name and constraints only, never tracks or order."""
    text = str(prompt or "").strip()
    if not text:
        return {"name": "", "constraints": dict(DEFAULT_CONSTRAINTS), "notes": [], "source": "local"}
    constraints = dict(DEFAULT_CONSTRAINTS)
    notes = []
    matched = []
    lower = text.casefold()

    def mark(pattern, note):
        hits = list(re.finditer(pattern, lower))
        if hits:
            matched.extend(hit.group(0) for hit in hits)
            notes.append(note)
        return hits

    if mark(r"\b(?:no|exclude|skip|without)\s+live(?:\s+(?:tracks|versions?|shows?))?\b", "Excluded live recordings"):
        constraints["exclude_live"] = True
    cover_hits = mark(r"\b(?:no|exclude|skip|without)\s+covers?\b", "Excluded cover versions")
    cover_hits += mark(r"\b(?:no|exclude|skip|without)\s+live(?:\s+(?:tracks?|versions?|shows?))?\s+(?:or|and)\s+covers?\b",
                       "Excluded cover versions")
    cover_hits += mark(r"\b(?:or|and)\s+covers?\b", "Excluded cover versions")
    if cover_hits:
        constraints["exclude_covers"] = True
    if mark(r"\b(?:library|local)\s+only\b", "Kept the search inside this library"):
        constraints["only_library"] = True
    hit = mark(r"\b(?:max(?:imum)?|at most|no more than)\s+(\d+)\s*(?:tracks?\s*)?(?:per|by)\s+artist\b", "Limited each artist")
    if hit:
        constraints["max_per_artist"] = _integer(hit[-1].group(1), 3, 1, 50)
    hit = mark(r"\b(\d{2,3})\s+tracks?\b", "Set the requested length")
    length = _integer(hit[-1].group(1), 24, 1, 200) if hit else None
    hit = mark(YEAR_RANGE.pattern, "Set a year range")
    if hit:
        constraints["year_min"], constraints["year_max"] = (int(hit[-1].group(1)), int(hit[-1].group(2)))
    else:
        for decade in DECADE.findall(lower):
            matched.append(decade)
            start = int(decade) if len(decade) == 4 else 1900 + int(decade)
            constraints["year_min"] = start
            constraints["year_max"] = start + 9
            notes.append(f"Set decade to {decade}")
            break
        hit = mark(r"\bbefore\s+(19\d\d|20\d\d)\b", "Set an upper year bound")
        if hit:
            constraints["year_max"] = int(hit[-1].group(1)) - 1
        hit = mark(r"\bafter\s+(19\d\d|20\d\d)\b", "Set a lower year bound")
        if hit:
            constraints["year_min"] = int(hit[-1].group(1)) + 1
    for word in GENRE_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lower):
            constraints["genre"] = word.replace("hiphop", "Hip-Hop").replace("hip-hop", "Hip-Hop")
            matched.append(word)
            notes.append(f"Genre hint: {word}")
            break
    for word in MOOD_WORDS:
        if re.search(rf"\b{word}\b", lower):
            constraints["mood"] = word
            matched.append(word)
            notes.append(f"Mood hint: {word}")
            break

    words = re.findall(r"[A-Za-z0-9&'’-]+", text)
    kept = []
    for word in words:
        if any(word.casefold() == fragment.strip().casefold() for fragment in matched):
            continue
        if word.casefold() in {"some", "stuff", "like", "with", "please", "make", "mix", "playlist"}:
            continue
        kept.append(word)
    name = " ".join(kept)[:48].strip(" -") or "Curated Mix"
    if not notes:
        notes.append("No structured constraints found; defaults were kept")
    return {"name": name, "constraints": constraints, "length": length,
            "notes": list(dict.fromkeys(notes)), "source": "local"}
