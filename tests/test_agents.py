import json
import time

import pytest

from cadenza import agents, catalog, editor, graph, metadata, mcp_server


def prepared(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    store.add_root(library, "Agent library")
    store.scan()
    return store


def relative(library):
    return next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))


def approve_and_run(store, tool, args, plan, host="agent-x"):
    approval_id = store.mcp_approval_create(tool, args, host, plan)
    assert store.mcp_approval_decide(approval_id, True)
    return approval_id, mcp_server.execute_approval(approval_id)


def operation_detail(store, result):
    operation_id = result["undo_operation"]
    row = store.agent_operation_get(operation_id)
    return operation_id, row, json.loads(row["after_json"] or "{}")


def test_alias_proposal_applies_preview_and_undo(monkeypatch, tmp_path, library):
    store = prepared(monkeypatch, tmp_path, library)
    track = relative(library)
    original = (library / track).read_bytes()
    proposal = agents.alias_proposal(store, "Alice Ash", "Alice A.")
    assert proposal["kind"] == "alias_normalization"
    assert proposal["count"] >= 1
    assert all(item["to"] == "Alice A." for item in proposal["items"])

    approval_id, result = approve_and_run(store, "tags_apply_preview",
                                          {"alias": "Alice Ash", "canonical": "Alice A."},
                                          {"root_id": proposal["root_id"],
                                           "changes": proposal["changes"],
                                           "agent": "alias_normalization"})
    operation_id, row, after = operation_detail(store, result)
    assert row["approval_id"] == approval_id
    assert row["host"] == "agent-x"
    assert editor.read_tags(library, track)["artist"] == "Alice A."
    assert any(entry["tool"] == "approved:tags_apply_preview"
               for entry in store.mcp_audit_list())

    assert agents.undo(store, operation_id)["kind"] == "file_operation"
    assert (library / track).read_bytes() == original
    assert store.agent_operation_get(operation_id)["undone"] == 1


def test_playlist_write_is_audited_and_undoable(monkeypatch, tmp_path, library):
    store = prepared(monkeypatch, tmp_path, library)
    seed = next(p for p in library.rglob("*.mp3"))
    proposal = agents.playlist_proposal(store, 1, "12 tracks, no live", [str(seed)])
    assert proposal["tracks"]
    assert proposal["rationale"]["source"] == "local"
    assert "Excluded live recordings" in proposal["rationale"]["notes"]

    approval_id, result = approve_and_run(store, "playlist_create",
                                          {"root_id": 1, "name": proposal["name"]},
                                          {"root_id": 1, "name": proposal["name"],
                                           "tracks": proposal["tracks"],
                                           "folder": proposal["folder"],
                                           "agent": "playlist_propose"})
    target = library / "Playlists" / f"{proposal['name']}.m3u8"
    assert target.exists()
    operation_id, row, after = operation_detail(store, result)
    assert row["kind"] == "playlist_file"
    assert after["relative"] == f"Playlists/{target.name}"
    assert agents.undo(store, operation_id)["kind"] == "playlist_file"
    assert not target.exists()
    assert any(entry["tool"] == "agent_undo" for entry in store.mcp_audit_list())


def test_graph_write_is_undoable(monkeypatch, tmp_path, library):
    store = prepared(monkeypatch, tmp_path, library)
    graph.rebuild(store, emit=None, external=False)
    _, result = approve_and_run(store, "graph_add_user_edge", {"root_id": 1}, {
        "from_id": "Alice Ash", "to_id": "Carl Clay", "relation": "user_linked",
        "evidence": "Agent proposal", "agent": "graph_suggestion"})
    operation_id, row, after = operation_detail(store, result)
    edge_id = int(after["result"]["edge_id"])
    assert row["kind"] == "graph_edge"
    assert agents.edge_snapshot(store, edge_id) is not None

    assert agents.undo(store, operation_id)["kind"] == "graph_edge"
    assert agents.edge_snapshot(store, edge_id) is None


def test_metadata_refresh_snapshot_is_restorable(monkeypatch, tmp_path, library):
    store = prepared(monkeypatch, tmp_path, library)
    key = metadata._cache_key("Alice Ash", "")
    assert agents.cache_snapshot(store, "artist", key)["facts"] == []

    def fake_lookup(name, refresh=False, progress=None):
        with store.connection() as db:
            metadata._seed(db)
            source = metadata._source_id(db, "MusicBrainz")
            db.execute(
                "INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value, "
                "source_url, fetched_ns, license, attribution) "
                "VALUES('artist', ?, ?, 'bio', 'New bio', '', ?, '', '')",
                (key, source, time.time_ns()))
            db.commit()
        return {"facts": {"bio": "New bio"}, "sources": []}

    monkeypatch.setattr(metadata, "lookup_artist", fake_lookup)
    _, result = approve_and_run(store, "metadata_refresh",
                                {"entity_type": "artist", "name": "Alice Ash"},
                                {"entity_type": "artist", "name": "Alice Ash", "key": key,
                                 "agent": "profile_refresh"})
    operation_id, row, _ = operation_detail(store, result)
    assert row["kind"] == "metadata_cache"
    assert any(fact["value"] == "New bio"
               for fact in agents.cache_snapshot(store, "artist", key)["facts"])

    assert agents.undo(store, operation_id)["kind"] == "metadata_cache"
    assert agents.cache_snapshot(store, "artist", key)["facts"] == []


def test_unknown_undo_is_rejected(monkeypatch, tmp_path, library):
    store = prepared(monkeypatch, tmp_path, library)
    with pytest.raises(agents.AgentError, match="unknown agent operation"):
        agents.undo(store, "missing")
