import io
import json

from cadenza import rpc


def call(request, monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    return {reply.get("id"): reply for reply in replies}


def test_handshake_and_catalog_methods(monkeypatch, tmp_path, library):
    handshake = call({"id": 1, "method": "ping"}, monkeypatch, tmp_path)
    assert handshake[1]["result"]["protocol"] == rpc.PROTOCOL
    added = call({"id": 2, "method": "catalog_root_add",
                  "params": {"path": str(library)}}, monkeypatch, tmp_path)
    assert added[2]["ok"]
    scanned = call({"id": 3, "method": "catalog_scan"}, monkeypatch, tmp_path)
    assert scanned[3]["result"]["added"] == 12
    stats = call({"id": 4, "method": "catalog_stats"}, monkeypatch, tmp_path)
    assert stats[4]["result"]["tracks"] == 12
    page = call({"id": 5, "method": "catalog_query",
                 "params": {"page_size": 5, "sort": "title"}}, monkeypatch, tmp_path)
    assert len(page[5]["result"]["items"]) == 5


def test_library_grouping_rpcs(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    albums = call({"id": 3, "method": "library_groups",
                   "params": {"kind": "albums", "page_size": 50}}, monkeypatch, tmp_path)
    assert albums[3]["result"]["total"] == 3
    letters = call({"id": 4, "method": "library_letters",
                    "params": {"kind": "albums"}}, monkeypatch, tmp_path)
    assert letters[4]["result"]["items"]
    folders = call({"id": 5, "method": "library_folders", "params": {}}, monkeypatch, tmp_path)
    assert folders[5]["result"]["folders"]
    highlights = call({"id": 6, "method": "library_highlights"}, monkeypatch, tmp_path)
    assert len(highlights[6]["result"]["latest_albums"]) == 3


def test_unknown_method_and_garbage_do_not_kill_server(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO('{"id": 1, "method": "missing"}\nnot json\n{"id": 2, "method": "ping"}\n')
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = {reply.get("id"): reply for reply in
               (json.loads(line) for line in stdout.getvalue().splitlines())}
    assert replies[1]["ok"] is False
    assert replies[None]["ok"] is False
    assert replies[2]["ok"] is True


def test_structured_ids_are_rejected(monkeypatch, tmp_path):
    replies = call({"id": {"x": 1}, "method": "ping"}, monkeypatch, tmp_path)
    assert replies[None]["ok"] is False


def test_tags_edits_and_feedback_over_rpc(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    page = call({"id": 3, "method": "catalog_query", "params": {"page_size": 1}},
                monkeypatch, tmp_path)
    track = page[3]["result"]["items"][0]
    relative = track["relative"]
    tags = call({"id": 4, "method": "tags", "params": {"path": str(library)}},
                monkeypatch, tmp_path)
    assert any(row["path"] == relative for row in tags[4]["result"])
    edited = call({"id": 5, "method": "apply_edits", "params": {
        "path": str(library), "changes": {relative: {"title": "RPC title"}}}},
        monkeypatch, tmp_path)
    assert edited[5]["result"]["changed"] == [relative]
    feedback = call({"id": 6, "method": "track_feedback", "params": {
        "path": track["path"], "played": True, "liked": True}}, monkeypatch, tmp_path)
    assert feedback[6]["result"]["liked"] == 1
    page = call({"id": 7, "method": "catalog_query", "params": {"page_size": 100}},
                monkeypatch, tmp_path)
    found = [i for i in page[7]["result"]["items"] if i["path"] == track["path"]][0]
    assert found["title"] == "RPC title"
    assert found["play_count"] == 1
    undone = call({"id": 8, "method": "undo"}, monkeypatch, tmp_path)
    assert undone[8]["result"]["restored"] == 1


def test_hygiene_scan_is_read_only(monkeypatch, tmp_path, library):
    (library / "Thumbs.db").write_bytes(b"junk")
    scanned = call({"id": 1, "method": "hygiene_scan",
                    "params": {"path": str(library)}}, monkeypatch, tmp_path)
    assert any(item["path"] == "Thumbs.db" for item in scanned[1]["result"]["items"])
    removed = call({"id": 2, "method": "hygiene_remove", "params": {
        "path": str(library), "paths": ["Thumbs.db"]}}, monkeypatch, tmp_path)
    assert removed[2]["result"]["removed"] == ["Thumbs.db"]
    assert not (library / "Thumbs.db").exists()


def test_pristine_scan_apply_and_undo_over_rpc(monkeypatch, tmp_path, library):
    from mutagen.id3 import ID3, TXXX
    from cadenza import pristine

    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    track = next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))
    tags = ID3(library / track)
    tags.add(TXXX(encoding=3, desc="SOURCE", text=["Deezer"]))
    tags.add(TXXX(encoding=3, desc="KEEPME", text=["important"]))
    tags.save()
    original = (library / track).read_bytes()

    scanned = call({"id": 3, "method": "pristine_scan",
                    "params": {"path": str(library)}}, monkeypatch, tmp_path)
    items = scanned[3]["result"]["items"]
    assert len(items) == 1
    selected = [{"path": item["path"], "frame": item["frame"]} for item in items]
    applied = call({"id": 4, "method": "pristine_apply",
                    "params": {"path": str(library), "items": selected}}, monkeypatch, tmp_path)
    assert applied[4]["result"]["changed"] == [track]
    assert not any(item["path"] == track for item in pristine.scan(library))
    assert "TXXX:KEEPME" in ID3(library / track)

    # Catalog stays queryable even though the files changed underneath it.
    page = call({"id": 5, "method": "catalog_query", "params": {"page_size": 1}},
                monkeypatch, tmp_path)
    assert len(page[5]["result"]["items"]) == 1

    undone = call({"id": 6, "method": "undo",
                   "params": {"operation": applied[4]["result"]["operation"]}},
                  monkeypatch, tmp_path)
    assert undone[6]["result"]["restored"] == 1
    assert (library / track).read_bytes() == original


def test_mcp_approval_and_audit_over_rpc(monkeypatch, tmp_path, library):
    from cadenza import catalog

    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    store = catalog.Catalog()
    approval_id = store.mcp_approval_create(
        "hygiene_apply_preview", {"root_id": 1}, "host", {"root_id": 1, "paths": []})
    listed = call({"id": 3, "method": "mcp_approvals_list"}, monkeypatch, tmp_path)
    assert any(item["id"] == approval_id for item in listed[3]["result"]["items"])

    store.mcp_audit("host", "catalog_stats", {}, "12 tracks")
    audit = call({"id": 4, "method": "mcp_audit_list"}, monkeypatch, tmp_path)
    assert audit[4]["result"]["items"][0]["tool"] == "catalog_stats"

    decided = call({"id": 5, "method": "mcp_approval_decide",
                    "params": {"id": approval_id, "approved": False}}, monkeypatch, tmp_path)
    assert decided[5]["result"]["status"] == "rejected"
    assert store.mcp_approval_get(approval_id)["status"] == "rejected"


def test_mcp_server_config_over_rpc(monkeypatch, tmp_path):
    added = call({"id": 1, "method": "mcp_server_add",
                  "params": {"name": "metadata", "config": {"command": ["python", "-m", "x"]}}},
                 monkeypatch, tmp_path)
    server_id = added[1]["result"]["item"]["id"]
    servers = call({"id": 2, "method": "mcp_servers_list"}, monkeypatch, tmp_path)
    assert servers[2]["result"]["items"][0]["name"] == "metadata"
    updated = call({"id": 3, "method": "mcp_server_update",
                    "params": {"id": server_id, "enabled": False}}, monkeypatch, tmp_path)
    assert updated[3]["result"]["item"]["enabled"] == 0
    removed = call({"id": 4, "method": "mcp_server_remove", "params": {"id": server_id}},
                   monkeypatch, tmp_path)
    assert removed[4]["result"]["removed"] is True
