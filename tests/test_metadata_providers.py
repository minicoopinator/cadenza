import io
import json

import pytest

from cadenza import editor, metadata, providers, rpc, tag_io

LASTFM = {
    "artist": {
        "name": "Alice Ash",
        "url": "https://www.last.fm/music/Alice+Ash",
        "tags": {"tag": [{"name": "folk"}, {"name": "indie"}]},
        "similar": {"artist": [{"name": "Bea Brook"}]},
        "bio": {"summary": "A short <b>bio</b>  with spaces."},
    }
}
DISCOGS = {"results": [{
    "id": 123, "title": "Alice Ash - Album 01", "year": 2020,
    "label": ["Folk Records"], "genre": ["Folk"], "style": ["Acoustic"],
    "resource_url": "https://api.discogs.com/releases/123",
    "thumb": "https://img.discogs.com/thumb.jpg",
}]}
ACOUSTID = {"results": [{
    "id": "acoustid-1", "score": 0.97,
    "recordings": [{"id": "mb-recording-1", "title": "Song 001",
                    "artists": [{"name": "Alice Ash"}]}],
}]}


def _home(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))


def _fake(payload):
    calls = []

    def fetch(url, accept="application/json", limit=metadata.MAX_JSON_BYTES, timeout=15):
        calls.append(url)
        return json.dumps(payload).encode()

    return fetch, calls


def _call(request):
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    return {reply.get("id"): reply for reply in replies}[request["id"]]


def test_providers_are_off_by_default_with_terms_links(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    items = providers.providers_list()["items"]
    assert {item["name"] for item in items} == {"lastfm", "discogs", "acoustid"}
    assert all(not item["enabled"] for item in items)
    assert all(item["terms_url"].startswith("https://") for item in items)
    assert all(item["key"] == "" for item in items)


def test_literal_secrets_are_rejected_and_placeholders_accepted(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    with pytest.raises(providers.ProviderError, match="literal secrets"):
        providers.save_provider("lastfm", True, {"key": "abc123"})
    with pytest.raises(providers.ProviderError, match="unknown provider"):
        providers.save_provider("genius", True, {})
    saved = providers.save_provider("lastfm", True, {"key": "{env:LASTFM_API_KEY}"})
    assert saved["enabled"] is True
    assert saved["key"] == "{env:LASTFM_API_KEY}"


def test_disabled_provider_never_calls_network(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    fetch, calls = _fake(LASTFM)
    monkeypatch.setattr(metadata, "_fetch", fetch)
    with pytest.raises(providers.ProviderError, match="disabled"):
        providers.search("lastfm", "Alice Ash")
    assert calls == []


def test_lastfm_search_caches_attributed_facts_without_leaking_key(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("LASTFM_API_KEY", "super-secret")
    providers.save_provider("lastfm", True, {"key": "{env:LASTFM_API_KEY}"})
    fetch, calls = _fake(LASTFM)
    monkeypatch.setattr(metadata, "_fetch", fetch)
    result = providers.search("lastfm", "Alice Ash")
    assert result["cached"] is False
    assert result["items"][0]["facts"]["tags"] == "folk, indie"
    assert result["items"][0]["facts"]["bio"] == "A short bio with spaces."
    assert "super-secret" not in json.dumps(result)
    assert "super-secret" in calls[0]  # the real request uses the key
    assert "{key}" in result["sources"][0]["url"]
    cached = providers.cached_search("lastfm", "Alice Ash")
    assert cached["cached"] is True
    assert cached["items"] == result["items"]
    assert cached["sources"][0]["attribution"] == "Last.fm"
    assert len(calls) == 1  # cached_search performs no HTTP


def test_discogs_and_acoustid_adapters_parse_results(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("DISCOGS_TOKEN", "token-1")
    monkeypatch.setenv("ACOUSTID_API_KEY", "key-1")
    providers.save_provider("discogs", True, {"key": "{env:DISCOGS_TOKEN}"})
    providers.save_provider("acoustid", True, {"key": "{env:ACOUSTID_API_KEY}"})
    payloads = {"api.discogs.com": DISCOGS, "api.acoustid.org": ACOUSTID}

    def fetch(url, accept="application/json", limit=metadata.MAX_JSON_BYTES, timeout=15):
        key = next(host for host in payloads if host in url)
        return json.dumps(payloads[key]).encode()

    monkeypatch.setattr(metadata, "_fetch", fetch)
    discogs = providers.search("discogs", "Alice Ash Album 01")
    assert discogs["items"][0]["facts"]["album"] == "Album 01"
    assert discogs["items"][0]["facts"]["genre"] == "Folk"
    acoustid = providers.search("acoustid", "fingerprint-xyz 210")
    assert acoustid["items"][0]["facts"]["acoustid_id"] == "acoustid-1"
    assert acoustid["items"][0]["facts"]["recording_id"] == "mb-recording-1"
    assert "fingerprint-xyz" in acoustid["sources"][0]["url"]


def test_missing_environment_key_is_explained(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    monkeypatch.delenv("LASTFM_API_KEY", raising=False)
    providers.save_provider("lastfm", True, {"key": "{env:LASTFM_API_KEY}"})
    with pytest.raises(providers.ProviderError, match="LASTFM_API_KEY"):
        providers.search("lastfm", "Alice Ash")


def test_preview_is_read_only_and_maps_writable_fields(monkeypatch, tmp_path, library):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("DISCOGS_TOKEN", "token-1")
    providers.save_provider("discogs", True, {"key": "{env:DISCOGS_TOKEN}"})
    fetch, _ = _fake(DISCOGS)
    monkeypatch.setattr(metadata, "_fetch", fetch)
    providers.search("discogs", "Alice Ash Album 01")
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"album": ["Wrong Album"]}})
    before = (library / path).read_bytes()
    result = providers.preview_tag_changes(
        "discogs", "Alice Ash Album 01", "123", library, [path])
    assert result["items"][0]["planned"]["album"] == ["Album 01"]
    assert result["changes"][path]["album"] == ["Album 01"]
    assert result["changes"][path]["label"] == ["Folk Records"]
    assert (library / path).read_bytes() == before  # preview never writes
    assert "year" not in result["items"][0]["planned"]  # already 2020 in the fixture


def test_preview_applies_through_backup_and_undo(monkeypatch, tmp_path, library):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("DISCOGS_TOKEN", "token-1")
    providers.save_provider("discogs", True, {"key": "{env:DISCOGS_TOKEN}"})
    fetch, _ = _fake(DISCOGS)
    monkeypatch.setattr(metadata, "_fetch", fetch)
    providers.search("discogs", "Alice Ash Album 01")
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"album": ["Different Album"]}})
    before = (library / path).read_bytes()
    plan = providers.preview_tag_changes(
        "discogs", "Alice Ash Album 01", "123", library, [path])
    assert plan["changes"][path]["album"] == ["Album 01"]
    applied = editor.apply(library, plan["changes"])
    assert applied.changed == [path]
    assert tag_io.read_values(library / path)["album"] == ["Album 01"]
    assert editor.undo(applied.operation) == 1
    assert (library / path).read_bytes() == before


