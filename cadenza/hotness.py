"""Frozen chart/hotness source policy (design decision 6).

Cadenza v1 has no external chart adapter. The hotness weight reweights recent
local plays recorded in the catalog; it never fetches chart pages, scrapes a
ranking service or applies a remote rank to a draft. A future adapter must be
an explicit opt-in provider with legal access, cached rank snapshots and
visible attribution; it must not write tags or silently change playlists.
"""
from __future__ import annotations

SOURCE = "local recent plays"
VERSION = 1

POLICY = {
    "version": VERSION,
    "source": SOURCE,
    "label": "Local recent plays only",
    "summary": "Hotness uses local recent plays; external charts are disabled.",
    "external_charts_enabled": False,
    "network_calls": False,
    "scraping_allowed": False,
    "opt_in_required": True,
    "cache_required": True,
    "attribution_required": True,
    "tag_writes_allowed": False,
    "rules": (
        "The only shipped hotness source is local catalog play history "
        "(last_played_ns and play_count).",
        "Curation makes no chart network calls and ships no bundled chart data.",
        "Chart page scraping and unlicensed ranking reuse are not allowed.",
        "A future adapter must be opt-in and use legal user-supplied or licensed access.",
        "Cached ranks must record provider, source URL, fetched_at and freshness "
        "and show attribution before they can influence a draft.",
        "Chart data never writes tags and never changes a playlist without an "
        "explicit regenerate or user edit.",
    ),
}


class HotnessError(Exception):
    """A caller requested a source that the frozen policy disables."""


def describe():
    """Return a mutable copy for RPC/UI use; the module constants stay frozen."""
    result = dict(POLICY)
    result["rules"] = list(POLICY["rules"])
    return result


def validate_source(source=None):
    """Accept only the frozen local source; reject chart-source injections."""
    value = str(source or SOURCE).strip()
    if value != SOURCE:
        raise HotnessError(f"external hotness source is disabled: {value}")
    return SOURCE