def test_rpc_provider_flow_is_read_only_until_apply(monkeypatch, tmp_path, library):
    _home(monkeypatch, tmp_path)
    monkeypatch.setenv("LASTFM_API_KEY", "super-secret")
    root = str(library)
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    listed = _call({"id": 1, "method": "metadata_providers_list"})
    assert len(listed["result"]["items"]) == 3
    saved = _call({"id": 2, "method": "metadata_provider_save", "params": {
        "name": "lastfm", "enabled": True, "config": {"key": "{env:LASTFM_API_KEY}"}}})
    assert saved["result"]["enabled"] is True
    fetch, calls = _fake(LASTFM)
    monkeypatch.setattr(metadata, "_fetch", fetch)
    searched = _call({"id": 3, "method": "metadata_search_provider", "params": {
        "name": "lastfm", "query": "Alice Ash"}})
    assert searched["result"]["items"][0]["facts"]["name"] == "Alice Ash"
    editor.apply(library, {path: {"artist": ["Alice A."]}})
    previewed = _call({"id": 4, "method": "metadata_provider_preview", "params": {
        "name": "lastfm", "query": "Alice Ash", "item_id": "alice ash",
        "path": root, "tracks": [path]}})
    assert previewed["result"]["changes"][path]["artist"] == ["Alice Ash"]
    assert len(calls) == 1  # only the explicit search contacted the provider
    bad = _call({"id": 5, "method": "metadata_provider_save", "params": {
        "name": "lastfm", "enabled": True, "config": {"key": "literal"}}})
    assert bad["ok"] is False
    assert bad["error"]["code"] == "metadata"
